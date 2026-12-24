/* Running plans from a page: one way for the ready questions, "Change and run again" and the futures forms. The run belongs to
   the server; the page that asked opens the answer when it is still the page on screen, and otherwise a line with a link says
   that it is ready. Nothing is lost by walking away. */
import { useCallback, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { queryClient } from "@/lib/api";
import { post, runPlan } from "./plan/send";
import { why } from "./why";
import { WORK_KEY } from "./work";

export interface RunAsk { plans: any[]; labels?: string[] | null; question: string; from?: string; changes?: string[] }
export interface RunDone { href: string; ids: string[]; problems: string[]; reused: boolean }

/** Runs one plan, or several at once (then the answer is their comparison). Throws with the server's own reasons. */
export async function runPlans({ plans, labels, question, from, changes }: RunAsk): Promise<RunDone> {
  if (plans.length === 1) {
    const r = await runPlan(plans[0], question, from, changes);
    return { href: `/r/${r.result_id}`, ids: [r.result_id], problems: r.not_linked ? [r.not_linked] : [], reused: !!r.reused };
  }
  const r = await post("/api/plan/batch", { plans, labels: labels ?? undefined, question });
  const rows: any[] = r.results ?? [];
  return opened(rows);
}

/** Where the answer of several runs opens. One whose check failed has no figures, and one of those would keep all the others from being compared: it is
    named and left out. One without a trade is compared, and says why it made none. */
export function opened(rows: any[]): RunDone {
  const of = (xs: any[]) => [...new Set(xs.map((x) => x.result_id).filter(Boolean))] as string[];
  const held = rows.filter((x) => x.result_id && x.status === "withheld"), ids = of(rows.filter((x) => x.status !== "withheld"));
  const problems = [...rows.filter((x) => x.error).map((x) => `${x.label}: ${why(x.error)}`),
    ...held.map((x) => `${x.label} has no figures: ${/never downloaded/.test(x.headline ?? "") ? "prices its trades were held through were never downloaded" : "a check of its result failed"}. ${ids.length > 1 ? "The others are compared without it." : ""}`.trim())];
  if (!ids.length && !held.length) throw new Error(problems[0] ?? "None of the backtests could be run.");
  const open = ids.length ? ids : of(held).slice(0, 1);   // its own page says which check failed
  return { href: open.length > 1 ? `/compare?ids=${open.join(",")}` : `/r/${open[0]}`, ids: open, problems, reused: false };
}

const here = () => window.location.pathname + window.location.search;

/** `start` runs and opens the answer. `running` and `error` belong to the page that started it; `at` is the key of the one that was refused,
    so that the reason can stand beside the button that was pressed. */
export function useRun() {
  const nav = useNavigate();
  const busy = useRef(false);
  const [running, setRunning] = useState<string | null>(null);
  const [refused, setRefused] = useState<{ at: string; words: string } | null>(null);
  const start = useCallback(async (key: string, ask: () => Promise<RunAsk> | RunAsk): Promise<RunDone | null> => {
    if (busy.current) return null;
    busy.current = true;
    const from = here();
    setRunning(key); setRefused(null);
    void queryClient.invalidateQueries({ queryKey: WORK_KEY });
    try {
      const done = await runPlans(await ask());
      void queryClient.invalidateQueries({ queryKey: ["v12"] });
      if (here() === from) nav(done.href, { state: { reused: done.reused, id: done.ids[0] } });
      else toast.success("The answer you asked for is ready.", { action: { label: "Open", onClick: () => nav(done.href) }, duration: 12_000 });
      for (const p of done.problems) toast.error(p, { duration: 12_000 });
      return done;
    } catch (e) {
      const words = why(e as Error);
      setRefused({ at: key, words });
      if (here() !== from) toast.error(`The run you started did not finish. ${words}`, { duration: 12_000 });
      return null;
    } finally {
      busy.current = false;
      setRunning(null);
      void queryClient.invalidateQueries({ queryKey: WORK_KEY });
    }
  }, [nav]);
  return { start, running, error: refused?.words ?? null, at: refused?.at ?? null, clear: () => setRefused(null) };
}
