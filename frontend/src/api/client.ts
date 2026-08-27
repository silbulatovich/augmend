import type { z } from "zod";
import { ApiErrorBodySchema } from "./schemas";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly fields?: string[];

  constructor(status: number, code: string, message: string, fields?: string[]) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fields = fields;
  }
}

// A schema mismatch is treated exactly like a network failure: both are
// "the server did not give us what we expected," and both must be visible
// to the user rather than silently coerced.
export class SchemaValidationError extends Error {
  constructor(context: string) {
    super(`Unexpected response shape from server (${context})`);
    this.name = "SchemaValidationError";
  }
}

const BASE_URL = "/api";

async function request<T>(path: string, schema: z.ZodType<T>, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      ...init,
      // Identity now comes from the httpOnly session cookie set at login,
      // not a header we attach ourselves — but browsers don't send cookies
      // on a cross-origin request (the Vite dev server on :5173 talking to
      // the API on :8000 is cross-origin even though it's the same site)
      // unless a request opts in explicitly.
      credentials: "include",
      headers: {
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    // Network-level failure (offline, DNS, CORS, refused connection). This
    // must reach the UI, not disappear into an unhandled promise rejection.
    throw new ApiError(0, "network_error", "Could not reach the server. Check your connection.");
  }

  if (!response.ok) {
    let parsedError: z.infer<typeof ApiErrorBodySchema> | null = null;
    try {
      parsedError = ApiErrorBodySchema.parse(await response.json());
    } catch {
      // Fall through: server didn't send our error envelope. Still surface
      // *something* rather than swallowing the failure.
    }
    throw new ApiError(
      response.status,
      parsedError?.error.code ?? String(response.status),
      parsedError?.error.message ?? `Request failed with status ${response.status}`,
      parsedError?.error.fields,
    );
  }

  const json = await response.json();
  const result = schema.safeParse(json);
  if (!result.success) {
    throw new SchemaValidationError(path);
  }
  return result.data;
}

export function get<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  return request(path, schema, { method: "GET" });
}

export function post<T>(path: string, schema: z.ZodType<T>, body?: unknown): Promise<T> {
  return request(path, schema, {
    method: "POST",
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
}

export function patch<T>(path: string, schema: z.ZodType<T>, body: unknown): Promise<T> {
  return request(path, schema, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export function describeError(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof SchemaValidationError) return err.message;
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}
