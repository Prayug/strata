/* Settings: who answers a typed question, how clock times are read, the key for market data, and everything rarer in parts that open.
   Only what was changed on this page is saved: the whole form would also send back every setting as it was when the page was loaded, and
   so undo a choice made elsewhere in the meantime. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { Failed } from "@/components/common";
import { api, queryClient } from "@/lib/api";
import { askAgainWhoAnswers } from "@/pages/v12/api";
import { FieldBox } from "../Fields";
import { Fold } from "../Fold";
import { useWho } from "../who";
import { Alpaca, ALPACA_KEYS } from "./Alpaca";
import { KeyRow, type Secret } from "./KeyRow";
import { Models, type Llm } from "./Models";
import { Reader } from "./Reader";
import "./settings.css";

const DATA_KEYS = ["POLYGON_API_KEY", "DATABENTO_API_KEY", "ORATS_API_KEY"];
const ZONES: [string, string][] = [["__ny", "New York time, unless the question says otherwise"], ["America/Los_Angeles", "Pacific time"], ["America/Denver", "Mountain time"], ["America/Chicago", "Central time"], ["America/New_York", "New York time"]];
const CLAUDE_MODELS: [string, string][] = [["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"], ["fable", "Fable"], ["", "Claude Code’s own choice"]];
const MINUTES = "claude_code.max_minutes";
/** A whole number of minutes from 1 to 600, or null. */
const minutesOf = (t: string) => (/^\d+$/.test(t.trim()) && Number(t) >= 1 && Number(t) <= 600 ? Number(t) : null);

export interface Stored { settings: Record<string, any>; secrets: Record<string, Secret>; secret_store?: { label?: string }; llm: Llm }

const WAYS: [string, string, string][] = [
  ["claude_code", "Claude Code on this Mac", "Plain English, follow-up questions included. It runs with your own login and counts toward your Claude plan; Strata never sees your login."],
  ["rules", "Strata’s own reader", "No AI. It understands the common ways of asking, and nothing leaves this Mac."],
  ["auto", "An AI model you set up yourself", "One you have a key for, or one running on this Mac, chosen under “Other AI models” below. While none is set up, Strata’s own reader answers."],
];

/** What was typed here and is not saved yet. It stays while Strata is open and is written nowhere: a look at another page does not lose it. */
const unsaved: { typed: Record<string, any>; keys: Record<string, string>; minutes: string | null } = { typed: {}, keys: {}, minutes: null };

