/* The Status page (route /status, V12.1): two questions at a glance, each a section of its own.
   Connections (#connections): whether Strata's engine is running, its version, since when and who started it (GET
   /api/health, GET /api/desktop); whether Claude Code is installed, signed in and chosen to answer what is typed under
   Ask (GET /api/ask/status), with the same offer that page makes; which market data keys are set and where
   they are kept (GET /api/settings: the label and the place only, never a hint of the key); the last saved Alpaca access
   report (GET /api/data/access/alpaca only reads what was saved: this page starts no check of its own; a report saved as
   blocked before a key was entered is said to be out of date, not repeated as "no key is stored").
   Historical data (#data): the collector (GET /api/collector), the sizes of the stored data (GET /api/data/storage), and
   what happens when Strata is closed, with the choice (the setting app.when_closed, saved at once with PUT /api/settings,
   then GET /api/desktop is read again for the sentences that go with it). The choice is offered only where it applies
   (when_closed.applies; an older server that does not send it offers it only to the Mac application's own engine).
   With #connections or #data in the address the page scrolls to that section once what is above it has arrived. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import { toast } from "sonner";
import { api, queryClient } from "@/lib/api";
import { bytes } from "@/lib/format";
import { useAskStatus, useChooseClaudeCode } from "@/pages/v12/api";
import { when } from "@/pages/v12/format";
import { SignInClaude } from "@/pages/v12/SignIn";
import { Problem } from "@/pages/v12/ui";
import { useWho } from "../who";
import "./status.css";

interface WhenClosed {
  value: "stop" | "keep";
  chosen: boolean;
  /** Whether the choice means anything for this copy (false when no Mac application starts or quits its engine). */
  applies?: boolean;
  options: { value: string; label: string }[];
  collector_enabled: boolean;
  engine: string;
  collecting: string;
  ask: unknown;
}
interface Desktop {
  desktop: boolean;
  platform: string;
  pid: number;
  started: string;
  when_closed: WhenClosed;
  activity: { answers: number; calculations: number; collecting: boolean; busy: boolean; sentence: string };
}

/** The market data keys, in the order Settings shows them. */
const MARKET_KEYS = ["ALPACA_API_KEY", "ALPACA_API_SECRET", "POLYGON_API_KEY", "DATABENTO_API_KEY", "ORATS_API_KEY"];
const ALPACA_KEYS = ["ALPACA_API_KEY", "ALPACA_API_SECRET"];

/** "2.1.339 (Claude Code)" as reported by the program, written "2.1.339". */
const bare = (v: string | null | undefined) => (v || "").replace(/\s*\(claude code\)\s*$/i, "").trim();

/** Where a key is kept, as one sentence: the server names the place ("macOS Keychain", "system keyring", "protected file
    (owner-only)", "the database of an older version", "environment variable"), some with an article of their own and one
    that is not a place a key is kept in. */
function keyPlace(source: string | null | undefined): string {
  const s = (source || "").trim();
  if (!s) return "kept in the credential store.";
  if (/^environment variable$/i.test(s)) return "set by an environment variable.";
  if (/^protected file/i.test(s)) return `kept in a ${s}.`;
  if (/^(the|a|an) /i.test(s)) return `kept in ${s}.`;
  return `kept in the ${s}.`;
}

const CYCLE_ENDED: Record<string, string> = { done: "finished", error: "ended with an error", cancelled: "was cancelled", running: "is still running", partial: "finished in part" };

/** One topic of a part: its name on the left, what there is to say on the right. */
function Topic({ title, testid, children }: { title: string; testid: string; children: ReactNode }) {
  return <div className="st-row" data-testid={testid}><h3>{title}</h3><div>{children}</div></div>;
}
const Line = ({ children, testid }: { children: ReactNode; testid?: string }) => <p data-testid={testid}>{children}</p>;
const Quiet = ({ children }: { children: ReactNode }) => <p className="note">{children}</p>;

