/* The sidebar: the places in the order of the work, what you did last, what is running (each with its own Stop), and the rest. */
import { Search } from "lucide-react";
import { useEffect, useMemo } from "react";
import { Link, useLocation } from "react-router-dom";
import { useEntries, useLibraryLive } from "@/pages/v12/api";
import { apart } from "./apart";
import { PLACES, SUPPORT, TOOLS, isAt, type Place } from "./nav";
import { Notes } from "./Notes";
import { stopWork, useNow, useWork, workLine, type WorkItem } from "./work";

/** A calculation of a fraction of a second is not worth a row that flashes. */
const SHOW_AFTER = 0.8;

function Go({ p, path }: { p: Place; path: string }) {
  const on = isAt(p, path);
  return (
    <Link to={p.to} className="go" aria-current={on ? "page" : undefined} title={p.what} data-testid={p.to === "/" ? "nav-ask" : `nav-${p.to.slice(1)}`}>
      <p.icon aria-hidden /><span>{p.label}</span>
    </Link>
  );
}

function WorkRow({ w, now }: { w: WorkItem; now: number }) {
  const share = w.total > 1 ? w.done / w.total : null;
  return (
    <div className="work-row" data-testid="job">
      <div className="t">
        {w.href ? <Link to={w.href} title={w.title}>{w.title}</Link> : <span title={w.title}>{w.title}</span>}
        <button onClick={() => void stopWork(w.id)} disabled={!w.can_stop} aria-label={`Stop: ${w.title}`} data-testid="job-cancel">Stop</button>
      </div>
      <div className="m" data-testid="jobs-elapsed">{workLine(w, now)}</div>
      {share !== null && <div className="work-bar" role="progressbar" aria-valuemin={0} aria-valuemax={w.total} aria-valuenow={w.done} aria-label={w.title}><i style={{ width: `${Math.round(100 * share)}%` }} /></div>}
    </div>
  );
}

export function Work({ onExpand }: { onExpand: () => void }) {
  const q = useWork();
  const active = q.data?.active ?? [];
  const now = useNow(active.length > 0);
  const shown = active.filter((w) => w.kind === "question" || !w.started || now - w.started > SHOW_AFTER);
  if (!shown.length) return null;
  return (
    <section className="work" aria-label="Running now" data-testid="jobs-row">
      <button className="work-count" onClick={onExpand} aria-label={`${shown.length} running. Show them`}>{shown.length}</button>
      {shown.slice(0, 4).map((w) => <WorkRow key={w.id} w={w} now={now} />)}
      {shown.length > 4 && <div className="m">and {shown.length - 4} more</div>}
    </section>
  );
}

export function Sidebar({ onSearch, onExpand, narrow, offline, invented }: { onSearch: () => void; onExpand: () => void; narrow: boolean; offline: boolean; invented: boolean }) {
  const { pathname } = useLocation();
  const entries = useEntries({ limit: 12, recent: true });
  useLibraryLive();
  const recent = useMemo(() => (entries.data?.entries ?? []).filter((e) => e.href).slice(0, 6), [entries.data]);
  const names = useMemo(() => apart(recent.map((e) => e.title)), [recent]);
  const tool = TOOLS.flatMap((g) => g.items).find((p) => isAt(p, pathname));
  // the window's own title says where you are (the Mac's Window menu and Mission Control show it)
  const here = [...PLACES, ...SUPPORT].find((p) => isAt(p, pathname)) ?? tool;
  useEffect(() => { document.title = here ? `${here.label} · Strata` : "Strata"; }, [here]);
  return (
    <aside className="side" data-testid="frame">
      <Link to="/" className="side-top" data-testid="wordmark" aria-label="Strata, ask a question">
        <svg viewBox="0 0 32 32" width="15" height="15" aria-hidden><path d="M4 24h24M4 16h16M4 8h8" stroke="#e8a33d" strokeWidth="3.5" /></svg><b>STRATA</b>
      </Link>
      <nav aria-label="Main" style={narrow ? { display: "contents" } : undefined}>{PLACES.map((p) => <Go key={p.to} p={p} path={pathname} />)}</nav>
      {recent.length > 0 && (
        <>
          <h2>Recent <Link to="/library">See all</Link></h2>
          <div className="side-recent" data-testid="side-recent">
            {recent.map((e, i) => <Link key={e.ref} to={e.href} title={e.title} aria-label={e.title} aria-current={e.href === pathname ? "page" : undefined}>{names[i]}</Link>)}
          </div>
        </>
      )}
      <div className="side-fill" />
      <Work onExpand={onExpand} />
      <div className="side-foot">
        {invented && <span className="side-offline" title="This library holds invented prices. Your own is opened with Use the Usual Data Folder, in the Strata menu.">Made-up market</span>}
        {offline && <span className="side-offline" title="Strata was started in offline mode. Stored data and saved results work as always; nothing new is fetched and Claude is not asked, until it is started without that mode." data-testid="offline">Offline: nothing leaves this Mac</span>}
        {/* a specialist page that is open is always listed, so the sidebar never leaves you without a mark of where you are */}
        {tool && <Go p={tool} path={pathname} />}
        {SUPPORT.map((p) => <Go key={p.to} p={p} path={pathname} />)}
        <Notes />
        <button className="go" onClick={onSearch} aria-label="Search and commands"><Search aria-hidden /><span>Search</span><kbd>⌘K</kbd></button>
      </div>
    </aside>
  );
}
