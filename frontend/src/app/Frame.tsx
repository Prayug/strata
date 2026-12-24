/* The frame around every page: the sidebar, the page beside it, ⌘K, the keyboard, and what to say when the engine is not there. */
import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, queryClient } from "@/lib/api";
import { useUi } from "@/lib/store";
import { ALL_PLACES } from "./nav";
import { Palette } from "./Palette";
import { placeToRestore, usePlace } from "./place";
import { Sidebar } from "./Sidebar";
import { Standby } from "./Standby";

/** The pages drawn with the older tools' own dense layout: each fills the page area and scrolls inside itself. */
const DENSE = ["/lab", "/explore", "/builder", "/results", "/replay", "/optimize", "/portfolio", "/strategies", "/data", "/settings", "/status", "/sensitivity", "/encyclopedia",
  "/patterns", "/findings", "/ml", "/ide", "/forward", "/registry"];
export const isDense = (path: string) => DENSE.some((p) => path === p || path.startsWith(`${p}/`));

type Side = "full" | "rail" | "top";
const sideFor = (w: number, collapsed: boolean): Side => (w < 640 ? "top" : collapsed || w < 980 ? "rail" : "full");

function useWidth(): number {
  const [w, setW] = useState(() => window.innerWidth);
  useEffect(() => {
    const on = () => setW(window.innerWidth);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return w;
}

const typing = (t: EventTarget | null) => {
  const el = t as HTMLElement | null;
  return !!el && (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.isContentEditable);
};

export function Frame() {
  const nav = useNavigate();
  const loc = useLocation();
  const { navCollapsed, set } = useUi();
  const side = sideFor(useWidth(), navCollapsed);
  const page = useRef<HTMLDivElement>(null);
  const [restore] = useState(() => placeToRestore(loc.pathname));
  const [palette, setPalette] = useState(false);
  const opener = useRef<HTMLElement | null>(null);  // gets the focus back when the palette is left with Escape
  usePlace(useCallback(() => page.current, []));

  const openPalette = useCallback(() => setPalette((p) => { if (!p) opener.current = document.activeElement as HTMLElement | null; return !p; }), []);
  const closePalette = (navigated: boolean) => {
    setPalette(false);
    const back = opener.current;
    opener.current = null;
    if (!navigated && back?.isConnected) setTimeout(() => back.focus?.(), 0);
  };

  // while another copy of Strata holds the data folder this one is on standby: ask often, and load everything once it is over
  const health = useQuery({ queryKey: ["health"], queryFn: () => api.get<any>("/api/health"), refetchInterval: (q) => (q.state.data?.standby || q.state.status === "error" ? 2000 : 15_000), retry: false });
  const standby = health.data?.standby || null;
  const away = health.isError && !health.isFetching;
  const wasAway = useRef(false);
  useEffect(() => {
    if (standby || away) wasAway.current = true;
    else if (wasAway.current && health.isSuccess) { wasAway.current = false; void queryClient.invalidateQueries(); }
  }, [standby, away, health.isSuccess]);

  useEffect(() => {
    let g = 0;
    const on = (e: KeyboardEvent) => {
      const mod = e.metaKey || e.ctrlKey;
      if (mod && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); return; }
      if (mod && e.key === "\\") { e.preventDefault(); set({ navCollapsed: !useUi.getState().navCollapsed }); return; }
      if (mod || e.altKey || typing(e.target)) return;
      if (e.key === "g") { g = Date.now(); return; }
      if (Date.now() - g < 900) {
        g = 0;
        const to = ALL_PLACES.find((p) => p.key === e.key)?.to;
        if (to) nav(to);
      } else if (e.key === "?") openPalette();
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, [nav, set, openPalette]);

  // after a move to another page the keyboard starts at its heading, unless the page put the focus somewhere itself
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    let tries = 0, timer: ReturnType<typeof setTimeout>;
    const look = () => {
      const at = document.activeElement as HTMLElement | null;
      if (!page.current || (at && at !== document.body && !at.closest("[data-testid=frame]") && document.contains(at))) return;
      const h = page.current.querySelector<HTMLElement>("h1, h2");
      if (h) { if (!h.hasAttribute("tabindex")) h.tabIndex = -1; h.focus({ preventScroll: true }); }
      else if (++tries < 30) timer = setTimeout(look, 100);
      else page.current.focus({ preventScroll: true });
    };
    timer = setTimeout(look, 30);
    return () => clearTimeout(timer);
  }, [loc.pathname]);

  if (standby) return <Standby s={standby} />;
  if (restore && loc.pathname === "/" && restore !== "/") return <RestoreTo path={restore} />;
  const dense = isDense(loc.pathname);
  return (
    <div className="app" data-side={side}>
      <a href="#main" className="skip-link" data-testid="skip-link" onClick={(e) => { e.preventDefault(); page.current?.focus(); }}>Skip to the page</a>
      <Sidebar narrow={side === "top"} onSearch={openPalette} onExpand={() => set({ navCollapsed: false })} />
      <div className={dense ? "app-page" : "app-page v8"} data-tool={dense ? "" : undefined} ref={page} id="main" role="main" tabIndex={-1} data-testid="page-scroll">
        {away && <Away />}
        <Outlet />
      </div>
      {palette && <Palette onClose={closePalette} />}
    </div>
  );
}

let restored = false;
/** Once, at the start: open the place that was open when Strata was quit. The first page is then one step back, or one click. */
function RestoreTo({ path }: { path: string }) {
  if (restored) return <Navigate to="/" replace />;
  restored = true;
  return <Navigate to={path} replace />;
}

function Away() {
  return (
    <div role="alert" data-testid="api-offline" style={{ padding: "9px 34px", borderBottom: "1px solid var(--rule-2)", background: "var(--ink-2)", fontSize: 13.5 }}>
      Strata's engine is not answering. What is on screen is still correct, but nothing new can be calculated. This page tries again every two seconds;
      if it does not come back, choose <b>Strata &gt; Restart Strata</b> in the menu bar.
    </div>
  );
}
