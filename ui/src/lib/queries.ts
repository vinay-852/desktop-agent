// Query keys and the read/write primitives every screen shares.
//
// One key convention means a write to a task invalidates its list, its detail
// and its history in one call. One `useWrite` owns the five phases, so no screen
// re-implements retry, idempotency or conflict handling.
import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
} from "@tanstack/react-query";
import { useCallback, useState } from "react";
import { ApiFailure, request } from "./api";
import type { ReadState, WriteState } from "./state";
import type { Collection } from "./types";

export const keys = {
  tasks: (params?: Record<string, unknown>) => ["tasks", params ?? {}] as const,
  task: (id: string) => ["tasks", id] as const,
  taskHistory: (id: string) => ["tasks", id, "history"] as const,
  notes: (params?: Record<string, unknown>) => ["notes", params ?? {}] as const,
  note: (id: string) => ["notes", id] as const,
  noteHistory: (id: string) => ["notes", id, "history"] as const,
};

type ListParams = { limit?: number; offset?: number; status?: string };

function toQuery(params: Record<string, unknown>): string {
  const search = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(name, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

// A read that always yields a ReadState. "empty" and "noResults" are decided
// here, by whether a filter is active, not by whether the list happens to be empty.
export function useList<T>(
  queryKey: readonly unknown[],
  path: string,
  params: ListParams,
  /** The user's own narrowing (a search term), not a default view. */
  searchTerm = "",
): ReadState<Collection<T>> & { refetch: () => void } {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey,
    queryFn: () => request<Collection<T>>(`${path}${toQuery(params)}`),
  });

  // When the last successful fetch happened, for the offline copy.
  const lastFetchedAt = (key: readonly unknown[]): number => {
    const state = queryClient.getQueryState(key);
    return state?.dataUpdatedAt || Date.now();
  };
  const refetch = useCallback(() => void query.refetch(), [query]);

  if (query.isPending) return { status: "loading", refetch };

  if (query.isError) {
    const error = query.error;
    if (error instanceof TypeError) {
      // Keep whatever was last loaded: the design shows old rows behind the
      // banner rather than an empty screen ("Showing the last list from HH:MM").
      const cached = queryClient.getQueryData<Collection<T>>(queryKey) ?? null;
      return {
        status: "offline",
        lastGoodAt: new Date(lastFetchedAt(queryKey)).toISOString(),
        data: cached,
        refetch,
      };
    }
    const api = error as ApiFailure;
    return {
      status: "error",
      error: { code: api.code ?? "internal_error", message: api.message },
      refetch,
    };
  }

  const data = query.data;
  if (data.items.length === 0) {
    return searchTerm.trim()
      ? { status: "noResults", query: searchTerm.trim(), refetch }
      : { status: "empty", refetch };
  }
  return { status: "ready", data, refetch };
}

export type WriteOptions<TInput, TResult> = {
  path: (input: TInput) => string;
  method?: "POST" | "PATCH" | "PUT" | "DELETE";
  body?: (input: TInput) => unknown;
  version?: (input: TInput) => number | undefined;
  invalidate: (input: TInput) => readonly (readonly unknown[])[];
  retries?: number;
};

// One write, with the five phases and a stable idempotency key per attempt run.
export function useWrite<TInput, TResult>(
  options: WriteOptions<TInput, TResult>,
): {
  state: WriteState<TResult>;
  run: (input: TInput) => Promise<void>;
  reset: () => void;
} {
  const queryClient = useQueryClient();
  const [state, setState] = useState<WriteState<TResult>>({ phase: "idle" });

  const mutation = useMutation({
    mutationFn: async ({ input, key }: { input: TInput; key: string }) => {
      const version = options.version?.(input);
      const headers: Record<string, string> = { "Idempotency-Key": key };
      if (version !== undefined) headers["If-Match"] = `"${version}"`;
      return request<TResult>(options.path(input), {
        method: options.method ?? "PATCH",
        body: options.body?.(input),
        headers,
      });
    },
    retry: options.retries ?? 2,
    retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
  }) as UseMutationResult<TResult, Error, { input: TInput; key: string }>;

  const run = useCallback(
    async (input: TInput) => {
      // The key is created once per run, so every retry reuses it and the
      // backend can tell a retry from a new request.
      const key = crypto.randomUUID();
      setState({ phase: "saving", optimistic: undefined as unknown as TResult });
      try {
        const result = await mutation.mutateAsync({ input, key });
        for (const keyParts of options.invalidate(input)) {
          await queryClient.invalidateQueries({ queryKey: keyParts });
        }
        setState({ phase: "saved", at: new Date().toISOString(), version: 0 });
        return result as unknown as void;
      } catch (error) {
        const api = error as ApiFailure;
        if (api.code === "version_conflict" || api.code === "merge_conflict") {
          setState({
            phase: "conflict",
            mine: input as unknown as TResult,
            theirs: (api.details ?? {}) as unknown as TResult,
          });
          return;
        }
        setState({
          phase: "failed",
          error: { code: api.code ?? "internal_error", message: api.message },
          local: input as unknown as TResult,
        });
      }
    },
    [mutation, options, queryClient],
  );

  return { state, run, reset: () => setState({ phase: "idle" }) };
}
