import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import {
  Activity, BarChart3, Bell, Blocks, BookOpenText, BrainCircuit, Briefcase, ChartCandlestick, Code2, Compass, Database, FlaskConical, FolderOpen, Grid3x3, Library, Microscope, PlayCircle, Scale, Settings as SettingsIcon, ShieldCheck, Sigma, Snowflake,
  Sparkles, Waves,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Kbd, Popover, PopoverContent, PopoverTrigger, Tip } from "@/components/ui";
import { StatusDot } from "@/components/common";
import { api, queryClient } from "@/lib/api";
import { ago, cn } from "@/lib/format";
import { trapTab } from "@/lib/focus";
import { runPage } from "@/pages/results/runPage";
import { useUi } from "@/lib/store";

/* The application is organised around three things people come to do. Everything else supports them.
     Explore   ask market questions, investigate hypotheses, browse patterns
     Build     turn an idea into a strategy: in words, with the visual builder, or in the IDE
     Validate  backtest, challenge, compare, and follow a frozen configuration forward
   `adv` items are tools for people who want them; simple mode keeps them out of the way (one engine either way). */
type Item = { to: string; label: string; icon: any; key: string; match?: string[]; adv?: boolean; desc?: string };
/* V13: the three research pages a beginner is pointed to from the first page. They have the quiet chrome; in it they are
   the first lines of the Tools menu (with what each one does), in the tool rail the first group, and in the palette. */
export const RESEARCH: Item[] = [
  { to: "/discover", label: "What the lab tried", icon: Compass, key: "v", desc: "Every idea the research lab tested, and what came of it" },
  { to: "/futures", label: "Futures", icon: ChartCandlestick, key: "u", desc: "Test a futures strategy on the stored futures sessions" },
  { to: "/account", label: "Account rules", icon: ShieldCheck, key: "c", desc: "Would a strategy's trades have survived an account's rules?" },
];
export const GROUPS: { id: string; label: string; hint: string; tone: string; items: Item[] }[] = [
  { id: "research", label: "Research", hint: "The research lab, futures, account rules", tone: "var(--color-accent)", items: RESEARCH },
  { id: "explore", label: "Explore", hint: "Ask questions, investigate, discover", tone: "var(--color-accent)", items: [
    { to: "/", label: "Ask", icon: Sparkles, key: "a", match: ["/ask"] },
    { to: "/lab", label: "Research workspace", icon: FlaskConical, key: "y", adv: true },
    { to: "/patterns", label: "Patterns", icon: Waves, key: "w" },
    { to: "/findings", label: "Knowledge base", icon: Library, key: "k" },
    { to: "/encyclopedia", label: "Market behaviour", icon: BookOpenText, key: "e", adv: true },
    { to: "/sensitivity", label: "Sensitivity", icon: Grid3x3, key: "n", adv: true },
    { to: "/ml", label: "ML research", icon: BrainCircuit, key: "j", adv: true },
  ] },
  { id: "build", label: "Build", hint: "Describe, assemble or code a strategy", tone: "var(--color-info)", items: [
    { to: "/ide", label: "Strategy IDE", icon: Code2, key: "i" },
    { to: "/builder", label: "Visual builder", icon: Blocks, key: "b", match: ["/strategies"] },
    { to: "/explore", label: "Data explorer", icon: Microscope, key: "m", adv: true },
  ] },
  { id: "validate", label: "Validate", hint: "Backtest, challenge, follow forward", tone: "var(--color-up)", items: [
    { to: "/results", label: "Backtests", icon: BarChart3, key: "r" },
    { to: "/forward", label: "Forward validation", icon: Snowflake, key: "f" },
    { to: "/registry", label: "Experiment registry", icon: Scale, key: "x" },
    { to: "/optimize", label: "Optimization", icon: Sigma, key: "o", adv: true },
    { to: "/replay", label: "Trade replay", icon: PlayCircle, key: "t", adv: true },
    { to: "/portfolio", label: "Portfolio", icon: Briefcase, key: "p", adv: true },
  ] },
  { id: "support", label: "", hint: "", tone: "var(--color-muted)", items: [
    { to: "/data", label: "Data", icon: Database, key: "d" },
    { to: "/settings", label: "Settings", icon: SettingsIcon, key: "s" },
  ] },
];
/* V13 (users r2 B4): the Library is in the top bar, so it is not in the Tools menu; it is in the palette and "g l" opens it
   (before, "lib" in ⌘K found nothing to open and "g l" opened the hidden ML research page). */
