/* Who answers a typed question, and where it goes when it is sent. One rule for every box in the application: a question is
   sent only to an answerer that is known and named beside the box. While that is not known, nothing is sent and the text stays. */
import { useEffect, useState } from "react";
import { checkClaudeAgain, useAskStatus, type AskStatus } from "@/pages/v12/api";

export type Who =
  | { state: "checking" }
  | { state: "unknown"; why: string }
  | { state: "claude"; name: string }
  | { state: "blocked"; why: string; next: string; signIn: boolean }
  | { state: "other"; kind: "built_in" | "local" | "provider"; name: string; claudeFound: boolean };

/** "2.1.339 (Claude Code)", as the program reports itself, written "2.1.339". */
const bare = (v: string | null | undefined) => (v || "").replace(/\s*\(claude code\)\s*$/i, "").trim();

export function whoFrom(status: AskStatus | undefined, failed: string | null): Who {
  if (!status) return failed ? { state: "unknown", why: failed } : { state: "checking" };
  const cc = status.claude_code;
  if (status.chosen) {
    if (cc?.ready) return { state: "claude", name: ["Claude Code", bare(cc.version)].filter(Boolean).join(" ") };
    return { state: "blocked", why: cc?.problem || "Claude Code is chosen to answer, but it is not ready.", next: cc?.what_to_do || "", signIn: !!cc?.found && cc.signed_in === false };
  }
  const o = status.otherwise;
  return { state: "other", kind: o?.kind ?? "built_in", name: o?.name || "Strata's own reader", claudeFound: !!cc?.found };
}

/** Where a question goes. `early`: it was sent before the answerer was known; then only the assistant the owner chose may still
    get it, and any other answerer is named first. */
export function routeOf(w: Who, early = false): "claude" | "other" | "hold" {
  if (w.state === "claude") return "claude";
  if (w.state === "other") return early ? "hold" : "other";
  return "hold";
}

const PATIENCE = 8000;

export function useWho(): { who: Who; again: () => void } {
  const q = useAskStatus();
  const [late, setLate] = useState(false);
  const waiting = !q.data && !q.isError;
  useEffect(() => {
    if (!waiting) { setLate(false); return; }
    const t = setTimeout(() => setLate(true), PATIENCE);
    return () => clearTimeout(t);
  }, [waiting]);
  const failed = q.isError ? "Strata's engine did not say who answers questions." : late ? "Strata's engine has not said who answers questions." : null;
  const again = () => { setLate(false); void checkClaudeAgain().catch(() => q.refetch()); };
  return { who: whoFrom(q.data, failed), again };
}
