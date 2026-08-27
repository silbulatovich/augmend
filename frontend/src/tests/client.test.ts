import { afterEach, describe, expect, it, vi } from "vitest";
import { z } from "zod";
import { ApiError, SchemaValidationError, get, patch, post } from "../api/client";

const Schema = z.object({ id: z.string(), value: z.number() });

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("api client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("returns parsed data when the response matches the schema", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ id: "a", value: 1 })));
    const result = await get("/thing", Schema);
    expect(result).toEqual({ id: "a", value: 1 });
  });

  it("sends credentials so the session cookie is included cross-origin", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "a", value: 1 }));
    vi.stubGlobal("fetch", fetchMock);
    await get("/thing", Schema);
    const [, init] = fetchMock.mock.calls[0];
    expect((init as RequestInit).credentials).toBe("include");
  });

  it("throws ApiError with the server's message on a non-2xx response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ error: { code: "404", message: "Report not found" } }, 404)),
    );
    await expect(get("/thing", Schema)).rejects.toMatchObject(new ApiError(404, "404", "Report not found"));
  });

  it("never casts a malformed response into the domain type — it throws instead", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ id: "a", value: "not-a-number" })));
    await expect(get("/thing", Schema)).rejects.toBeInstanceOf(SchemaValidationError);
  });

  it("surfaces a network failure as an ApiError instead of an unhandled rejection", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    await expect(get("/thing", Schema)).rejects.toBeInstanceOf(ApiError);
  });

  it("post() sends a JSON body with Content-Type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "a", value: 1 }));
    vi.stubGlobal("fetch", fetchMock);
    await post("/thing", Schema, { value: 2 });
    const [, init] = fetchMock.mock.calls[0];
    expect((init as RequestInit).method).toBe("POST");
    expect((init as RequestInit).body).toBe(JSON.stringify({ value: 2 }));
    expect((init as RequestInit).headers).toMatchObject({ "Content-Type": "application/json" });
  });

  it("patch() uses the PATCH method", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ id: "a", value: 1 }));
    vi.stubGlobal("fetch", fetchMock);
    await patch("/thing", Schema, { value: 3 });
    const [, init] = fetchMock.mock.calls[0];
    expect((init as RequestInit).method).toBe("PATCH");
  });
});
