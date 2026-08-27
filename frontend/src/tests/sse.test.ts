import { afterEach, describe, expect, it, vi } from "vitest";
import { connectSse } from "../api/sse";

function streamOf(chunks: string[], status = 200): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
  return new Response(stream, { status });
}

function neverResolves(): Promise<Response> {
  return new Promise(() => {});
}

describe("connectSse", () => {
  const disconnects: Array<() => void> = [];

  afterEach(() => {
    disconnects.splice(0).forEach((d) => d());
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it("parses an SSE chunk into a typed event", async () => {
    const events: Array<{ type: string; data: string }> = [];
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        streamOf(['id: 1\nevent: phase\ndata: {"patientId":"p1","phase":"processing"}\n\n']),
      )
      .mockImplementation(neverResolves);
    vi.stubGlobal("fetch", fetchMock);

    const disconnect = connectSse({
      url: "/api/stream",
      onEvent: (type, data) => events.push({ type, data }),
      onStatusChange: () => {},
      onFatalError: () => {},
    });
    disconnects.push(disconnect);

    await vi.waitFor(() => expect(events).toHaveLength(1));
    expect(events[0]).toEqual({
      type: "phase",
      data: '{"patientId":"p1","phase":"processing"}',
    });
  });

  it("includes credentials so the session cookie is sent cross-origin", async () => {
    const fetchMock = vi.fn().mockImplementation(neverResolves);
    vi.stubGlobal("fetch", fetchMock);

    const disconnect = connectSse({
      url: "/api/stream",
      onEvent: () => {},
      onStatusChange: () => {},
      onFatalError: () => {},
    });
    disconnects.push(disconnect);

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/stream");
    expect((init as RequestInit).credentials).toBe("include");
  });

  it("treats a 401 as terminal and does not retry", async () => {
    const fetchMock = vi.fn().mockResolvedValue(streamOf([], 401));
    vi.stubGlobal("fetch", fetchMock);

    const statuses: string[] = [];
    let fatal = "";
    const disconnect = connectSse({
      url: "/api/stream",
      onEvent: () => {},
      onStatusChange: (s) => statuses.push(s),
      onFatalError: (m) => {
        fatal = m;
      },
    });
    disconnects.push(disconnect);

    await vi.waitFor(() => expect(fatal).not.toBe(""));
    expect(statuses).toContain("closed");

    // Give the loop a chance to misbehave and retry; it must not.
    await new Promise((r) => setTimeout(r, 50));
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("reconnects with backoff after a dropped connection", async () => {
    vi.useFakeTimers();
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(streamOf(["id: 1\nevent: phase\ndata: {}\n\n"])) // drops after one chunk
      .mockRejectedValueOnce(new Error("network down"))
      .mockImplementation(neverResolves);
    vi.stubGlobal("fetch", fetchMock);

    const statuses: string[] = [];
    const disconnect = connectSse({
      url: "/api/stream",
      onEvent: () => {},
      onStatusChange: (s) => statuses.push(s),
      onFatalError: () => {},
    });
    disconnects.push(disconnect);

    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    // First connection's stream ends -> triggers reconnect scheduling.
    await vi.advanceTimersByTimeAsync(5_000);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    // Second attempt rejects -> backs off again before a third attempt.
    await vi.advanceTimersByTimeAsync(20_000);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(3));

    expect(statuses).toContain("reconnecting");
  });
});