export default function SettingsPage() {
  const q = useQuery({ queryKey: ["settings"], queryFn: () => api.get<Stored>("/api/settings") });
  const { hash } = useLocation();
  const { who } = useWho();
  const [typed, setTyped] = useState(unsaved.typed);
  const draft: Record<string, any> = { ...q.data?.settings, ...typed };
  const [keys, setKeys] = useState(unsaved.keys);
  // the time limit as typed, so that the field can be emptied and a number typed digit by digit; it is read when the field is left and
  // on Save: anything but a whole number from 1 to 600 puts back the stored value, with a note
  const [minutes, setMinutes] = useState(unsaved.minutes);
  const [minutesNote, setMinutesNote] = useState(false);
  useEffect(() => { Object.assign(unsaved, { typed, keys, minutes }); }, [typed, keys, minutes]);
  const nav = useNavigate(), open = useRef(false);     // something typed is not saved
  useEffect(() => () => {
    if (open.current) toast("What you changed under Settings is not saved yet.", { action: { label: "Back to Settings", onClick: () => nav("/settings") } });
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (q.isSuccess && hash) setTimeout(() => document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" }), 60); }, [q.isSuccess, hash]);
  const save = useMutation({
    mutationFn: (body: { settings: Record<string, any>; secrets: Record<string, string> }) => api.put<Stored>("/api/settings", body),
    onSuccess: (d) => {
      setTyped({}); setMinutes(null); setKeys({});
      queryClient.setQueryData(["settings"], d);
      for (const k of ["ai-meta", "sources", "nl-eval", "futures"]) void queryClient.invalidateQueries({ queryKey: [k] });
      void askAgainWhoAnswers();
      toast.success("Settings saved");
    },
  });
  if (q.isLoading) return <div className="pg"><p className="find-none" role="status">Reading the settings…</p></div>;
  if (q.error || !q.data) return <Failed what="The settings could not be read." error={q.error} again={() => q.refetch()} />;
  const d = q.data, set = (k: string, v: any) => setTyped((x) => ({ ...x, [k]: v }));
  const engine: string = ["tools", "rules", "claude_code"].includes(draft["ai.engine"]) ? draft["ai.engine"] : "auto";
  const claudeModel: string = typeof draft["claude_code.model"] === "string" ? draft["claude_code.model"] : "opus";
  const shownMinutes = String(draft[MINUTES] ?? 30);
  const changed = Object.fromEntries(Object.entries(typed).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(d.settings[k])));
  const typedKeys = Object.fromEntries(Object.entries(keys).filter(([, v]) => v !== ""));
  const dirty = Object.keys(changed).length > 0 || Object.keys(typedKeys).length > 0 || (minutes !== null && minutes !== shownMinutes);
  open.current = dirty;

  /** What is typed as the time limit: the number, now in the draft; undefined when nothing is typed; null when it is none. */
  const readMinutes = (): number | null | undefined => {
    if (minutes === null) return undefined;
    const v = minutesOf(minutes);
    setMinutes(null);
    set(MINUTES, v ?? d.settings[MINUTES]);
    if (v === null) setMinutesNote(true);
    return v;
  };
  const commit = () => {
    const v = readMinutes();
    if (v === null) return;   // a time limit that is none: this press saves nothing and says so beside the box
    const settings = { ...changed };
    if (v !== undefined) { delete settings[MINUTES]; if (v !== d.settings[MINUTES]) settings[MINUTES] = v; }
    save.mutate({ settings, secrets: typedKeys });
  };
  const keyRow = (name: string) => <KeyRow key={name} name={name} s={d.secrets[name]} value={keys[name] ?? ""} onChange={(v) => setKeys((k) => ({ ...k, [name]: v }))} onRemove={() => save.mutate({ settings: {}, secrets: { [name]: "" } })} />;
  const chosen = engine === "tools" ? "auto" : engine;
  const asStored = (d.settings["ai.engine"] ?? "auto") === engine;

  return (
    <div className="pg set">
      <header className="set-top">
        <h1 className="pg-h">Settings</h1>
        {/* the field being edited keeps the focus on a press of Save, so that the press itself reads what is typed in it */}
        <span>{dirty && !save.isPending && <span className="set-not" role="status" data-testid="settings-unsaved">Not saved yet</span>}
          {dirty && !save.isPending && <button className="lnk quiet" onClick={() => { setTyped({}); setKeys({}); setMinutes(null); setMinutesNote(false); }}>Undo</button>}
          <button className={dirty ? "btn2 main" : "btn2"} disabled={!dirty || save.isPending} onMouseDown={(e) => e.preventDefault()} onClick={commit}>{save.isPending ? "Saving…" : "Save changes"}</button></span>
      </header>
      {save.error && <p className="note warn" role="alert">Nothing was saved. {(save.error as Error).message}</p>}

      <section>
        <h2 id="who">Who answers a typed question</h2>
        <div className="set-ways" role="radiogroup" aria-labelledby="who">
          {WAYS.map(([v, name, what]) => (
            <label key={v} data-on={chosen === v || undefined}>
              <input type="radio" name="who" value={v} checked={chosen === v} onChange={() => set("ai.engine", v)} />
              <span><b>{name}</b>{what}</span>
            </label>
          ))}
        </div>
        {asStored && <p className="note" data-testid="who-now">{who.state === "claude" ? `${who.name} is ready.` : who.state === "blocked" ? `${who.why} ${who.next}` : who.state === "other" ? `Now: ${who.name}.` : who.state === "unknown" ? who.why : "Checking…"}</p>}
        {!asStored && <p className="note warn">Save to use it.</p>}
        <Fold key={`c${hash === "#claude-code"}`} q="Claude Code: model, time limit, program" plain open={hash === "#claude-code"} testid="settings-claude">
          <div className="flds" id="claude-code">
            <FieldBox label="Model" type="choice" value={claudeModel} onChange={(v) => set("claude_code.model", v)} choices={[...CLAUDE_MODELS, ...(CLAUDE_MODELS.some(([m]) => m === claudeModel) ? [] : [[claudeModel, claudeModel] as [string, string]])]} />
            <FieldBox label="Time limit for one answer" type="int" after="minutes" value={minutes ?? shownMinutes} onChange={(v) => { setMinutes(v); setMinutesNote(false); }} onBlur={readMinutes} testid="claude-code-max-minutes"
              note={minutesNote ? <span className="warn" data-testid="max-minutes-note">Whole minutes from 1 to 600 only: the field was put back to {shownMinutes}.</span> : "An answer that takes longer is stopped and says so."} />
            <FieldBox label="Claude Code program" type="text" value={draft["claude_code.path"] ?? ""} onChange={(v) => set("claude_code.path", v)} placeholder="found by itself" testid="claude-code-path" note="Only to use another copy than the one Strata finds." />
          </div>
        </Fold>
        <Fold key={`m${hash === "#models"}`} q="Other AI models: your own key, or a model on this Mac" plain open={hash === "#models"} testid="settings-models"><Models d={d} draft={draft} set={set} engine={engine} keyRow={keyRow} /></Fold>
        <Fold key={`r${hash === "#reader"}`} q="How well Strata’s own reader understands a question" plain open={hash === "#reader"} testid="settings-reader"><Reader /></Fold>
      </section>

      <section>
        <h2>Times and symbol</h2>
        <div className="flds">
          <FieldBox label="A clock time in a question is" type="choice" choices={ZONES} value={draft["ui.timezone_confirmed"] ? (draft["ui.timezone"] || "America/Los_Angeles") : "__ny"}
            onChange={(v) => { if (v === "__ny") set("ui.timezone_confirmed", false); else { set("ui.timezone", v); set("ui.timezone_confirmed", true); } }} note="Every answer shows the New York time as well." />
          <FieldBox label="Symbol when none is named" type="text" value={draft["data.default_symbol"] || ""} onChange={(v) => set("data.default_symbol", v.toUpperCase())} />
        </div>
      </section>

      <section>
        <h2 id="alpaca-head">Market data</h2>
        <p className="set-say">Everything already stored on this Mac works without a key. A key is only needed to download more.</p>
        <Alpaca d={d} keys={keys} keyRow={keyRow} saved={() => setKeys((k) => Object.fromEntries(Object.entries(k).filter(([n]) => !ALPACA_KEYS.includes(n))))} />
        <Fold key={`k${hash === "#data-keys"}`} q="Keys for other providers" plain open={hash === "#data-keys"}>
          <div id="data-keys" className="set-keys">{DATA_KEYS.map(keyRow)}</div>
          <p className="note">Yahoo, Cboe, DoltHub and the open option archive need no key. A provider that costs money is only ever called when you start a download yourself.</p>
        </Fold>
        <Fold q="How keys are kept, and what a model is sent" plain>
          <ul className="set-list">
            <li>Keys are kept in the {d.secret_store?.label || "local credential store"} on this Mac, or read from the environment. They are never written to the database, a log, an export or a question to a model.</li>
            <li>They can be entered here but not read back: this page only gets the last four characters.</li>
            <li>A model is sent your question, the current draft, and the names and date ranges of the stored data. Never prices, trades or account details.</li>
            <li>Nothing that costs money starts by itself. “Test” sends one very small request.</li>
          </ul>
        </Fold>
      </section>

      <section>
        <h2>This copy of Strata</h2>
        <p className="set-say"><Link to="/status" data-testid="settings-status-link">Connections, versions and the data folder</Link></p>
      </section>
    </div>
  );
}
