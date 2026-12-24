import { plainFailure } from "./failure";
import { QueryClient, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { Meta, RunRow } from "./types";

export const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false, staleTime: 15_000,
    retry: (failed, error) => failed < 1 && (error as { status?: number } | null)?.status !== 404 } },   // what is not there is not there a second later either
});

export class ApiError extends Error {
  status: number;
  /** the refusal as the route sent it, when it is more than a sentence (a question to ask, a list of fields) */
  detail: unknown;
  constructor(status: number, message: string, detail?: unknown) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

/** What the engine answers for an address it does not have: it is older than these pages (an update it was not restarted after). */
export const engineIsOlder = (path: string, status: number, said: unknown) =>
  path.startsWith("/api/") && ((status === 404 && (said === "no such endpoint" || said === "Not Found")) || (status === 405 && said === "Method Not Allowed"));
export const ENGINE_OLDER = "The engine that is running is older than these pages and does not know this yet. In the menu bar choose Strata, Restart Strata; then try again.";
export const UNREACHABLE = "Strata's engine is not answering. In the menu bar choose Strata, Restart Strata; then try again.";

async function req<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const init: RequestInit = { method, headers: isForm ? undefined : { "content-type": "application/json" } };
  if (body !== undefined) init.body = isForm ? (body as FormData) : JSON.stringify(body);
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    // a route's own words, wherever it puts them: {"detail"} (most), {"error": {"message"}} (the plan tools)
    let msg = typeof data === "object" && data ? data.detail ?? data.error?.message ?? res.statusText : typeof data === "string" && data ? data : res.statusText;
    if (Array.isArray(msg)) msg = msg.map((e: any) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
    const detail = msg;
    if (msg && typeof msg === "object") msg = msg.message ?? msg.words ?? "The engine refused this without saying why.";
    const older = engineIsOlder(path, res.status, msg);
    throw new ApiError(older ? 426 : res.status, older ? ENGINE_OLDER : String(msg).slice(0, 600), detail);   // 426, so that no page reads it as "there is no such result"
  }
  return data as T;
}

export const api = {
  get: <T,>(p: string) => req<T>("GET", p),
  post: <T,>(p: string, b?: unknown) => req<T>("POST", p, b ?? {}),
  put: <T,>(p: string, b?: unknown) => req<T>("PUT", p, b ?? {}),
  del: <T,>(p: string) => req<T>("DELETE", p),
  patch: <T,>(p: string, b?: unknown) => req<T>("PATCH", p, b),
  form: <T,>(p: string, f: FormData) => req<T>("POST", p, f, true),
};

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/api/meta"), staleTime: Infinity });
}

export function useRun(id: string | undefined, poll = false) {
  return useQuery({
    queryKey: ["run", id],
    queryFn: () => api.get<RunRow>(`/api/runs/${id}`),
    enabled: !!id,
    refetchInterval: (q) => (poll && q.state.data && ["queued", "running"].includes(q.state.data.status) ? 2000 : false),
  });
}

export interface JobState { id: string; status: string; progress: number; message?: string; error?: string }

/** Subscribe to server-sent progress events for a background job. */
export function useJob(id: string | undefined | null, onDone?: (s: JobState) => void) {
  const [state, setState] = useState<JobState | null>(null);
  const cb = useRef(onDone);
  cb.current = onDone;
  useEffect(() => {
    if (!id) {
      setState(null);
      return;
    }
    const es = new EventSource(`/api/jobs/${id}/stream`);
    es.onmessage = (ev) => {
      const s = JSON.parse(ev.data) as JobState;
      if (s.status === "error") { if (s.error) s.error = plainFailure(s.error); if (s.message) s.message = plainFailure(s.message); }   // no page repeats the places in the code
      setState((prev) => ({ ...(prev || {}), ...s, id }));
      if (["done", "error", "cancelled"].includes(s.status)) {
        es.close();
        queryClient.invalidateQueries({ queryKey: ["run", id] });
        queryClient.invalidateQueries({ queryKey: ["runs"] });
        queryClient.invalidateQueries({ queryKey: ["jobs"] });
        cb.current?.({ ...s, id });
      }
    };
    es.onerror = () => {
      es.close();
      queryClient.invalidateQueries({ queryKey: ["run", id] });
    };
    return () => es.close();
  }, [id]);
  return state;
}
