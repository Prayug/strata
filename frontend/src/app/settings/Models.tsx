/* The AI models other than Claude Code: which one, its key, what it may spend, and how it is used. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { api, queryClient } from "@/lib/api";
import { int } from "@/pages/v12/format";
import { Table } from "@/pages/v12/ui";
import { FieldBox } from "../Fields";
import type { Stored } from "./SettingsPage";

export interface Spend { usd: number | null; days: number; limit: number; unpriced_models?: string[] }
export interface Provider { id: string; label: string; model: string | null; default_model: string; configured: boolean | null; needs_key: boolean }
export interface Llm { providers: Provider[]; active: string | null; error: string | null; spend?: Spend }
const KEY_OF: Record<string, string> = { anthropic: "ANTHROPIC_API_KEY", openai: "OPENAI_API_KEY", gemini: "GEMINI_API_KEY", openrouter: "OPENROUTER_API_KEY" };

const amount = (v: number) => `$${v.toFixed(2)}`;
/** What has been spent against the limit, in the server's own figures. A limit that is no finite number above zero is no limit, and an
    amount that is no finite number of zero or more is unknown: the server's guard refuses every call then, and the line says so. */
export function spentWords(given: Spend): { text: string; warn: boolean } {
  const limit = Number.isFinite(given.limit) && given.limit > 0 ? given.limit : 0, days = given.days, usd = given.usd;
  if (typeof usd !== "number" || !Number.isFinite(usd) || usd < 0) {
    return limit > 0 ? { text: `The amount used in the last ${days} days could not be read, so hosted models are not called until it can be.`, warn: true }
      : { text: `No limit is set, so hosted models are not called. The amount used in the last ${days} days could not be read.`, warn: false };
  }
  const est = "estimated from the token counts the providers reported", n = given.unpriced_models?.length ?? 0;
  // below the limit but the same in cents: "just under", because calls are still allowed
  const near = limit > 0 && usd < limit && amount(usd) === amount(limit) ? "Just under" : "About";
  const used = limit > 0
    ? `${near} ${amount(usd)} of ${amount(limit)} used in the last ${days} days (${est}).${usd >= limit ? ` The limit is used up: hosted models are not called until it is raised or earlier use falls outside the last ${days} days.` : ""}`
    : `No limit is set, so hosted models are not called.${usd > 0 ? ` About ${amount(usd)} was used in the last ${days} days (${est}).` : ""}`;
  return { text: used + (n ? ` ${n} model${n === 1 ? "" : "s"} without a usable price ${n === 1 ? "is" : "are"} costed on the high side: ${given.unpriced_models!.join(", ")}.` : ""), warn: limit > 0 && usd >= limit };
}

/** What is typed as a dollar limit: whole cents only, the unit the server compares in. Anything else ("4,50", "1e3", a third decimal)
    is not reinterpreted, so a pasted "4,50" cannot become 450 dollars. */
export function dollarsTyped(raw: string): { text: string; value: number } | null {
  let t = raw.trim();
  if (t.startsWith("$")) t = t.slice(1).trim();
  const m = /^(\d*)(?:\.(\d*))?$/.exec(t);
  if (!m || (m[2] ?? "").length > 2) return null;
  const value = t === "" || t === "." ? 0 : Number(t);
  return Number.isFinite(value) ? { text: t, value } : null;
}

