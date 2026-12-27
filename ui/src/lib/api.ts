// The one API client. Nothing else in the app calls fetch: the base URL, the
// bearer token, the error envelope and the timeout all live here.
//
// Contract: docs/API.md. Errors arrive as
//   {"error": {"code", "message", "request_id", "details"}}

import type { ApiError } from "./state";

const TOKEN_KEY = "lumi.token";
const BASE = "/api/v1";
const DEFAULT_TIMEOUT_MS = 8_000;

export class ApiFailure extends Error implements ApiError {
  readonly code: string;
  readonly requestId?: string;
  readonly details?: Record<string, unknown>;

  constructor(code: string, message: string, requestId?: string, details?: Record<string, unknown>) {
    super(message);
    this.name = "ApiFailure";
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }
}

// The token lives in session storage only: it is never put in a URL, a title or
// a log, and closing the tab forgets it.
export const tokenStore = {
  get(): string | null {
    try {
      return sessionStorage.getItem(TOKEN_KEY);
    } catch {
      return null;
    }
  },
  set(token: string): void {
    try {
      sessionStorage.setItem(TOKEN_KEY, token);
    } catch {
      // Storage can be unavailable (a sandboxed frame, a locked-down browser).
      // The token still works for this page's lifetime; it is simply not kept.
    }
  },
  clear(): void {
    try {
      sessionStorage.removeItem(TOKEN_KEY);
    } catch {
      /* nothing to clear */
    }
  },
};

export type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  headers?: Record<string, string>;
  timeoutMs?: number;
  signal?: AbortSignal;
};

export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = "GET", body, headers: extra, timeoutMs = DEFAULT_TIMEOUT_MS, signal } = options;
  const token = tokenStore.get();

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  const onAbort = () => controller.abort();
  signal?.addEventListener("abort", onAbort);

  const headers: Record<string, string> = { Accept: "application/json", ...extra };
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";

  try {
    const response = await fetch(`${BASE}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      credentials: "omit",
    });

    if (response.status === 204) return undefined as T;

    const text = await response.text();
    const payload: unknown = text ? JSON.parse(text) : undefined;

    if (!response.ok) {
      const envelope = payload as { error?: ApiError } | undefined;
      const error = envelope?.error;
      throw new ApiFailure(
        error?.code ?? "internal_error",
        error?.message ?? `Request failed with ${response.status}.`,
        error?.requestId ?? response.headers.get("X-Request-Id") ?? undefined,
        error?.details,
      );
    }
    return payload as T;
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", onAbort);
  }
}

export type Health = {
  status: string;
  app_version: string;
  api_version: string;
  schema_version?: string;
  cost_today_usd?: number;
};

export const api = {
  health: () => request<Health>("/health"),
};

/** The name shown in the rail. Local to this browser; never sent to the backend. */
const NAME_KEY = "lumi.name";

export const profile = {
  get(): string {
    try {
      return localStorage.getItem(NAME_KEY) ?? "";
    } catch {
      return "";
    }
  },
  set(name: string): void {
    try {
      localStorage.setItem(NAME_KEY, name.trim());
    } catch {
      /* storage may be unavailable; the name is then simply not remembered */
    }
  },
};