function Engine({ health, desktop }: { health: ReturnType<typeof useHealth>; desktop: ReturnType<typeof useDesktop> }) {
  const h = health.data;
  const byApp = desktop.data?.desktop ?? h?.desktop;
  // a server in a container or on Linux (when_closed.applies false): no Mac application or terminal is spoken of there
  const server = desktop.data?.when_closed?.applies === false;
  return (
    <Topic title="Strata's engine" testid="status-engine">
      {health.isError && <Problem error={health.error} />}
      {health.isLoading && <Quiet>Asking the engine…</Quiet>}
      {h && (
        <>
          <Line>Running: version <span className="tab">{h.engine_version}</span>{h.started ? <>, since {when(h.started)}</> : null}.</Line>
          <Quiet>{server ? "It runs as a server (strata serve)." : byApp ? "The Mac application started it." : "It was started from a terminal (strata serve), not by the Mac application."}</Quiet>
        </>
      )}
    </Topic>
  );
}

/** Who answers a typed question, in the words Settings uses. */
function WhoAnswers() {
  const { who } = useWho();
  return (
    <Topic title="Typed questions" testid="status-who">
      {who.state === "checking" ? <Quiet>Asking who answers…</Quiet>
        : who.state === "blocked" ? <Problem what={who.next || undefined}>{who.why}</Problem>
        : who.state === "unknown" ? <Problem>{who.why}</Problem>
        : who.state === "claude" ? <Line>{who.name} answers them.</Line>
        : <><Line>{who.name} answers them{who.kind === "built_in" ? ", on this Mac and without any AI" : who.kind === "local" ? ", a model running on this Mac" : ""}.</Line>
            {who.kind === "built_in" && <Quiet>It knows the ready questions, also with other numbers in them, and says so when it cannot read one.</Quiet>}</>}
      <Quiet>Another way to answer can be chosen under <Link to="/settings">Settings</Link>.</Quiet>
    </Topic>
  );
}

function ClaudeCode({ offline }: { offline: boolean }) {
  const status = useAskStatus();
  const choose = useChooseClaudeCode();
  const st = status.data;
  const cc = st?.claude_code;
  const resting = offline && !!cc?.found && !cc.ready && !st?.chosen;      // nothing is wrong with it: it is neither chosen nor started
  return (
    <Topic title="Claude Code" testid="status-claude-code">
      {status.isLoading && <Quiet>Looking for Claude Code on this computer…</Quiet>}
      {status.isError && <Problem error={status.error} what="Strata could not tell whether Claude Code is installed." />}
      {st && cc && (
        <>
          {cc.found
            ? <Line>Installed{bare(cc.version) ? <>: version <span className="tab">{bare(cc.version)}</span></> : null}.{cc.ready && cc.signed_in === true ? " Signed in." : ""}</Line>
            : <Problem what={cc.what_to_do || undefined}>{cc.problem || "Strata could not find the Claude Code program on this computer."}</Problem>}
          {resting && <Quiet>Strata was started in offline mode, so it does not start Claude Code, not even to ask its version.</Quiet>}
          {!resting && cc.found && cc.problem && <Problem what={cc.what_to_do || undefined}>{cc.problem}</Problem>}
          {cc.found && !cc.problem && cc.what_to_do && <Quiet>{cc.what_to_do}</Quiet>}
          {cc.found && cc.signed_in === false && <SignInClaude status={st} always />}
          {st.chosen ? (
            <Quiet>It is chosen to answer what you type under Ask.</Quiet>
          ) : (
            <p className="note" data-testid="claude-code-offer">
              It is not chosen to answer what you type under Ask.{" "}
              {cc.found && !resting && (
                <>
                  Answers from it use your own login and count toward your Claude plan.{" "}
                  <button className="lnk" onClick={() => choose.mutate(undefined, { onError: (e: any) => toast.error(e?.message ?? String(e)) })} disabled={choose.isPending} data-testid="choose-claude-code">
                    {choose.isPending ? "Choosing…" : "Answer with Claude Code"}
                  </button>
                </>
              )}
            </p>
          )}
        </>
      )}
    </Topic>
  );
}

function Keys({ settings }: { settings: ReturnType<typeof useSettings> }) {
  const secrets: Record<string, { label: string; set: boolean; source: string | null }> = settings.data?.secrets ?? {};
  const set = MARKET_KEYS.filter((k) => secrets[k]?.set);
  const alpaca = ALPACA_KEYS.some((k) => secrets[k]?.set);
  return (
    <Topic title="Market data keys" testid="status-keys">
      {settings.isError && <Problem error={settings.error} />}
      {settings.isLoading && <Quiet>Reading the settings…</Quiet>}
      {settings.data && (
        <>
          {set.length > 0 && (
            <ul>
              {set.map((k) => <li key={k} data-testid={`key-${k}`}>{secrets[k].label}: {keyPlace(secrets[k].source)}</li>)}
            </ul>
          )}
          {!alpaca && <Line testid="no-alpaca-key">No Alpaca key is set, so the minute bars and option trades Alpaca provides cannot be fetched.</Line>}
          {set.length === 0 && <Quiet>No other market data key is set either.</Quiet>}
          <Quiet><Link to="/settings#data-keys" data-testid="status-settings-link">Keys are entered in Settings</Link></Quiet>
        </>
      )}
    </Topic>
  );
}