export function Models({ d, draft, set, engine, keyRow }: { d: Stored; draft: Record<string, any>; set: (k: string, v: any) => void; engine: string; keyRow: (name: string) => ReactNode }) {
  const ollama = useQuery({ queryKey: ["ollama"], queryFn: () => api.get<{ models: string[] }>("/api/settings/ollama"), staleTime: 60_000 });
  const usage = useQuery({ queryKey: ["llm-usage"], queryFn: () => api.get<{ rows: { provider: string; model: string; purpose: string; calls: number; input_tokens: number; output_tokens: number }[]; calls: number }>("/api/settings/llm/usage"), staleTime: 15_000 });
  const [typed, setTyped] = useState<string | null>(null);   // the limit as typed, so that "0." can become "0.5"
  const [fresh, setFresh] = useState<Spend | null>(null);     // the amount used, asked for again after a test
  const [told, setTold] = useState<Record<string, string>>({});
  const test = useMutation({
    mutationFn: async (p: Provider) => ({ p, r: await api.post<{ ok: boolean; model?: string; error?: string }>("/api/settings/llm/test", { provider: p.id }) }),
    onSuccess: ({ p, r }) => {
      setTold((t) => ({ ...t, [p.id]: r.ok ? `It answered (${r.model?.split(":").slice(1).join(":") || "its model"}).` : r.error || "It did not answer." }));
      void queryClient.invalidateQueries({ queryKey: ["llm-usage"] });
      // a test records use: only this line is asked for again (fetching all settings again would undo what is typed and not saved)
      api.get<Stored>("/api/settings").then((x) => setFresh(x.llm?.spend ?? null)).catch(() => {});
    },
    onError: (e, p) => setTold((t) => ({ ...t, [p.id]: (e as Error).message })),
  });
  const names = useMutation({
    mutationFn: async (id: string) => ({ id, r: await api.get<{ ok: boolean; models: string[]; error?: string }>(`/api/settings/llm/models?provider=${id}`) }),
    onSuccess: ({ id, r }) => setTold((t) => ({ ...t, [id]: r.ok ? `It offers: ${r.models.slice(0, 12).join(", ")}${r.models.length > 12 ? ` and ${r.models.length - 12} more` : ""}` : r.error || "It gave no list." })),
    onError: (e, id) => setTold((t) => ({ ...t, [id]: (e as Error).message })),
  });
  const s = (typed !== null && Number(draft["llm.spend_limit_usd"]) !== Number(d.settings["llm.spend_limit_usd"])) ? null : fresh ?? d.llm.spend ?? null;
  const spent = s && spentWords(s);
  const local = d.llm.providers.find((p) => p.id === "ollama");
  const choice = (k: string, label: string, choices: [string, string][], note?: ReactNode, fallback = choices[0][0]) =>
    <FieldBox label={label} type="choice" value={String(draft[k] ?? fallback)} onChange={(v) => set(k, v)} choices={choices} note={note} />;
  return (
    <div id="models" className="set-models">
      <div className="flds">
        {choice("llm.provider", "Which model", [["auto", "The first one with a key"], ["offline", "None"], ...d.llm.providers.map((p) => [p.id, p.label] as [string, string])], d.llm.error ? <span className="warn">{d.llm.error}</span> : `Now: ${d.llm.active || "none is set up"}.`)}
        <FieldBox label="Most it may cost in 30 days" type="dollars" before="$" value={typed ?? String(draft["llm.spend_limit_usd"] ?? 0)} testid="spend-limit"
          onChange={(v) => { const x = dollarsTyped(v); if (x) { setTyped(x.text); set("llm.spend_limit_usd", x.value); } }} note="A model on this Mac costs nothing and needs no limit." />
        <FieldBox label="When it cannot answer" type="choice" value={engine === "tools" ? "tools" : "auto"} onChange={(v) => { if (engine === "auto" || engine === "tools") set("ai.engine", v); }} disabled={engine !== "auto" && engine !== "tools"}
          choices={[["auto", "Strata’s own reader answers"], ["tools", "It says so and answers nothing"]]} />
      </div>
      {spent && <p className={spent.warn ? "note warn" : "note"} data-testid="spend-used">{spent.text}</p>}
      <h3>Models and keys</h3>
      {d.llm.providers.filter((p) => p.id !== "ollama").map((p) => (
        <div key={p.id} className="set-provider">
          {keyRow(KEY_OF[p.id])}
          <FieldBox label={`${p.label}, model`} type="text" value={draft[`llm.model.${p.id}`] ?? ""} onChange={(v) => set(`llm.model.${p.id}`, v)} placeholder={p.default_model} />
          <button type="button" className="lnk quiet" disabled={!p.configured || test.isPending} onClick={() => test.mutate(p)}>{test.isPending && test.variables?.id === p.id ? "Asking…" : "Test"}</button>
          <button type="button" className="lnk quiet" disabled={(!p.configured && p.id !== "openrouter") || names.isPending} onClick={() => names.mutate(p.id)}>Its models</button>
          {told[p.id] && <p className="note" role="status">{told[p.id]}</p>}
        </div>
      ))}
      {local && (
        <div className="set-provider">
          <FieldBox label="On this Mac, with Ollama" type="choice" value={draft["llm.model.ollama"] || ""} onChange={(v) => set("llm.model.ollama", v)} choices={[["", ollama.data?.models.length ? "Its first model" : "Ollama is not running"], ...(ollama.data?.models ?? []).map((m) => [m, m] as [string, string])]} />
          <FieldBox label="Its address" type="text" value={draft["llm.ollama_url"] || ""} onChange={(v) => set("llm.ollama_url", v)} />
          <FieldBox label="Context it is given" type="int" after="tokens" value={String(draft["llm.ollama.context_tokens"] ?? 12288)} onChange={(v) => set("llm.ollama.context_tokens", Math.max(0, Math.min(131072, Number(v.replace(/\D/g, "")) || 0)))} note="2,048 at the least. More memory is used the more it is given." />
          <button type="button" className="lnk quiet" disabled={test.isPending} onClick={() => test.mutate(local)}>{test.isPending && test.variables?.id === "ollama" ? "Asking…" : "Test"}</button>
          {told.ollama && <p className="note" role="status">{told.ollama}</p>}
        </div>
      )}
      <details className="more">
        <summary>How a model is used</summary>
        <div className="flds">
          {choice("llm.fallback", "When it fails", [["rules", "Strata’s own reader takes over and says so"], ["none", "Stop and say so"]])}
          <FieldBox label="In the notebook, who reads first" type="choice" value={["rules", "model_first", "rules_first"].includes(draft["llm.mode"]) ? draft["llm.mode"] : "auto"} onChange={(v) => set("llm.mode", v)}
            choices={[["auto", "Automatic"], ["model_first", "The model"], ["rules_first", "Strata’s own reader"], ["rules", "Strata’s own reader alone"]]} />
          {choice("ai.exec_mode", "New research in the notebook", [["quick", "Runs at once and lists what it assumed"], ["review", "Shows how it was read and waits"]])}
          <FieldBox label="A request with several parts" type="choice" value={draft["ai.confirm_complex"] === false ? "run" : "confirm"} onChange={(v) => set("ai.confirm_complex", v === "confirm")} choices={[["confirm", "Shows how it was read and waits"], ["run", "Runs at once"]]} />
          {choice("llm.proposer", "A message that could not be read", [["off", "Say what was not understood"], ["schema", "Also offer one rewrite of it"], ["focused", "The same, in the model’s free text"]], "A rewrite is never run by itself.")}
          <FieldBox label="Longest wait" type="int" after="seconds" value={String(draft["llm.timeout_seconds"] ?? 0)} onChange={(v) => set("llm.timeout_seconds", Math.min(600, Number(v.replace(/\D/g, "")) || 0))} note="0: the usual time of each provider." />
          <FieldBox label="Tries after a passing error" type="int" value={String(draft["llm.max_retries"] ?? 2)} onChange={(v) => set("llm.max_retries", Math.min(6, Number(v.replace(/\D/g, "")) || 0))} />
        </div>
      </details>
      <h3>Used in the last 30 days</h3>
      {usage.data?.rows?.length ? (
        <Table label="Models used" rowKey={(r) => `${r.provider}:${r.model}:${r.purpose}`} rows={usage.data.rows} columns={[
          { key: "model", label: "Model", render: (r) => `${r.provider}: ${r.model}` }, { key: "purpose", label: "For" }, { key: "calls", label: "Calls", right: true, render: (r) => int(r.calls) },
          { key: "input_tokens", label: "Tokens in", right: true, render: (r) => int(r.input_tokens || 0) }, { key: "output_tokens", label: "Tokens out", right: true, render: (r) => int(r.output_tokens || 0) }]} />
      ) : <p className="note">No model has been called.</p>}
    </div>
  );
}
