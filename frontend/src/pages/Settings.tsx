import { useMutation, useQuery } from "@tanstack/react-query";
import { Check, ExternalLink, KeyRound, Loader2, PlugZap, ShieldCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { ErrorBox, Loading, PageHeader, Panel } from "@/components/common";
import { Button, Field, Input, Select } from "@/components/ui";
import { api, queryClient, useJob } from "@/lib/api";
import { askAgainWhoAnswers } from "@/pages/v12/api";
import { ago, cn } from "@/lib/format";

const LLM_KEYS: Record<string, string> = { anthropic: "ANTHROPIC_API_KEY", openai: "OPENAI_API_KEY", gemini: "GEMINI_API_KEY", openrouter: "OPENROUTER_API_KEY" };
const DATA_KEYS = ["POLYGON_API_KEY", "DATABENTO_API_KEY", "ORATS_API_KEY"];
const ALPACA_KEYS = ["ALPACA_API_KEY", "ALPACA_API_SECRET"];
const ENGINE_HINT: Record<string, string> = {
  auto: "Automatic: with a model that can use tools (a hosted model, or a local one that supports tools), it writes a plan and Strata checks, runs and verifies it; otherwise the built-in readers answer as before.",
  tools: "The research agent: a model writes a research plan; Strata checks it, runs it twice and shows it to you in plain English. Always used. With no tool-capable model active, a question is answered with a message that says how to turn one on.",
  rules: "The built-in readers (the way before V11), always, whatever model is set up. Nothing is sent to a model by the research agent.",
  claude_code: "Claude Code on this computer: questions asked on the home page are answered by the Claude Code program installed here, through Strata's own research tools.",
};
/** V12: the one plain sentence under the choice "Claude Code on this computer". */
const CLAUDE_CODE_NOTE = "It runs the Claude Code installed on this computer with your own login, counts toward your Claude plan, and Strata never sees your login.";
/** V12: the models offered for the setting claude_code.model; the empty value leaves the choice to Claude Code itself. */
const CLAUDE_CODE_MODELS = [
  { value: "opus", label: "opus" }, { value: "sonnet", label: "sonnet" }, { value: "haiku", label: "haiku" }, { value: "fable", label: "fable" },
  { value: "", label: "Claude Code's own default" },
];
const ZONES = [{ value: "America/Los_Angeles", label: "Pacific" }, { value: "America/Denver", label: "Mountain" }, { value: "America/Chicago", label: "Central" }, { value: "America/New_York", label: "Eastern" }];

/** What has been spent against the hosted-model spending limit, from the server's own figures (GET /api/settings: llm.spend). */
function SpendUsed({ s: given }: { s: { usd: number | null; days: number; limit: number; unpriced_models?: string[] } }) {
  const usd = (v: number) => `$${v.toFixed(2)}`;
  // V11, after the evaluation: a limit that is not a finite number above zero is no limit, as the server's guard counts it (the
  // server sends 0 for such a limit; an infinite one used to arrive here as null and be shown as no limit while calls went through)
  const s = { ...given, limit: typeof given.limit === "number" && Number.isFinite(given.limit) && given.limit > 0 ? given.limit : 0 };
  const n = s.unpriced_models?.length || 0;
  const est = "estimated from the token counts the providers reported";
  // The amount used is unknown (usd is null): the server's record of use could not be read, or it gave an amount that is not a
  // finite number of zero or more (from a NaN price, for one). The guard then refuses every hosted call, as it does for any amount
  // that is not a finite number of zero or more, so such an amount is shown the same way (V11, after the evaluation)
  if (typeof s.usd !== "number" || !Number.isFinite(s.usd) || s.usd < 0) {
    return (
      <div className="text-2xs leading-snug text-muted" data-testid="spend-used">
        {s.limit > 0
          ? <span className="text-warn">The amount used in the last {s.days} days could not be read, so hosted models are not called until it can be.</span>
          : <>No limit is set, so hosted models are not called. The amount used in the last {s.days} days could not be read.</>}
      </div>
    );
  }
  const used = s.usd;
  // below the limit but showing as the limit in cents: say "just under" rather than show "$4.00 of $4.00" with calls still
  // allowed. Decided from the same formatted figures the line shows (V11, after the evaluation; the server gives the limit in
  // whole cents, the figure its guard compares with)
  const justUnder = s.limit > 0 && used < s.limit && usd(used) === usd(s.limit);
  return (
    <div className="text-2xs leading-snug text-muted" data-testid="spend-used">
      {s.limit > 0
        ? <>{justUnder ? "Just under" : "About"} {usd(used)} of {usd(s.limit)} used in the last {s.days} days ({est}).{used >= s.limit && <span className="text-warn"> The limit is used up: hosted models are not called until it is raised or earlier use falls outside the last {s.days} days.</span>}</>
        : <>No limit is set, so hosted models are not called.{used > 0 && <> About {usd(used)} was used in the last {s.days} days ({est}).</>}</>}
      {n > 0 && <> {n} model{n === 1 ? "" : "s"} without a usable price {n === 1 ? "is" : "are"} costed on the high side: {s.unpriced_models!.join(", ")}.</>}
    </div>
  );
}

/** How well requests are understood, measured on written sentences with known readings. The built-in reader can always be
    measured; the model-backed path only when a model is configured, and it is reported as not run until then. */
function EvalPanel() {
  const q = useQuery({ queryKey: ["nl-eval"], queryFn: () => api.get<any>("/api/ai/evaluation") });
  const meta = useQuery({ queryKey: ["ai-meta"], queryFn: () => api.get<any>("/api/ai/meta"), staleTime: 30_000 });
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId, (st) => { setJobId(null); queryClient.invalidateQueries({ queryKey: ["nl-eval"] }); if (st.status === "error") toast.error(st.error || "The evaluation did not finish"); });
  const run = useMutation({ mutationFn: (llm: boolean) => api.post<{ run_id: string }>(`/api/ai/evaluation?llm=${llm}`), onSuccess: (r) => setJobId(r.run_id), onError: (e: any) => toast.error(e.message) });
  const r = q.data || {};
  const model = meta.data?.llm?.active;
  const rows: [string, any, string][] = r.development ? [
    ["Development sentences", r.development, "The reader was corrected against these, so this says what was fixed."],
    ["Held-out sentences, first run", r.held_out_first_run, "Written afterwards and read once before anything was changed: the honest estimate for a sentence it has not seen."],
    ["Held-out sentences, now", r.held_out, "After fixing what the first run exposed. These sentences are no longer unseen."],
  ] : [];
  const busy = !!jobId || run.isPending;
  return (
    <Panel title="How well requests are understood" className="col-span-2">
      <div className="p-3 text-xs" data-testid="eval-panel">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-fg-2">150 written requests with known readings. A reading counts as wrong whether or not the reader said it was unsure; "silently wrong" is the kind that matters.</span>
          <span className="flex-1" />
          {r.run_at && <span className="text-muted">measured {ago(r.run_at)} · {r.interpreter}</span>}
          <Button size="sm" variant="outline" disabled={busy} onClick={() => run.mutate(false)} data-testid="eval-run">{busy ? <Loader2 className="animate-spin" /> : <Check />} Measure the built-in reader</Button>
          <Button size="sm" variant="outline" disabled={busy || !model} onClick={() => run.mutate(true)} title={model ? `Reads the same sentences with ${model}` : "No language model is configured"}>Measure with the configured model</Button>
        </div>
        {job && <div className="mt-2 text-muted">{job.message || "reading the sentences"}…</div>}
        {rows.length > 0 ? (
          <table className="tbl mt-2.5" data-testid="eval-table">
            <thead><tr><th>Set</th><th className="r">Sentences</th><th className="r">Read correctly</th><th className="r">Wrong, and said it was unsure</th><th className="r">Silently wrong</th><th>What it means</th></tr></thead>
            <tbody>{rows.map(([label, x, help]) => (
              <tr key={label}><td>{label}</td><td className="r num">{x.cases}</td><td className="r num">{x.correct} <span className="text-muted">({x.accuracy_pct}%)</span></td><td className="r num">{x.flagged}</td>
                <td className={cn("r num", x.silent > 0 ? "text-warn" : "text-up")}>{x.silent}{x.silent_pct !== undefined ? <span className="text-muted"> ({x.silent_pct}%)</span> : null}</td><td className="min-w-[280px] whitespace-normal text-muted">{help}</td></tr>
            ))}</tbody>
          </table>
        ) : <div className="mt-2 text-muted">{r.note || "Not measured on this installation yet."}</div>}
        <div className={cn("mt-2 rounded-sm border px-2.5 py-2", model ? "border-line" : "border-warn/40 bg-warn/5")} data-testid="eval-llm">
          {model ? <>A language model is configured ({model}). Its reading of the same sentences is measured separately and never mixed into the figures above.</>
            : <><span className="font-medium text-warn">Model-backed reading: NOT RUN.</span> No language model is configured, so nothing can be said about it. To measure it, add a key under <span className="text-fg">Model API keys</span> below (or start a local Ollama and choose it under AI interpreter), then press <span className="text-fg">Measure with the configured model</span>. It is never reported as passing without being run.</>}
        </div>
      </div>
    </Panel>
  );
}