function Access({ q }: { q: ReturnType<typeof useAccess> }) {
  const r = q.data;
  // a report saved as blocked while no key was stored no longer describes this installation once a key is (the server says
  // so with stale and key_stored): repeating "no key is stored" would contradict the keys listed just above
  const outdated = !!r && !r.verified && r.status === "blocked" && (r.stale || r.key_stored);
  const state = !r ? "" : r.verified ? "verified from this computer" : r.status === "blocked" ? "blocked: no key is stored" : r.status === "not_run" ? "a key is stored; the access check has not been run yet" : String(r.status || "").replace(/_/g, " ");
  return (
    <Topic title="Alpaca data access" testid="status-access">
      {q.isError && <Problem error={q.error} />}
      {r && outdated && (
        <Line testid="access-outdated">
          Last saved report: made before the Alpaca key was entered{r.run_at ? <>, checked {when(r.run_at)}</> : null}, so it says blocked. Run the check again to see what this key can reach.
        </Line>
      )}
      {r && !outdated && <Line>Last saved report: {state}{r.run_at ? <>, checked {when(r.run_at)}</> : null}.</Line>}
      <Quiet><Link to="/data?tab=alpaca" data-testid="check-data-access">Check data access</Link></Quiet>
    </Topic>
  );
}

function Collector({ q }: { q: ReturnType<typeof useCollector> }) {
  const d = q.data;
  const cfg = d?.config;
  const last = d?.last;
  return (
    <Topic title="The collector" testid="status-collector">
      {q.isError && <Problem error={q.error} />}
      {q.isLoading && <Quiet>Reading the collector…</Quiet>}
      {d && cfg && (
        <>
          <Line>
            The collector is {cfg.enabled ? "on" : "off"}{(cfg.symbols || []).length ? <>, for {cfg.symbols.join(", ")}</> : null}.
            {d.running ? " A cycle is running now." : ""}
          </Line>
          <Quiet>
            {last ? <>Last cycle: {when(last.started_at)}, {CYCLE_ENDED[last.status] ?? last.status}.</> : "No cycle has run yet."}{" "}
            {d.next_due ? <>Next cycle due {when(d.next_due)}.</> : cfg.enabled ? "No cycle is due." : "It collects only when started under Data."}
          </Quiet>
          <Quiet><Link to="/data?tab=collector" data-testid="status-collector-link">Open the collector</Link></Quiet>
        </>
      )}
    </Topic>
  );
}

function Storage({ q }: { q: ReturnType<typeof useStorage> }) {
  const d = q.data;
  const parts: Record<string, number> = d?.market ?? {};
  const market = Object.values(parts).reduce((a, b) => a + (b || 0), 0);
  const named = Object.entries(parts).filter(([, v]) => v > 0);
  return (
    <Topic title="Stored data" testid="status-storage">
      {q.isError && <Problem error={q.error} />}
      {q.isLoading && <Quiet>Measuring the stored data…</Quiet>}
      {d && (
        <>
          <Line testid="status-storage-line">
            Market data: {bytes(market)}{named.length ? <> ({named.map(([k, v]) => `${k} ${bytes(v)}`).join(", ")})</> : null}. Saved results: {bytes(d.results)}. Download cache: {bytes(d.cache)}.
          </Line>
          <Quiet><Link to="/data?tab=coverage" data-testid="status-coverage-link">What the stored data covers</Link></Quiet>
        </>
      )}
    </Topic>
  );
}

