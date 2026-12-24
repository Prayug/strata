/* What Strata is doing, for every page: one request (GET /api/work) behind one key, so the sidebar, the home page and a result
   that is being calculated say the same thing. Asked twice a second-ish while something runs, and rarely otherwise. */
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, queryClient } from "@/lib/api";

export type WorkItem = {
  id: string; kind: string; title: string; by: string; status: "queued" | "running" | "stopping" | "finished" | "stopped" | "failed" | "lost";
  started: number | null; ended: number | null; done: number; total: number; unit?: string; now: string; results: string[]; href: string | null; error: string | null; can_stop: boolean;
};
export type WorkList = { active: WorkItem[]; recent: WorkItem[]; at: number };
export const WORK_KEY = ["work"];

let awaited = 0;   // calculations this window has asked for and not heard back from
/** A page asks for a calculation (true), or has its answer (false). Until then the list is asked every second: the first look comes
    before the engine knows of the run, and its Stop would be missing until the next rare one. */
export function awaiting(on: boolean): void {
  awaited += on ? 1 : -1;
  void queryClient.invalidateQueries({ queryKey: WORK_KEY });
}

export const useWork = () =>
  useQuery({ queryKey: WORK_KEY, queryFn: () => api.get<WorkList>("/api/work"), retry: false, refetchInterval: (q) => (awaited > 0 || q.state.data?.active.length ? 1000 : 4000) });

/** Ask for something to stop. The row says "Stopping…" at once; the server's own answer replaces it. */
export async function stopWork(id: string): Promise<boolean> {
  queryClient.setQueryData<WorkList>(WORK_KEY, (w) => w && { ...w, active: w.active.map((x) => (x.id === id ? { ...x, status: "stopping", can_stop: false } : x)) });
  try {
    return (await api.post<{ stopped: boolean }>(`/api/work/${id}/stop`, {})).stopped;
  } finally {
    void queryClient.invalidateQueries({ queryKey: WORK_KEY });
  }
}

/** "0:32", "4:05", "1:02:09": how long something has been going. */
export function elapsed(seconds: number): string {
  const s = Math.max(0, Math.floor(seconds));
  const two = (n: number) => String(n).padStart(2, "0");
  return s >= 3600 ? `${Math.floor(s / 3600)}:${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}` : `${Math.floor(s / 60)}:${two(s % 60)}`;
}

/** What a running item says under its title: how much is done, what it is on, how long it has taken. */
export function workLine(w: WorkItem, nowSeconds: number): string {
  if (w.status === "queued") return "Waiting to start";
  if (w.status === "stopping") return "Stopping…";
  const parts: string[] = [];
  if (w.unit === "%") { if (w.done > 0) parts.push(`${w.done}%`); } else if (w.total > 1) parts.push(`${w.done} of ${w.total} done`);
  if (w.now && w.total <= 1) parts.push(w.now);
  if (w.started) parts.push(elapsed(nowSeconds - w.started));
  return parts.join(" · ") || "Working";
}

/** This page's clock, once a second while `on`. */
export function useNow(on: boolean): number {
  const [now, setNow] = useState(() => Date.now() / 1000);
  useEffect(() => {
    if (!on) return;
    setNow(Date.now() / 1000);
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [on]);
  return now;
}