export default function Settings() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/api/settings") });
  const acc = useQuery({ queryKey: ["alpaca-access"], queryFn: () => api.get<any>("/api/data/access/alpaca"), staleTime: 30_000 });
  const ollama = useQuery({ queryKey: ["ollama"], queryFn: () => api.get<{ models: string[] }>("/api/settings/ollama"), staleTime: 60_000 });
  const [draft, setDraft] = useState<Record<string, any>>({});
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [tests, setTests] = useState<Record<string, any>>({});
  const [spendText, setSpendText] = useState<string | null>(null); // what is typed, so that "0." can become "0.5"
  const [spendFresh, setSpendFresh] = useState<any>(null); // llm.spend fetched again after a provider test; cleared on save
  // the time limit as typed, so that the field can be emptied and a number typed digit by digit; nothing goes into the draft
  // while it is typed. It is read when the field is left and on Save: a whole number of minutes from 1 to 600 goes into the
  // draft, anything else puts back the value loaded from the server, with a note that stays until the field is edited again
  const [minutesText, setMinutesText] = useState<string | null>(null);
  const [minutesNote, setMinutesNote] = useState(false);
  useEffect(() => { if (q.data) setDraft(q.data.settings); }, [q.data]);
  const save = useMutation({
    mutationFn: (body: any) => api.put<any>("/api/settings", body),
    onSuccess: (d) => { setSpendFresh(null); setMinutesText(null); queryClient.setQueryData(["settings"], d); queryClient.invalidateQueries({ queryKey: ["ai-meta"] }); queryClient.invalidateQueries({ queryKey: ["sources"] }); void askAgainWhoAnswers(); setKeys({}); toast.success("Settings saved"); },
    onError: (e: any) => toast.error(e.message),
  });
  const test = useMutation({
    mutationFn: async (provider: string) => ({ provider, r: await api.post<any>("/api/settings/llm/test", { provider }) }),
    onSuccess: ({ provider, r }) => {
      setTests((t) => ({ ...t, [provider]: r })); queryClient.invalidateQueries({ queryKey: ["llm-usage"] });
      // a test call records usage: refresh the spending line only (refetching ["settings"] would reset unsaved edits in the draft)
      api.get<any>("/api/settings").then((x) => setSpendFresh(x.llm?.spend ?? null)).catch(() => {});
    },
  });
  const usage = useQuery({ queryKey: ["llm-usage"], queryFn: () => api.get<any>("/api/settings/llm/usage"), staleTime: 15_000 });
  // model discovery: ask the provider which models this account can use
  const [models, setModels] = useState<Record<string, { ok: boolean; models: string[]; error?: string }>>({});
  const discover = useMutation({
    mutationFn: async (provider: string) => ({ provider, r: await api.get<any>(`/api/settings/llm/models?provider=${provider}`) }),
    onSuccess: ({ provider, r }) => setModels((m) => ({ ...m, [provider]: r })),
  });
  // guided Alpaca connection: save the two keys (write-only), then make one small request to each API
  const [alpaca, setAlpaca] = useState<any>(null);
  const connect = useMutation({
    mutationFn: async () => {
      const secrets = Object.fromEntries(ALPACA_KEYS.filter((k) => keys[k]).map((k) => [k, keys[k]]));
      if (Object.keys(secrets).length) queryClient.setQueryData(["settings"], await api.put<any>("/api/settings", { settings: {}, secrets }));
      return api.post<any>("/api/data/alpaca/test");
    },
    onSuccess: (r) => { setAlpaca(r); setKeys((k) => Object.fromEntries(Object.entries(k).filter(([n]) => !ALPACA_KEYS.includes(n)))); queryClient.invalidateQueries({ queryKey: ["sources"] }); queryClient.invalidateQueries({ queryKey: ["coverage"] }); },
    onError: (e: any) => setAlpaca({ ok: false, message: e.message }),
  });
  useEffect(() => { if (location.hash === "#alpaca") setTimeout(() => document.getElementById("alpaca")?.scrollIntoView({ block: "start" }), 150); }, [q.isSuccess]);
  if (q.isLoading) return <Loading />;
  if (q.error) return <ErrorBox className="m-3" error={q.error} />;
  const d = q.data;
  const set = (k: string, v: any) => setDraft((x) => ({ ...x, [k]: v }));
  const engine: string = ["auto", "tools", "rules", "claude_code"].includes(draft["ai.engine"]) ? draft["ai.engine"] : "auto";
  // V12: the stored model of Claude Code ("opus" when never set, as the server's default); a value not in the list is still shown
  const ccModel: string = typeof draft["claude_code.model"] === "string" ? draft["claude_code.model"] : "opus";
  // only what was changed on this page is sent: the whole draft would also send back every setting as it was when the page was
  // loaded, and so undo a choice made elsewhere in the meantime (app.when_closed, chosen on the Status page or in the Mac
  // application's Quit question, for one)
  const changed = Object.fromEntries(Object.entries(draft).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(d.settings[k])));
  const MINUTES = "claude_code.max_minutes";
  const minutesShown = String(draft[MINUTES] ?? 30);
  // a time limit typed but not yet read counts as a change, so that Save can be pressed without leaving the field first
  const dirty = Object.keys(changed).length > 0 || Object.values(keys).some((v) => v !== undefined && v !== "")
    || (minutesText !== null && minutesText !== minutesShown);
  /** A whole number of minutes from 1 to 600, or null. */
  const minutes = (t: string) => (/^\d+$/.test(t.trim()) && Number(t) >= 1 && Number(t) <= 600 ? Number(t) : null);
  /** Reads what is typed in the time-limit field: the value, now in the draft; undefined when nothing is typed; null when it
      is not a valid value, and the field is then put back to the value loaded from the server, with the note. */
  const readMinutes = (): number | null | undefined => {
    if (minutesText === null) return undefined;
    const v = minutes(minutesText);
    setMinutesText(null);
    if (v === null) {
      set(MINUTES, d.settings[MINUTES]);
      setMinutesNote(true);
      return null;
    }
    set(MINUTES, v);
    return v;
  };
  const commit = () => {
    // an invalid time limit: this press saves nothing
    const v = readMinutes();
    if (v === null) return;
    // the value just read is not in `changed` yet (the draft is updated after this press)
    const settings = { ...changed };
    if (v !== undefined) {
      delete settings[MINUTES];
      if (JSON.stringify(v) !== JSON.stringify(d.settings[MINUTES])) settings[MINUTES] = v;
    }
    save.mutate({ settings, secrets: Object.fromEntries(Object.entries(keys).filter(([, x]) => x !== "")) });
  };
  const clearKey = (name: string) => confirm(`Remove the stored ${d.secrets[name].label} key?`) && save.mutate({ settings: {}, secrets: { [name]: "" } });
  const keyRow = (name: string) => {
    const s = d.secrets[name];
    return (
      <div key={name} className="flex flex-wrap items-center gap-x-2 gap-y-0.5">
        <span className="w-36 shrink-0 text-xs text-fg-2">{s.label}</span>
        <Input sz="sm" type="password" autoComplete="off" className="num flex-1" placeholder={s.set ? `${s.hint || "set"}  (${s.source})` : s.elsewhere ? "not set in this copy" : "not set"} value={keys[name] || ""} onChange={(e) => setKeys((k) => ({ ...k, [name]: e.target.value }))} />
        {s.set && s.source !== "environment variable" && <Button size="iconSm" variant="ghost" title="Remove stored key" onClick={() => clearKey(name)}><X /></Button>}
        <span className={cn("w-4", s.set ? "text-up" : "text-faint")}>{s.set ? <Check className="size-3.5" /> : null}</span>
        {!s.set && s.elsewhere && <div className="basis-full pl-[152px] text-2xs leading-snug text-warn" data-testid={`elsewhere-${name}`}>{s.elsewhere.note}</div>}
      </div>
    );
  };
  return (
    <div className="flex h-full flex-col">
      <PageHeader title="Settings"><Button variant="primary" disabled={!dirty || save.isPending} onClick={commit}
        // the field being edited keeps the focus on a press of Save, so that the press itself reads the time limit (a blur
        // first would read it on its own, and the press would then save around a value that was put back)
        onMouseDown={(e) => e.preventDefault()}>{save.isPending ? <Loader2 className="animate-spin" /> : <Check />} Save changes</Button></PageHeader>
      <div className="min-h-0 flex-1 overflow-auto">
        <div className="mx-auto grid max-w-[1100px] grid-cols-2 gap-3 p-4">
          <div className="col-span-2 text-xs">
            <Link className="text-info hover:underline" to="/status" data-testid="settings-status-link">Status: connections and historical data</Link>
          </div>
          <Panel title="AI interpreter" className="col-span-2">
            <div className="grid grid-cols-[1fr_1.2fr] gap-4 p-3">
              <div className="flex flex-col gap-2.5">
                <Field label="Who reads your requests" hint="The interpreter only turns your words into a structured draft. The engine computes every result.">
                  <Select value={draft["llm.provider"] || "auto"} onChange={(v) => set("llm.provider", v)} options={[
                    { value: "auto", label: "Automatic - first configured cloud model, else built-in" }, { value: "offline", label: "Built-in interpreter only (no model, no network)" },
                    ...d.llm.providers.map((p: any) => ({ value: p.id, label: p.label })),
                  ]} />
                </Field>
                <div className="rounded-sm border border-line bg-bg-0 px-2.5 py-2 text-xs">
                  <div className="label mb-0.5">Active now</div>
                  {d.llm.error ? <span className="text-warn">{d.llm.error} - falling back to the built-in interpreter</span> : <span className="text-fg">{d.llm.active || "Built-in rule-based interpreter"}</span>}
                </div>
                <div className="grid grid-cols-2 gap-2.5">
                  <Field label="If the model fails or is unavailable" hint="Either way you are told which interpreter read each request; a complex strategy is never silently handed to a weaker one.">
                    <Select value={draft["llm.fallback"] || "rules"} onChange={(v) => set("llm.fallback", v)} options={[{ value: "rules", label: "Use the built-in interpreter and say so" }, { value: "none", label: "Stop and report the failure" }]} />
                  </Field>
                  <Field label="How a question is answered" hint={ENGINE_HINT[engine]}>
                    <Select value={engine} onChange={(v) => set("ai.engine", v)} options={[
                      { value: "auto", label: "Automatic" },
                      { value: "tools", label: "The research agent" },
                      { value: "rules", label: "The built-in readers" },
                      { value: "claude_code", label: "Claude Code on this computer" }]} />
                    {engine === "claude_code" && <span className="text-2xs leading-snug text-muted" data-testid="claude-code-note">{CLAUDE_CODE_NOTE}</span>}
                  </Field>
                  <Field label="Claude Code's model" hint="Passed to Claude Code as its model when it answers a question. With Claude Code's own default, Strata names no model and the program uses its own choice.">
                    <Select value={ccModel} onChange={(v) => set("claude_code.model", v)} options={[
                      ...CLAUDE_CODE_MODELS,
                      ...(CLAUDE_CODE_MODELS.some((m) => m.value === ccModel) ? [] : [{ value: ccModel, label: ccModel }])]} />
                  </Field>
                  <Field label="Claude Code program" hint="Leave empty and Strata finds it by itself (on PATH, then the usual places it is installed to). Give the full path of the program only to use another one.">
                    <Input sz="sm" className="font-mono text-2xs" autoComplete="off" spellCheck={false} placeholder="found by itself" value={draft["claude_code.path"] ?? ""} data-testid="claude-code-path"
                      onChange={(e) => set("claude_code.path", e.target.value)} />
                  </Field>
                  <Field label="Time limit for one answer, in minutes" hint="An answer from Claude Code that takes longer is stopped and says so.">
                    <Input sz="sm" className="num" inputMode="numeric" value={minutesText ?? minutesShown} data-testid="claude-code-max-minutes"
                      onBlur={() => { readMinutes(); }}
                      onChange={(e) => {
                        setMinutesText(e.target.value);
                        setMinutesNote(false);
                      }} />
                    {minutesNote && <span className="text-2xs leading-snug text-warn" data-testid="max-minutes-note">Whole minutes from 1 to 600 only: the field was put back to {minutesShown}.</span>}
                  </Field>
                  {/* the values the built-in path acts on (strata/ai/agent.py, `_read`); the V7 values "check", "assist" and "model" are
                      read there as automatic, so they are shown as automatic rather than offered as different behaviour */}
                  <Field label="With the built-in readers, who reads first" hint="Only for the built-in path. Automatic: the built-in readers first with a local model, the model first with a hosted one. The model first: its reading is checked part by part against the built-in readers. The built-in readers first: the model reads only what they could not place. Alone: no model at all. Measured in V9: a small local model is less accurate than the built-in readers on the phrasings they know, and slower.">
                    <Select value={["rules", "model_first", "rules_first"].includes(draft["llm.mode"]) ? draft["llm.mode"] : "auto"} onChange={(v) => set("llm.mode", v)} options={[
                      { value: "auto", label: "Automatic" },
                      { value: "model_first", label: "The model first" },
                      { value: "rules_first", label: "The built-in readers first" },
                      { value: "rules", label: "The built-in readers alone" }]} />
                  </Field>
                  <Field label="Hosted-model spending limit (US$ per 30 days)" hint="A hosted model is not called at all until a limit is set here. Local models cost nothing and need none. The estimate uses the token counts the provider reports.">
                    <Input sz="sm" className="num" inputMode="decimal" value={spendText ?? String(draft["llm.spend_limit_usd"] ?? 0)} data-testid="spend-limit"
                      onChange={(e) => {
                        // whole cents only, the unit the server's guard compares in (V11, after the evaluation): digits, at most one point and
                        // at most two decimals, once spaces around it and one leading "$" are taken off. Anything else ("4,50", "1e3", "abc",
                        // a third decimal) leaves the field and the setting as they were: it is not reinterpreted, so a pasted "4,50" cannot
                        // become a limit of 450 dollars. Empty is 0, no limit.
                        let t = e.target.value.trim();
                        if (t.startsWith("$")) t = t.slice(1).trim();
                        const m = /^(\d*)(?:\.(\d*))?$/.exec(t);
                        if (!m || (m[2] ?? "").length > 2) return;
                        const v = t === "" || t === "." ? 0 : Number(t);
                        if (!Number.isFinite(v)) return;
                        setSpendText(t); set("llm.spend_limit_usd", v);
                      }} />
                    {(spendFresh || d.llm.spend) && <SpendUsed s={spendFresh || d.llm.spend} />}
                  </Field>
                  <Field label="Context asked of a local model (tokens)" hint="Left to the server this is the model's maximum, which made a 6 GB model occupy 13 GB and answer in minutes on this machine."><Input sz="sm" className="num" inputMode="numeric" value={draft["llm.ollama.context_tokens"] ?? 12288} onChange={(e) => set("llm.ollama.context_tokens", Math.max(2048, Math.min(131072, Number(e.target.value) || 12288)))} /></Field>
                  <Field label="New research starts in" hint="Quick research runs straight away and lists every assumption. Review first waits for you to confirm the interpretation.">
                    <Select value={draft["ai.exec_mode"] || "quick"} onChange={(v) => set("ai.exec_mode", v)} options={[{ value: "quick", label: "Quick research" }, { value: "review", label: "Review before running" }]} />
                  </Field>
                  <Field label="When a message could not be read" hint="The model may then suggest one rewrite of it, shown as a choice under the reply and never run by itself. The rewrite is only offered if it holds the same numbers and times as your message and the built-in reader can read it. Off by default: with the local models tested here, more of the suggestions that passed those checks were wrong than right (docs/V10_REPORT.md).">
                    <Select value={draft["llm.proposer"] || "off"} onChange={(v) => set("llm.proposer", v)} options={[{ value: "off", label: "Say what was not understood; no suggestion" }, { value: "schema", label: "Also show the model's one suggested rewrite" }, { value: "focused", label: "The same, with the model answering in free text" }]} />
                  </Field>
                  <Field label="A request with several parts" hint="Two conditions, a second step, several exits: the reading is shown and waits for your go-ahead before anything runs. A simple question is always answered at once, and a reading with something missing or unclear always waits.">
                    <Select value={draft["ai.confirm_complex"] === false ? "run" : "confirm"} onChange={(v) => set("ai.confirm_complex", v === "confirm")} options={[{ value: "confirm", label: "Show how it was read and wait for my go-ahead" }, { value: "run", label: "Run it straight away (the reading is still shown)" }]} />
                  </Field>
                  <Field label="Request timeout (seconds; 0 = the usual time for each provider)"><Input sz="sm" className="num" inputMode="numeric" value={draft["llm.timeout_seconds"] ?? 0} onChange={(e) => { const n = Number(e.target.value) || 0; set("llm.timeout_seconds", n <= 0 ? 0 : Math.max(5, Math.min(600, n))) }} /></Field>
                  <Field label="Retries on a transient error" hint="Rate limits and server errors are retried with a growing delay. Authentication and request errors are not."><Input sz="sm" className="num" inputMode="numeric" value={draft["llm.max_retries"] ?? 2} onChange={(e) => set("llm.max_retries", Math.max(0, Math.min(6, Number(e.target.value) || 0)))} /></Field>
                </div>
                <p className="text-2xs leading-relaxed text-muted">
                  With no key, a built-in interpreter handles the common phrasings (entries, exits, previous-day moves, gaps, VWAP, streaks, sweeps, comparisons).
                  A language model accepts freer wording. Either way the model can only choose from a fixed list of tools; it cannot run code, write SQL or state a result.
                  Requests to Claude opt in to server-side refusal fallbacks, so a declined request is retried on another Claude model in the same call.
                </p>
              </div>
              <div className="flex flex-col gap-1.5">
                <div className="label">Providers</div>
                {d.llm.providers.map((p: any) => (
                  <div key={p.id} className="grid grid-cols-[110px_1fr_auto] items-center gap-2" title={models[p.id]?.error}>
                    <span className="text-xs text-fg-2">{p.label}</span>
                    {p.id === "ollama"
                      ? <Select sz="sm" value={draft["llm.model.ollama"] || ""} onChange={(v) => set("llm.model.ollama", v)} options={[{ value: "", label: ollama.data?.models.length ? "first installed model" : "no local server found" }, ...(ollama.data?.models || []).map((m) => ({ value: m, label: m }))]} />
                      : <>
                          <Input sz="sm" className="font-mono text-2xs" list={`models-${p.id}`} value={draft[`llm.model.${p.id}`] ?? ""} placeholder={p.default_model} onChange={(e) => set(`llm.model.${p.id}`, e.target.value)} />
                          <datalist id={`models-${p.id}`}>{(models[p.id]?.models || []).map((m) => <option key={m} value={m} />)}</datalist>
                        </>}
                    <div className="flex items-center gap-1.5">
                      {p.id !== "ollama" && <Button size="sm" variant="ghost" title="Ask the provider which models this account can use" disabled={discover.isPending || (p.needs_key && !p.configured && p.id !== "openrouter")} onClick={() => discover.mutate(p.id)}>{discover.isPending && discover.variables === p.id ? <Loader2 className="animate-spin" /> : null}{models[p.id] ? (models[p.id].ok ? `${models[p.id].models.length} models` : "failed") : "List models"}</Button>}
                      <Button size="sm" variant="outline" disabled={test.isPending || (p.needs_key && !p.configured)} onClick={() => test.mutate(p.id)}>{test.isPending && test.variables === p.id ? <Loader2 className="animate-spin" /> : null} Test</Button>
                      <span className="w-40 truncate text-2xs" title={tests[p.id]?.error}>{tests[p.id] ? (tests[p.id].ok ? <span className="text-up">answered ({tests[p.id].model?.split(":").slice(1).join(":")})</span> : <span className="text-down">{tests[p.id].error}</span>) : p.needs_key ? (p.configured ? <span className="text-muted">key set</span> : <span className="text-faint">no key</span>) : <span className="text-muted">local</span>}</span>
                    </div>
                  </div>
                ))}
                <Field label="Ollama URL" className="mt-1"><Input sz="sm" className="font-mono text-2xs" value={draft["llm.ollama_url"] || ""} onChange={(e) => set("llm.ollama_url", e.target.value)} /></Field>
              </div>
            </div>
          </Panel>
          <EvalPanel />
          <Panel title={<span className="flex items-center gap-1.5"><PlugZap className="size-3" /> Connect a free Alpaca account</span>} className="col-span-2">
            <div id="alpaca" className="grid grid-cols-[1.1fr_1fr] gap-5 p-3">
              <div className="text-xs leading-relaxed text-fg-2">
                {acc.data?.verified ? (
                  <p className="text-muted" data-testid="alpaca-measured">Measured with the key stored here ({String(acc.data.run_at || "").slice(0, 10)}): {(acc.data.summary || []).filter((x: string) => /matrix|history starts|Stock minute/.test(x)).join(" ")} No bid/ask history exists on any Alpaca plan: its option data is trade prints. The full report is under <a className="text-info hover:underline" href="/data?tab=readiness">Data, Readiness</a>. Strata only reads market data with the key; it has no code that can place an order.</p>
                ) : (
                  <p className="text-muted">Alpaca documents, for its free account, 1-minute stock bars since 2016 and 1-minute option trade bars since early 2024 (no bid/ask history on any plan). That is the provider's description: what this account actually returns is established only by the access test under <a className="text-info hover:underline" href="/data?tab=readiness">Data, Readiness</a>, which stays BLOCKED until a key is stored here. Strata only reads market data with it; it has no code that can place an order.</p>
                )}
                <ol className="mt-2.5 flex list-inside list-decimal flex-col gap-1.5">
                  <li>Create a free account at <a className="text-info hover:underline" href="https://alpaca.markets" target="_blank" rel="noreferrer">alpaca.markets <ExternalLink className="inline size-3" /></a>. A paper-trading account is enough; no deposit is needed.</li>
                  <li>In the Alpaca dashboard, open <span className="text-fg">API Keys</span> and generate a key. You get a key ID and a secret.</li>
                  <li>Paste both on the right and press <span className="text-fg">Save and test</span>. Strata makes one small request to the stock API and one to the options API to confirm they work.</li>
                </ol>
                <p className="mt-2.5 text-2xs text-muted">The free feed is delayed 15 minutes, which does not matter for history. Requests are throttled to stay inside the free limit of 200 per minute, and unusually large downloads still ask you first.</p>
              </div>
              <div className="flex flex-col gap-1.5">
                {ALPACA_KEYS.map(keyRow)}
                <div className="mt-1.5 flex items-center gap-2">
                  <Button variant="primary" size="sm" disabled={connect.isPending || (!ALPACA_KEYS.every((k) => keys[k] || d.secrets[k]?.set))} onClick={() => connect.mutate()}>{connect.isPending ? <Loader2 className="animate-spin" /> : <PlugZap />} {ALPACA_KEYS.some((k) => keys[k]) ? "Save and test" : "Test connection"}</Button>
                  {!ALPACA_KEYS.every((k) => keys[k] || d.secrets[k]?.set) && <span className="text-2xs text-muted">Both the key ID and the secret are needed.</span>}
                </div>
                {alpaca && (
                  <div className={cn("mt-1 rounded-sm border px-2.5 py-2 text-xs", alpaca.ok ? "border-up/40 bg-up/5" : "border-down/40 bg-down/5")} data-testid="alpaca-result">
                    <div className={alpaca.ok ? "text-up" : "text-down"}>{alpaca.ok ? "Connected" : "Not connected"}</div>
                    <div className="mt-0.5 text-fg-2">{alpaca.message}</div>
                    {alpaca.ok && <div className="mt-1 flex gap-3 text-2xs text-muted"><span>{alpaca.stocks ? "✓" : "✕"} stock bars</span><span>{alpaca.options ? "✓" : "✕"} option contracts and trade bars</span></div>}
                    {alpaca.ok && <div className="mt-1 text-2xs text-muted">Nothing was downloaded. The lab now fetches what a question needs, for the sessions that need it.</div>}
                  </div>
                )}
              </div>
            </div>
          </Panel>
          <Panel title={<span className="flex items-center gap-1.5"><KeyRound className="size-3" /> Model API keys</span>}>
            <div className="flex flex-col gap-1.5 p-3">{Object.values(LLM_KEYS).map(keyRow)}</div>
          </Panel>
          <Panel title={<span className="flex items-center gap-1.5"><KeyRound className="size-3" /> Data provider keys</span>}>
            <div className="flex flex-col gap-1.5 p-3">
              {DATA_KEYS.map(keyRow)}
              <p className="mt-1 text-2xs leading-relaxed text-muted">Yahoo, Cboe, DoltHub and the open option archive need no key. Alpaca's free account adds 1-minute stock bars since 2016 and option trade bars since January 2024. Paid providers are only ever called when you start a download yourself.</p>
            </div>
          </Panel>
          <Panel title="Preferences">
            <div className="grid grid-cols-2 gap-2.5 p-3">
              <Field label="Clock times without a timezone are" hint="Until you choose a zone, “buy at 10:15” is read as New York time and said so; a time that cannot be New York time is read in the one zone that fits, and asked about when more than one does. Choose your zone and every such time is read in it. The reading always shows the New York time as well.">
                <Select value={draft["ui.timezone_confirmed"] ? (draft["ui.timezone"] || "America/Los_Angeles") : "__ny"}
                  onChange={(v) => { if (v === "__ny") set("ui.timezone_confirmed", false); else { set("ui.timezone", v); set("ui.timezone_confirmed", true); } }}
                  options={[{ value: "__ny", label: "New York time, unless the message says otherwise" }, ...ZONES]} /></Field>
              <Field label="Default symbol"><Input className="num uppercase" value={draft["data.default_symbol"] || ""} onChange={(e) => set("data.default_symbol", e.target.value.toUpperCase())} /></Field>
            </div>
          </Panel>
          <Panel title="Model usage (last 30 days)">
            <div className="p-3 text-xs">
              {usage.data?.rows?.length ? (
                <table className="w-full text-2xs">
                  <thead><tr className="text-left text-muted"><th className="pb-1 font-normal">Model</th><th className="pb-1 font-normal">Used for</th><th className="pb-1 text-right font-normal">Calls</th><th className="pb-1 text-right font-normal">Tokens in</th><th className="pb-1 text-right font-normal">Tokens out</th></tr></thead>
                  <tbody>
                    {usage.data.rows.map((r: any, i: number) => <tr key={i} className="border-t border-line"><td className="py-1 font-mono">{r.provider}:{r.model}</td><td className="py-1 text-fg-2">{r.purpose}</td><td className="num py-1 text-right">{r.calls}</td><td className="num py-1 text-right">{(r.input_tokens || 0).toLocaleString()}</td><td className="num py-1 text-right">{(r.output_tokens || 0).toLocaleString()}</td></tr>)}
                    <tr className="border-t border-line text-fg"><td className="py-1" colSpan={2}>Total</td><td className="num py-1 text-right">{usage.data.calls}</td><td className="num py-1 text-right">{usage.data.input_tokens.toLocaleString()}</td><td className="num py-1 text-right">{usage.data.output_tokens.toLocaleString()}</td></tr>
                  </tbody>
                </table>
              ) : <span className="text-muted">No model has been called. The built-in interpreter uses no tokens.</span>}
              <p className="mt-2 text-2xs leading-relaxed text-muted">Token counts are the ones the provider reported for each request. Cost depends on your plan with that provider.</p>
            </div>
          </Panel>
          <Panel title={<span className="flex items-center gap-1.5"><ShieldCheck className="size-3" /> How keys are handled</span>}>
            <ul className="list-inside list-disc space-y-1 p-3 text-2xs leading-relaxed text-muted">
              <li>Keys are stored in the <span className="text-fg-2">{d.secret_store?.label || "local credential store"}</span> on this machine (or read from environment variables) and used only by the backend. They are never written to the database, logs, exports or model prompts.</li>
              <li>They are write-only here: the browser only ever receives the last four characters as a hint.</li>
              <li>Model requests contain your typed request, the current draft and the names and date ranges of stored datasets - never prices, trades or account details.</li>
              <li>Nothing that costs money is triggered automatically: the “Test” button sends one tiny request, and paid data sources never start on their own.</li>
            </ul>
          </Panel>
        </div>
      </div>
    </div>
  );
}