const LIBRARY: Item = { to: "/library", label: "Library", icon: FolderOpen, key: "l", desc: "Saved research: every study, backtest and comparison" };
const NAV: Item[] = [LIBRARY, ...GROUPS.flatMap((g) => g.items)];

function Notifications() {
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api.get<{ notifications: any[]; unread: number }>("/api/notifications?limit=30"), refetchInterval: 30_000 });
  const n = q.data?.unread || 0;
  const read = async () => { if (n) { await api.post("/api/notifications/read", {}); queryClient.invalidateQueries({ queryKey: ["notifications"] }); } };
  return (
    <Popover onOpenChange={(o) => { if (!o) read(); }}>
      <PopoverTrigger asChild>
        <button className="relative flex items-center gap-1 hover:text-fg" aria-label={`Notes from data collection and forward checks${n ? `: ${n} unread` : ""}`}
          title={`Notes from data collection and forward checks: ${n ? `${n} not read yet` : "nothing unread"}. Changes of the engine are shown on each result, not here.`} data-testid="notifications">
          <Bell className={cn("size-3", n > 0 && "text-accent")} />{n > 0 && <span className="num text-accent">{n}</span>}
        </button>
      </PopoverTrigger>
      <PopoverContent side="bottom" align="end" className="w-[380px] !p-0">
        <div className="border-b border-line px-3 py-2 text-xs font-medium">What happened while you were away
          <div className="mt-0.5 text-2xs font-normal text-muted" data-testid="notifications-what">Data collection cycles, sessions that could not be recovered and forward checks. A result made with an earlier engine says so on its own card and page.</div>
        </div>
        <div className="max-h-[340px] overflow-auto">
          {(q.data?.notifications || []).length === 0 && <div className="px-3 py-5 text-xs text-muted">Nothing yet. Collection cycles and forward evaluations leave a note here. Strata sends nothing to any outside service.</div>}
          {(q.data?.notifications || []).map((x) => (
            <a key={x.id} href={x.link || "#"} className={cn("block border-b border-line/60 px-3 py-2 text-xs hover:bg-bg-2", !x.read && "bg-accent/[0.04]")}>
              <div className="flex items-center gap-2"><span className={cn("size-1.5 rounded-full", x.level === "error" ? "bg-down" : x.level === "warn" ? "bg-warn" : "bg-up")} /><span className="font-medium text-fg">{x.title}</span><span className="ml-auto shrink-0 text-faint">{ago(x.created_at)}</span></div>
              {x.body && <div className="mt-0.5 pl-3.5 text-muted">{x.body}</div>}
            </a>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}

/** "m:ss" (or "h:mm:ss") from a number of seconds: the time a job has been going, counted on this page's clock. */
export function elapsedWords(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${r}` : `${m}:${r}`;
}

/** What the top bar says for a few seconds after a job is cancelled from the running-job row. */
export function cancelledWords(name: string, status?: string, progress?: number): string {
  const how = status === "queued" ? "before it started" : typeof progress === "number" && progress > 0 ? `at ${Math.round(progress * 100)}% done` : "";
  return `Cancelled: ${name}${how ? `, ${how}` : ""}.`;
}

/** V13 (users r2 C2): the running-job row of the top bar. Twelve backtests took three minutes with nothing on screen saying
    that anything was running, and nothing could stop them. It shows how many jobs the server is running or has queued, how long
    the oldest has been going (from the server's start time of each run), and opens a list where each can be cancelled through
    POST /api/jobs/{id}/cancel (the server's own cancel: a queued job is dropped, a running one is asked to stop and then ended). */
function Jobs({ active, recent, onCancelled }: { active: any[]; recent: any[]; onCancelled?: (words: string) => void }) {
  const [now, setNow] = useState(() => Date.now());
  const [asked, setAsked] = useState<Record<string, "asking" | "refused">>({});
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  const byId = useMemo(() => new Map(recent.map((r) => [r.id, r])), [recent]);
  const rows = active.map((j) => {
    const r = byId.get(j.id) || {};
    const since = Date.parse(r.started_at || r.created_at || "");
    return { ...j, name: r.name || j.kind, since: Number.isFinite(since) ? since : null };
  });
  const starts = rows.map((r) => r.since).filter((x): x is number => x != null);
  const oldest = starts.length ? Math.min(...starts) : null;
  const cancel = async (id: string) => {
    setAsked((a) => ({ ...a, [id]: "asking" }));
    const row = rows.find((x) => x.id === id);
    try {
      const r = await api.post<{ ok: boolean }>(`/api/jobs/${encodeURIComponent(id)}/cancel`, {});
      if (!r?.ok) setAsked((a) => ({ ...a, [id]: "refused" }));
      // V13 final walk D6: the row used to vanish without a word; the top bar now says what was cancelled and how far it had got
      // (the last progress the server reported to this list)
      else onCancelled?.(cancelledWords(row?.name || "the job", row?.status, row?.progress));
    } catch {
      setAsked((a) => ({ ...a, [id]: "refused" }));
    }
    queryClient.invalidateQueries({ queryKey: ["jobs"] });
  };
  const n = rows.length;
  return (
    <Popover>
      <PopoverTrigger asChild>
        <button className="tiny mute flex items-center gap-1.5 hover:text-fg" data-testid="jobs-row" aria-label={`${n} job${n > 1 ? "s" : ""} running or waiting. Show them, to cancel one`}>
          <Activity className="size-3" style={{ color: "var(--amber)" }} />
          <span>working on {n} job{n > 1 ? "s" : ""}</span>
          {oldest != null && <span className="num" data-testid="jobs-elapsed">{elapsedWords((now - oldest) / 1000)}</span>}
          <span className="underline decoration-dotted underline-offset-2">Cancel…</span>
        </button>
      </PopoverTrigger>
      <PopoverContent side="bottom" align="end" className="w-[400px] max-w-[calc(100vw-24px)] !p-0" data-testid="jobs-list">
        <div className="border-b border-line px-3 py-2 text-xs font-medium">Running or waiting on this computer</div>
        <div className="max-h-[320px] overflow-auto">
          {rows.map((j) => (
            <div key={j.id} className="flex items-center gap-2 border-b border-line/60 px-3 py-2 text-xs" data-testid="job">
              <div className="min-w-0 flex-1">
                <div className="truncate text-fg" title={j.name}>{j.name}</div>
                <div className="text-muted">
                  {j.status === "queued" ? "waiting to start" : `running${typeof j.progress === "number" && j.progress > 0 ? `, ${Math.round(j.progress * 100)}% done` : ""}`}
                  {j.since != null && <> · {elapsedWords((now - j.since) / 1000)}</>}
                  {j.message && j.message !== "queued" && j.message !== j.status && <> · {j.message}</>}
                </div>
                {asked[j.id] === "refused" && <div className="text-warn">The server did not cancel it: it may have just finished.</div>}
              </div>
              <button className="shrink-0 rounded-sm border border-line-2 px-2 py-0.5 text-fg-2 hover:text-fg disabled:opacity-50" disabled={asked[j.id] === "asking"}
                onClick={() => cancel(j.id)} data-testid="job-cancel">{asked[j.id] === "asking" ? "Cancelling…" : "Cancel"}</button>
            </div>
          ))}
        </div>
        <div className="px-3 py-2 text-2xs text-muted">The server records a cancelled job as cancelled.</div>
      </PopoverContent>
    </Popover>
  );
}

export function Shell() {
  const nav = useNavigate();
  const loc = useLocation();
  const { navCollapsed, mode, set } = useUi();
  const [palette, setPalette] = useState(false);
  const [tools, setTools] = useState(false);
  // what had the focus when the palette opened: it gets it back when the palette closes (users r2 B4: Escape dropped it)
  const opener = useRef<HTMLElement | null>(null);
  const openPalette = (on: boolean | ((p: boolean) => boolean)) => setPalette((p) => {
    const next = typeof on === "function" ? on(p) : on;
    if (next && !p) opener.current = document.activeElement as HTMLElement | null;
    return next;
  });
  const closePalette = (navigated: boolean) => {
    setPalette(false);
    const back = opener.current;
    opener.current = null;
    // after a jump to another page the page heading takes the focus (below); otherwise the opener gets it back
    if (!navigated && back && back.isConnected) setTimeout(() => back.focus?.(), 0);
  };
  const cov = useQuery({ queryKey: ["coverage"], queryFn: () => api.get<any[]>("/api/data/coverage"), staleTime: 60_000 });
  const real = (cov.data || []).filter((r) => !r.synthetic);
  const jobs = useQuery({ queryKey: ["jobs"], queryFn: () => api.get<{ active: any[]; recent: any[] }>("/api/jobs"), refetchInterval: 3000 });
  // while another copy of Strata holds the data directory this one is on standby: ask often, and load everything once it is over
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.get<any>("/api/health"), refetchInterval: (q) => (q.state.data?.standby ? 3000 : 15000), retry: false });
  const standby = health.data?.standby || null;
  const wasStandby = useRef(false);
  useEffect(() => {
    if (standby) wasStandby.current = true;
    else if (wasStandby.current) {
      wasStandby.current = false;
      queryClient.invalidateQueries();
    }
  }, [standby]);
  const advanced = mode === "advanced";
  const isOn = (n: Item) => (n.to === "/" ? loc.pathname === "/" : loc.pathname.startsWith(n.to)) || (n.match || []).some((m) => loc.pathname.startsWith(m));

  useEffect(() => {
    let g = false;
    let timer: any;
    const h = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement)?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        openPalette((p) => !p);
        return;
      }
      if ((e.metaKey || e.ctrlKey) && e.key === "\\") {
        e.preventDefault();
        set({ navCollapsed: !useUi.getState().navCollapsed });
        return;
      }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "g") {
        g = true;
        clearTimeout(timer);
        timer = setTimeout(() => (g = false), 900);
        return;
      }
      if (g) {
        const n = NAV.find((x) => x.key === e.key);
        if (n) {
          nav(n.to);
          g = false;
        }
      }
      if (e.key === "?") openPalette(true);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [nav, set]);

  // V13 (users r2 B4): after a move to another page the focus goes to its heading, so a keyboard or screen-reader user starts
  // there and not on the top bar. Only when nothing on the new page took the focus itself (a question box that focuses on
  // open keeps it), and only once the heading is drawn (a page that loads its data draws it a moment later).
  const firstPath = useRef(loc.pathname);
  useEffect(() => {
    setTools(false);
    if (loc.pathname === firstPath.current) return;
    firstPath.current = "";
    let tries = 0;
    let timer: any;
    const look = () => {
      const scroll = document.getElementById("main");
      const at = document.activeElement as HTMLElement | null;
      const free = !at || at === document.body || !!at.closest("[data-testid=frame]") || !document.contains(at);
      if (!scroll || !free) return;
      const h = scroll.querySelector<HTMLElement>("h1") || scroll.querySelector<HTMLElement>("h2");
      if (h) {
        if (!h.hasAttribute("tabindex")) h.setAttribute("tabindex", "-1");
        h.focus({ preventScroll: true });
      } else if (++tries < 30) timer = setTimeout(look, 100);
      else scroll.focus({ preventScroll: true });
    };
    timer = setTimeout(look, 30);
    return () => clearTimeout(timer);
  }, [loc.pathname]);

  const active = jobs.data?.active || [];
  const [cancelledNote, setCancelledNote] = useState("");
  const cancelledTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const showCancelled = (words: string) => {
    setCancelledNote(words);
    if (cancelledTimer.current) clearTimeout(cancelledTimer.current);
    cancelledTimer.current = setTimeout(() => setCancelledNote(""), 6000);
  };
  useEffect(() => () => { if (cancelledTimer.current) clearTimeout(cancelledTimer.current); }, []);
  if (standby) return <Standby s={standby} />;
  // V13 (users r1 #342, #343, #345, #348): ONE frame on every page, the top bar. Before, the research pages had a top bar and
  // the older tools a sidebar and a status bar, so the way around changed from page to page. Futures, Account rules and what the
  // lab tried are one click away everywhere; every other tool is in the Tools menu (and ⌘K). The research pages keep their
  // own scrolling area and look; the older tools are drawn as before inside a plain area (their styles are not the research pages').
  const quiet = loc.pathname === "/" || ["/ask", "/library", "/r/", "/c/", "/i/", "/compare", "/discover", "/futures", "/account"].some((p) => loc.pathname.startsWith(p));
  const onTool = !quiet && NAV.some((n) => n.to !== "/" && isOn(n) && !RESEARCH.includes(n) && n.to !== "/data" && n.to !== "/settings");
  const top = ({ isActive }: { isActive: boolean }) => ({ textDecoration: "none", color: isActive ? "var(--paper)" : undefined });
  const setMode = (m: "simple" | "advanced") => { set({ mode: m }); api.put("/api/settings", { settings: { "ui.mode": m } }).catch(() => {}); };
  return (
    <div className="flex h-full flex-col">
      {/* the first Tab stop: past the top bar to the page (users r2 B4) */}
      <a href="#main" className="skip-link" data-testid="skip-link" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>Skip to the page</a>
      {/* wraps onto a second line when the window is narrow or zoomed (users r2 B4: at 200% zoom it was cut to "S" and "Setti") */}
      <header className="v8 flex shrink-0 flex-wrap items-center gap-x-6 gap-y-1 border-b px-5 py-2 md:px-8" style={{ borderColor: "var(--rule)", minHeight: 48 }} data-testid="frame">
        <NavLink to="/" className="flex items-center gap-2.5" style={{ textDecoration: "none" }} data-testid="wordmark">
          <svg viewBox="0 0 32 32" className="size-[15px] shrink-0"><path d="M4 24h24M4 16h16M4 8h8" stroke="#e8a33d" strokeWidth="3.5" /></svg>
          <span className="text-[13px] font-semibold tracking-[0.14em]" style={{ color: "var(--paper)" }}>STRATA</span>
        </NavLink>
        <nav className="flex min-w-0 flex-wrap items-center gap-x-5 gap-y-1 text-[13.5px]" aria-label="Main">
          <NavLink to="/" end className="link" style={({ isActive }) => top({ isActive: isActive || loc.pathname.startsWith("/c/") || loc.pathname.startsWith("/ask") })}>Ask</NavLink>
          <NavLink to="/library" className="link" style={({ isActive }) => top({ isActive: isActive || ["/r/", "/i/", "/compare"].some((p) => loc.pathname.startsWith(p)) })} data-testid="nav-library">Library</NavLink>
          {RESEARCH.map((n) => (
            <NavLink key={n.to} to={n.to} className="link whitespace-nowrap" style={top} title={n.desc} data-testid={`nav-${n.to.slice(1)}`}>
              {n.to === "/discover" ? "Discover" : n.label}
            </NavLink>
          ))}
          <Popover open={tools} onOpenChange={setTools}>
            <PopoverTrigger asChild>
              <button className="link text-[13.5px]" style={{ textDecoration: "none", color: onTool ? "var(--paper)" : undefined }} aria-current={onTool ? "page" : undefined} data-testid="all-tools">Tools</button>
            </PopoverTrigger>
            {/* a page that puts the focus in its own box when it re-renders (the lab's question box on /lab) closed this menu
                under the pointer: focus moved by the page is not a reason to close it. A click outside, Escape or a choice is. */}
            {/* never taller than the room below the top bar: it scrolls inside itself (in advanced mode, or in a small or zoomed
                window, its last lines and the Simple/Advanced switch were below the window's edge, out of reach) */}
            <PopoverContent align="start" className="max-h-[var(--radix-popover-content-available-height)] w-[520px] max-w-[calc(100vw-24px)] overflow-auto !p-4"
              collisionPadding={8} onFocusOutside={(e) => e.preventDefault()}
              // V13 final walk D4: the menu opened with the focus on "Simple", whose tooltip then took the first Escape. The focus
              // goes to the first item instead, so one Escape closes the menu (and Radix gives the focus back to Tools).
              onOpenAutoFocus={(e) => {
                const first = (e.currentTarget as HTMLElement | null)?.querySelector<HTMLElement>("[data-testid=tools-research] a");
                if (first) { e.preventDefault(); first.focus(); }
              }}>
              <nav aria-label="Research" className="mb-3 border-b border-line pb-3" data-testid="tools-research">
                {RESEARCH.map((n) => (
                  <NavLink key={n.to} to={n.to} className="flex items-start gap-2.5 rounded-sm px-1 py-1.5 text-fg-2 hover:bg-bg-2 hover:text-fg" data-testid={`tools-${n.to.slice(1)}`}>
                    <n.icon className="mt-0.5 size-3.5 shrink-0" />
                    <span><span className="block text-[13px] text-fg">{n.label}</span><span className="block text-2xs text-muted">{n.desc}</span></span>
                  </NavLink>
                ))}
              </nav>
              <div className="grid grid-cols-3 gap-4 text-xs">
                {GROUPS.filter((g) => g.id !== "research").map((g) => (
                  <div key={g.id} data-testid={`nav-${g.id}`}>
                    <div className="label mb-1.5">{g.label || "Other"}</div>
                    {/* simple mode keeps the advanced tools out of this menu (they stay in ⌘K); the page open now is always listed */}
                    {g.items.filter((n) => advanced || !n.adv || isOn(n)).map((n) => (
                      <NavLink key={n.to} to={n.to} end={n.to === "/"} className={cn("flex h-6 items-center gap-2 text-fg-2 hover:text-fg", isOn(n) && "text-fg")}>
                        <n.icon className="size-3.5" />{n.label}<span className="ml-auto font-mono text-[9.5px] text-faint">g{n.key}</span>
                      </NavLink>
                    ))}
                  </div>
                ))}
              </div>
              <div className="mt-3 flex items-center gap-3 border-t border-line pt-2 text-2xs text-muted">
                <span className="flex-1">Not sure which one? Type the question into Ask instead: it picks the tool. <Kbd>⌘K</Kbd> searches everything.</span>
                <Tip content="Simple shows the main path through each workflow. Advanced adds the specialist tools. The calculations are identical in both.">
                  <div className="flex rounded-sm border border-line-2 bg-bg-2 p-0.5 text-2xs" role="group" aria-label="Interface detail" data-testid="mode-toggle">
                    {(["simple", "advanced"] as const).map((m) => (
                      <button key={m} onClick={() => setMode(m)} className={cn("h-5 rounded-[2px] px-2 capitalize transition-colors", mode === m ? "bg-bg-4 text-fg" : "text-muted hover:text-fg")} aria-pressed={mode === m}>{m}</button>
                    ))}
                  </div>
                </Tip>
              </div>
            </PopoverContent>
          </Popover>
          <NavLink to="/data" className="link hidden sm:inline" style={top}>Data</NavLink>
          <NavLink to="/settings" className="link hidden sm:inline" style={top}>Settings</NavLink>
        </nav>
        <span className="flex-1" />
        {active.length > 0 && <Jobs active={active} recent={jobs.data?.recent || []} onCancelled={showCancelled} />}
        <span className="tiny mute max-w-[320px] truncate" role="status" aria-live="polite" data-testid="jobs-cancelled" title={cancelledNote || undefined}>{cancelledNote}</span>
        {cov.isSuccess && !real.length && <NavLink to="/data" className="tiny hidden items-center gap-1 md:flex" style={{ color: "var(--amber)" }}><Database className="size-3" /> no market data stored</NavLink>}
        {health.isError && <span className="tiny flex items-center gap-1" style={{ color: "var(--down)" }} data-testid="api-offline">engine not reachable</span>}
        <span className="tiny mute flex items-center gap-4">
          <Notifications />
          <button onClick={() => openPalette(true)} className="hidden items-center gap-1 hover:text-fg sm:flex" aria-label="Search and commands"><Kbd>⌘K</Kbd></button>
        </span>
      </header>
      {quiet ? (
        /* relative: an absolutely placed element inside a page (a screen-reader-only label, a tooltip) is placed within this
           scrolling area; without it, it is placed on the whole window, which then scrolls the top bar away (End key) */
        <div className="v8 relative min-h-0 flex-1 overflow-auto outline-none" id="main" tabIndex={-1} data-testid="page-scroll"><Outlet /></div>
      ) : (
        <main className="relative flex min-h-0 min-w-0 flex-1 flex-col bg-bg-0 outline-none" id="main" tabIndex={-1} data-testid="page-scroll"><Outlet /></main>
      )}
      {palette && <Palette onClose={closePalette} />}
    </div>
  );
}

/** Recheck H: /api/runs/search lists only backtest, study, discovery and portfolio runs unless asked for kinds (research_api.py
    runs_search; db.list_runs splits the parameter on commas), so an optimization or ML run, which opens on its own page
    (results/runPage.ts), could never be found here. */
const PALETTE_RUN_KINDS = "backtest,study,discovery,portfolio,optimization,ml";

function Palette({ onClose }: { onClose: (navigated: boolean) => void }) {
  const nav = useNavigate();
  const box = useRef<HTMLDivElement>(null);
  // every run and every research notebook is searchable here: by name, symbol, id, pricing basis, or a question that was asked
  const runs = useQuery({ queryKey: ["runs", "palette"], queryFn: () => api.get<any[]>(`/api/runs/search?kind=${PALETTE_RUN_KINDS}&limit=300`) });
  const sessions = useQuery({ queryKey: ["notebooks", ""], queryFn: () => api.get<any[]>("/api/ai/search?q=&limit=200") });
  const strategies = useQuery({ queryKey: ["strategies"], queryFn: () => api.get<any[]>("/api/strategies") });
  // V13 final walk D5: saved results (the Library) were not searched here, while the Tools menu says "⌘K searches everything":
  // "reverse" did not find "Strategy D (reverse: ...)". The Library's own search (GET /api/lib/entries?q=, a substring of the
  // title, headline, symbol, id or reading) is asked for the longest word typed; the palette then keeps the entries holding every word.
  const [term, setTerm] = useState("");
  const [needle, setNeedle] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setNeedle(libraryNeedle(term)), 200);
    return () => clearTimeout(t);
  }, [term]);
  const library = useQuery({
    queryKey: ["palette-library", needle], enabled: needle.length >= 2, staleTime: 30_000,
    queryFn: () => api.get<{ entries: { ref: string; kind: string; title: string; href?: string; symbol?: string }[] }>(`/api/lib/entries?q=${encodeURIComponent(needle)}&limit=30`),
  });
  const libraryHits = needle.length >= 2 ? (library.data?.entries || []).filter((e) => e.href) : [];
  const go = (to: string) => {
    nav(to);
    onClose(true);
  };
  const shortcuts = useMemo(() => [
    ["⌘K", "Command palette"], ["↵", "Send a request (AI Lab)"], ["⌘↵", "Run backtest (builder)"], ["⌘S", "Save strategy (builder)"], ["⌘\\", "Collapse sidebar"], ["g + key", "Go to page"],
    ["space / ← →", "Play / step (trade replay)"],
  ], []);
  return (
    <div className="cmdk-overlay" onClick={() => onClose(false)}>
      {/* a dialog: Tab stays inside it (users r2 B4: Tab reached the page behind it); Escape gives the focus back to the opener */}
      <div ref={box} role="dialog" aria-modal="true" aria-label="Search and commands" className="contents"
        onKeyDown={(e) => { if (e.key === "Tab") trapTab(box.current, e.nativeEvent); }}>
      <Command className="mx-auto mt-[14vh] w-[560px] max-w-[calc(100vw-24px)] overflow-hidden rounded-md border border-line-2 bg-bg-1 shadow-2xl" onClick={(e) => e.stopPropagation()}
        filter={paletteMatch} onKeyDown={(e) => e.key === "Escape" && onClose(false)}>
        <Command.Input autoFocus value={term} onValueChange={setTerm} placeholder="Search saved results, research, runs and strategies, or jump to a page…" className="h-10 w-full border-b border-line bg-transparent px-3 text-sm outline-none placeholder:text-faint" />
        <Command.List className="max-h-[52vh] overflow-auto p-1 text-xs">
          <Command.Empty className="p-3 text-muted" data-testid="palette-empty">
            Nothing here contains every word typed. Saved research is in the Library; futures sessions and imported files are on the Futures page.
          </Command.Empty>
          <Command.Group heading="Pages" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {NAV.map((n) => (
              <Command.Item key={n.to} value={`page ${n.label} ${n.to.slice(1)} ${n.desc ?? ""}`} onSelect={() => go(n.to)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <n.icon className="size-3.5 shrink-0 text-muted" /> <span className="shrink-0">{n.label}</span>
                {n.desc && <span className="truncate text-faint">{n.desc}</span>}
                <span className="ml-auto shrink-0 font-mono text-faint">g {n.key}</span>
              </Command.Item>
            ))}
          </Command.Group>
          {libraryHits.length > 0 && (
            <Command.Group heading="Library" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5" data-testid="palette-library">
              {libraryHits.map((e) => (
                <Command.Item key={e.ref} value={`library ${e.title} ${e.ref} ${e.symbol || ""} ${e.kind}`} onSelect={() => go(e.href!)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                  <Library className="size-3.5 shrink-0 text-muted" /> <span className="truncate">{e.title}</span> <span className="ml-auto shrink-0 text-faint">{e.kind}</span>
                </Command.Item>
              ))}
            </Command.Group>
          )}
          <Command.Group heading="Research sessions" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {(sessions.data || []).map((x) => (
              <Command.Item key={x.id} value={`research ${x.title} ${x.id} ${x.match || ""}`} onSelect={() => go(`/ask/${x.id}`)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <Sparkles className="size-3.5 text-muted" /> <span className="truncate">{x.title}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Runs" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {(runs.data || []).map((r) => (
              <Command.Item key={r.id} value={`run ${r.name} ${r.id} ${(r.symbols || []).join(" ")} ${r.mode || ""} ${r.kind}`} onSelect={() => go(runPage(r) ?? `/results/${r.id}`)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <StatusDot status={r.status} /> <span className="truncate">{r.name}</span> <span className={cn("ml-auto whitespace-nowrap", r.mode === "modeled" ? "text-warn" : "text-faint")}>{r.mode === "modeled" ? "theoretical" : r.mode === "trades" ? "trade prints" : r.mode === "historical" ? "quotes" : r.kind}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Strategies" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {(strategies.data || []).map((s) => (
              <Command.Item key={s.id} value={`strategy ${s.name}`} onSelect={() => go(`/builder?strategy=${s.id}`)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <Blocks className="size-3.5 text-muted" /> {s.name} <span className="ml-auto text-faint">{s.symbol}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Keyboard shortcuts" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {shortcuts.map(([k, l]) => (
              <Command.Item key={k} value={`shortcut ${l}`} className="flex items-center gap-2 rounded-sm px-2 py-1 text-muted data-[selected=true]:bg-bg-3">
                <span className="w-28 font-mono text-fg-2">{k}</span> {l}
              </Command.Item>
            ))}
          </Command.Group>
        </Command.List>
      </Command>
      </div>
    </div>
  );
}

/** The word of what was typed that the Library is asked for: the longest one (the server matches one substring). */
export function libraryNeedle(typed: string): string {
  return typed.trim().split(/\s+/).filter(Boolean).reduce((a, w) => (w.length > a.length ? w : a), "").slice(0, 100);
}

/** The palette's search: an item is kept when every word typed appears in it (any order, any case). cmdk's own score keeps
    any item whose letters merely occur in order, so "my file" kept almost every long question and nothing seemed to filter. */
export function paletteMatch(value: string, search: string): number {
  const v = value.toLowerCase();
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  return words.every((w) => v.includes(w)) ? 1 : 0;
}

/** Another copy of Strata (on the other side of a container boundary) holds this data directory. This copy has not opened
 * the database, so nothing here would be saved: say so on the whole page, and point at the copy that is running. */
function Standby({ s }: { s: any }) {
  const h = s.holder || {};
  const started = h.started ? `${String(h.started).slice(0, 16).replace("T", " ")} UTC` : null;
  return (
    <div className="flex h-full items-center justify-center bg-bg p-6" data-testid="standby">
      <div className="max-w-[560px] rounded-sm border border-warn/40 bg-bg-1 p-6">
        <div className="text-2xs uppercase tracking-wider text-warn">Standby</div>
        <h1 className="mt-1 text-lg text-fg">{s.starting ? "The other copy has gone. Starting…" : "This copy of Strata is not running the app"}</h1>
        {!s.starting && (
          <>
            <p className="mt-3 text-sm leading-relaxed text-fg-2">
              The same data folder is already open in another copy of Strata: <span className="text-fg" data-testid="standby-holder">{h.where || "another machine"}</span>
              {(h.engine_version || started) && <span className="text-muted"> ({[h.engine_version && `engine ${h.engine_version}`, started && `started ${started}`].filter(Boolean).join(", ")})</span>}.
            </p>
            <p className="mt-2 text-sm leading-relaxed text-fg-2">
              A copy on your computer and a copy in a container cannot share one database: each silently drops what the other saved. So this copy has not opened it, and <span className="text-fg">nothing entered here would be saved</span>.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              {h.url && <a className="rounded-sm bg-accent px-3 py-1.5 text-sm text-bg hover:opacity-90" href={h.url} data-testid="standby-open">Open the running copy</a>}
              <span className="text-xs text-muted">{h.url ? "or stop" : "Stop"} that copy and this page continues by itself within about 20 seconds.</span>
            </div>
            {s.checking && <p className="mt-3 text-2xs text-muted">Checking whether that copy is still running…</p>}
          </>
        )}
      </div>
    </div>
  );
}
