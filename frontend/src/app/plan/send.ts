/* The two plan routes: what a plan would calculate (POST /api/plan/check) and calculating it (POST /api/plan/run).
   A refusal arrives as {"error": {kind, message, problems}} with an HTTP status; it is thrown in the engine's own words. */
import { ENGINE_OLDER, engineIsOlder, UNREACHABLE } from "@/lib/api";

export type Plan = Record<string, any>;
export interface Problem { path: string; message: string }

export type CheckAnswer =
  | { valid: true; kind: string; reading: string; parts: { path: string; role: string; text: string }[] }
  | { valid: false; message: string; problems: Problem[]; hint?: string };

/** `reused`: an identical current result was found and returned instead of calculating and storing a copy. */
export interface RunAnswer { result_id: string; status: "confirmed" | "withheld" | string; headline: string | null; reused?: boolean;
  /** why the answer is not filed as changed from the result it was asked from (that one was deleted, or is another kind) */
  not_linked?: string }

export class PlanRefusal extends Error {
  constructor(public status: number, public kind: string, message: string, public problems: Problem[] = []) { super(message); }
}

const problemsOf = (x: any): Problem[] =>
  Array.isArray(x) ? x.map((p) => ({ path: String(p?.path ?? "(the plan)"), message: String(p?.message ?? p) })) : [];

export async function post(path: string, body: unknown): Promise<any> {
  let res: Response;
  try {
    res = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new PlanRefusal(0, "unreachable", UNREACHABLE);
  }
  const text = await res.text();
  let data: any = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  const err = data && typeof data === "object" ? data.error : null;
  if (err && typeof err === "object") {
    throw new PlanRefusal(res.status, String(err.kind ?? "error"), String(err.message ?? "The engine refused the plan."), problemsOf(err.problems));
  }
  if (!res.ok) {
    let msg: any = data && typeof data === "object" && data.detail ? data.detail : typeof data === "string" && data ? data : res.statusText;
    if (Array.isArray(msg)) msg = msg.map((e: any) => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
    throw new PlanRefusal(res.status, "http", engineIsOlder(path, res.status, msg) ? ENGINE_OLDER : String(msg || `The engine answered ${res.status}.`).slice(0, 800));
  }
  return data;
}

/** What the plan would calculate, or why it cannot be calculated as written. Nothing is run. */
export async function checkPlan(plan: Plan): Promise<CheckAnswer> {
  const d = await post("/api/plan/check", { plan });
  if (d?.valid === true) return { valid: true, kind: String(d.kind ?? ""), reading: String(d.reading ?? ""), parts: Array.isArray(d.parts) ? d.parts : [] };
  return { valid: false, message: String(d?.message ?? "The plan cannot be calculated as written."), problems: problemsOf(d?.problems), hint: d?.hint };
}

/** Run exactly this plan; the result is stored under an id of its own (the same plan on the same data: the same id).
    `from`: the result this one was changed from, so that each one's page links to the other; `changes`: what was changed, in words. */
export async function runPlan(plan: Plan, question: string, from?: string, changes?: string[]): Promise<RunAnswer> {
  const d = await post("/api/plan/run", { plan, question, ...(from ? { run_again_from: from } : {}), ...(changes?.length ? { changes } : {}) });
  if (!d || typeof d.result_id !== "string" || !d.result_id) throw new PlanRefusal(200, "no_result", "The engine answered without a result, so there is nothing to open.");
  return { result_id: d.result_id, status: String(d.status ?? ""), headline: d.headline ?? null, reused: d.reused === true, ...(d.not_linked ? { not_linked: String(d.not_linked) } : {}) };
}
