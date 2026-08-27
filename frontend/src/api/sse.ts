// Manual SSE client built on fetch + ReadableStream instead of the native
// EventSource. Identity is now carried by the httpOnly session cookie
// (same as every other request, via `credentials: "include"`), which
// EventSource *would* actually handle natively via its own `withCredentials`
// option — so that's no longer the reason to avoid it. The reason that
// remains: explicit control over reconnect behavior — exponential backoff
// with jitter, a hard stop on a non-retryable 401 (session expired), and a
// status the UI can render — instead of EventSource's opaque, fixed-interval
// auto-retry that can't distinguish "keep trying" from "stop, this will
// never succeed."
//
// The tradeoff is that we lose EventSource's built-in Last-Event-ID replay
// handling and have to resend it ourselves, which we do below.

export type StreamStatus = "connecting" | "open" | "reconnecting" | "closed";

interface SseChunk {
  id?: string;
  event?: string;
  data?: string;
}

function parseChunk(raw: string): SseChunk {
  const chunk: SseChunk = {};
  const dataLines: string[] = [];
  for (const line of raw.split("\n")) {
    if (line.startsWith(":")) continue; // comment / heartbeat
    if (line.startsWith("id:")) chunk.id = line.slice(3).trim();
    else if (line.startsWith("event:")) chunk.event = line.slice(6).trim();
    else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (dataLines.length > 0) chunk.data = dataLines.join("\n");
  return chunk;
}

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(resolve, ms);
    signal.addEventListener(
      "abort",
      () => {
        clearTimeout(timer);
        reject(new DOMException("aborted", "AbortError"));
      },
      { once: true },
    );
  });
}

export interface SseClientOptions {
  url: string;
  onEvent: (eventType: string, rawData: string) => void;
  onStatusChange: (status: StreamStatus) => void;
  onFatalError: (message: string) => void;
}

export function connectSse(opts: SseClientOptions): () => void {
  const abortController = new AbortController();
  let lastEventId: string | null = null;
  let attempt = 0;

  async function loop(): Promise<void> {
    while (!abortController.signal.aborted) {
      opts.onStatusChange(attempt === 0 ? "connecting" : "reconnecting");
      try {
        const headers: Record<string, string> = { Accept: "text/event-stream" };
        if (lastEventId) headers["Last-Event-ID"] = lastEventId;

        const response = await fetch(opts.url, {
          headers,
          credentials: "include",
          signal: abortController.signal,
        });

        if (response.status === 401) {
          // Not retryable: the identity is invalid/unknown. Retrying with
          // the same credentials would just fail forever.
          opts.onFatalError("Session is not authorized to open the live stream.");
          opts.onStatusChange("closed");
          return;
        }
        if (!response.ok || !response.body) {
          throw new Error(`stream request failed with status ${response.status}`);
        }

        opts.onStatusChange("open");
        attempt = 0;

        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const chunks = buffer.split("\n\n");
          buffer = chunks.pop() ?? "";
          for (const raw of chunks) {
            const parsed = parseChunk(raw);
            if (parsed.id) lastEventId = parsed.id;
            if (parsed.event && parsed.data !== undefined) {
              opts.onEvent(parsed.event, parsed.data);
            }
          }
        }
        // The stream ended without us aborting it — the connection dropped.
        if (!abortController.signal.aborted) {
          throw new Error("stream closed by server");
        }
      } catch (err) {
        if (abortController.signal.aborted) return;
        // Fall through to backoff + retry below. We deliberately don't call
        // onFatalError here: a drop is expected and handled, not a failure
        // the user needs to act on — the status indicator covers it.
        void err;
      }

      if (abortController.signal.aborted) return;
      opts.onStatusChange("reconnecting");
      attempt += 1;
      const backoffMs = Math.min(1000 * 2 ** attempt, 15_000) + Math.random() * 250;
      try {
        await sleep(backoffMs, abortController.signal);
      } catch {
        return;
      }
    }
  }

  void loop();

  return () => {
    abortController.abort();
  };
}