function WhenClosedChoice({ q }: { q: ReturnType<typeof useDesktop> }) {
  // the option just picked is shown at once (a radio button the page does not mark in the same moment springs back);
  // it gives way to what the server says as soon as that is read again
  const [mine, setMine] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (value: string) => api.put<any>("/api/settings", { settings: { "app.when_closed": value } }),
    onSuccess: (d) => {
      if (d && typeof d === "object" && "settings" in d) queryClient.setQueryData(["settings"], d);
      queryClient.invalidateQueries({ queryKey: ["desktop"] });
      toast.success("Saved");
    },
    onError: (e: any) => { setMine(null); toast.error(e?.message ?? String(e)); },
  });
  const wc = q.data?.when_closed;
  useEffect(() => { setMine(null); }, [wc?.value, wc?.chosen]);
  const picked = mine ?? (wc?.chosen ? wc.value : null);
  const pick = (value: string) => { setMine(value); save.mutate(value); };
  // the choice is about an engine the Mac application starts and quits; where none does (a container, a Linux host) only the
  // sentences are shown. A server that does not say yet is taken at its word about who started it.
  const applies = wc ? (typeof wc.applies === "boolean" ? wc.applies : q.data?.desktop !== false) : false;
  return (
    <Topic title="When Strata is closed" testid="when-closed">
      {q.isError && <Problem error={q.error} />}
      {q.isLoading && <Quiet>Reading what closing Strata does…</Quiet>}
      {wc && (
        <>
          <Line testid="when-closed-collecting">{wc.collecting}</Line>
          <Line testid="when-closed-engine">{wc.engine}</Line>
          {applies && !wc.chosen && <Quiet>Nothing has been chosen yet, so the engine stops with the application.</Quiet>}
          {applies && <fieldset data-testid="when-closed-choice" disabled={save.isPending}>
            <legend className="sr-only">What happens when Strata is closed</legend>
            {wc.options.map((o) => (
              <label key={o.value}>
                <input type="radio" name="when-closed" value={o.value} checked={picked === o.value} onChange={() => pick(o.value)} data-testid={`when-closed-${o.value}`} />
                {o.label}
              </label>
            ))}
          </fieldset>}
        </>
      )}
    </Topic>
  );
}

const useHealth = () => useQuery({ queryKey: ["health"], queryFn: () => api.get<any>("/api/health"), retry: false });
const useDesktop = () => useQuery({ queryKey: ["desktop"], queryFn: () => api.get<Desktop>("/api/desktop"), retry: false });
const useSettings = () => useQuery({ queryKey: ["settings"], queryFn: () => api.get<any>("/api/settings") });
const useCollector = () => useQuery({ queryKey: ["collector"], queryFn: () => api.get<any>("/api/collector"), refetchInterval: (s) => (s.state.data?.running ? 2500 : 30_000) });
const useAccess = () => useQuery({ queryKey: ["alpaca-access"], queryFn: () => api.get<any>("/api/data/access/alpaca"), staleTime: 30_000 });
const useStorage = () => useQuery({ queryKey: ["storage"], queryFn: () => api.get<any>("/api/data/storage") });

export default function Status() {
  const loc = useLocation();
  const health = useHealth();
  const desktop = useDesktop();
  const settings = useSettings();
  const collector = useCollector();
  const storage = useStorage();
  const ask = useAskStatus();
  const access = useAccess();

  // scroll to the section named in the address once its content, and everything above it, is there (once per visit): the
  // Alpaca access line too, or its sentence would be added above the section after the scroll and push it down
  const top = !health.isLoading && !desktop.isLoading && !settings.isLoading && !ask.isLoading && !access.isLoading;
  const below = top && !collector.isLoading && !storage.isLoading;
  const scrolled = useRef<string | null>(null);
  useEffect(() => {
    const id = loc.hash.slice(1);
    if (id !== "connections" && id !== "data") return;
    if (!(id === "connections" ? top : below) || scrolled.current === loc.key) return;
    scrolled.current = loc.key;
    document.getElementById(id)?.scrollIntoView({ block: "start" });
  }, [loc.key, loc.hash, top, below]);

  return (
    <div className="pg st" data-testid="status">
      <h1 className="pg-h">Status</h1>
      <p className="pg-sub">What Strata is connected to, and what happens to the collection of historical data.</p>
      <section id="connections" data-testid="status-connections">
        <h2>Connections</h2>
        <Engine health={health} desktop={desktop} />
        <WhoAnswers />
        <ClaudeCode offline={health.data?.offline === true} />
        <Keys settings={settings} />
        <Access q={access} />
      </section>
      <section id="data" data-testid="status-data">
        <h2>Historical data</h2>
        <Collector q={collector} />
        <Storage q={storage} />
        <WhenClosedChoice q={desktop} />
      </section>
    </div>
  );
}
