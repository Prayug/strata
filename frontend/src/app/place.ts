/* Coming back to where you were. Two things are kept in this browser's own storage, and nothing is sent anywhere:
     - the last place (its path, question mark part included) so that Strata opens there after it was quit
     - how far each place was scrolled, so that Back, and reopening, return to the same line
   What a page shows (filters, the chosen day, the chosen strategy) is in its address, so it comes back with the path. */
import { useEffect, useLayoutEffect } from "react";
import { useLocation, useNavigationType } from "react-router-dom";

const LAST = "strata.last-place", SCROLL = "strata.scroll", LINK = "strata.scroll-link", OPENED = "strata.opened";
const KEEP_DAYS = 30, KEEP_PLACES = 60;

type Last = { path: string; at: number };
/** the link a place was left by, which of the same ones on the page it was, and how far below the top it stood: in a long list the parts not
    looked at yet are only guessed at in height, so Back goes to this line and not only to a number of points */
type Left = { href: string; n: number; y: number; line: number };
const read = <T,>(s: Storage, k: string): T | null => { try { return JSON.parse(s.getItem(k) || "null"); } catch { return null; } };
const write = (s: Storage, k: string, v: unknown) => { try { s.setItem(k, JSON.stringify(v)); } catch { /* storage full or switched off: the place is simply not remembered */ } };

/** Where to open: the last place, when Strata was just started and opened at its first page. Null otherwise. */
export function placeToRestore(path: string, now = Date.now(), local: Storage = localStorage, session: Storage = sessionStorage): string | null {
  const first = session.getItem(OPENED) === null;
  session.setItem(OPENED, "1");
  if (!first || path !== "/") return null;
  const last = read<Last>(local, LAST);
  if (!last || typeof last.path !== "string" || !last.path.startsWith("/") || last.path.startsWith("//") || last.path === "/") return null;
  return now - last.at < KEEP_DAYS * 86_400_000 ? last.path : null;
}

/** A page inside a page: what these name is read as a page of its own, from its top. A filter or an open row is not one. */
const PAGE_INSIDE = ["finding", "investigation", "id"];
export function placeOf(loc: { pathname: string; search: string }): string {
  const q = new URLSearchParams(loc.search), inside = PAGE_INSIDE.filter((k) => q.get(k)).map((k) => `${k}=${q.get(k)}`);
  return loc.pathname + (inside.length ? `?${inside.join("&")}` : "");
}

/** Remember this place and its scrolling; go back to the remembered line when the place is returned to. */
export function usePlace(scroller: () => HTMLElement | null) {
  const loc = useLocation();
  const how = useNavigationType();
  const key = loc.pathname + loc.search, place = placeOf(loc);
  useEffect(() => { write(localStorage, LAST, { path: key + loc.hash, at: Date.now() } satisfies Last); }, [key, loc.hash]);
  useLayoutEffect(() => {
    const el = scroller();
    if (!el) return;
    const kept = read<Record<string, number>>(localStorage, SCROLL) ?? {};
    const want = how === "POP" ? kept[place] ?? 0 : 0;
    // the page draws its data a moment after it opens: keep trying until it is tall enough, or until the reader scrolls
    let live = true, tries = 0, timer: ReturnType<typeof setTimeout> | undefined;
    const stop = () => { live = false; };
    const by = how === "POP" ? (read<Record<string, Left>>(localStorage, LINK) ?? {})[place] : undefined, same = (href: string) => [...el.querySelectorAll<HTMLElement>("a[href]")].filter((a) => a.getAttribute("href") === href);
    let still = 0;
    const settle = (until: number) => {
      if (!live) return;
      const a = same(by!.href)[by!.n], off = a ? a.getBoundingClientRect().top - el.getBoundingClientRect().top - by!.y : 0;
      if (Math.abs(off) > 1) { el.scrollTop += off; still = 0; } else if (a) still++;
      if (still < 6 && Date.now() < until) timer = setTimeout(() => settle(until), 30); else live = false;
    };
    const go = () => {
      if (!live) return;
      el.scrollTop = want;
      if (want && Math.abs(el.scrollTop - want) > 2 && ++tries < 60) timer = setTimeout(go, 100);
      else if (want && by && Math.abs(by.line - want) <= 2) settle(Date.now() + 1500);
      else live = false;
    };
    go();
    // the line is read when it moves, never later: by then the next page may already be drawn in the same box
    let line: number | null = null, saved: ReturnType<typeof setTimeout> | undefined;
    const keep = () => {
      if (line === null) return;
      const all = read<Record<string, number>>(localStorage, SCROLL) ?? {};
      delete all[place];
      write(localStorage, SCROLL, Object.fromEntries(Object.entries({ ...all, [place]: line }).slice(-KEEP_PLACES)));
      line = null;
    };
    const moved = () => { if (live) return; line = Math.round(el.scrollTop); clearTimeout(saved); saved = setTimeout(keep, 150); };
    const left = (e: MouseEvent) => {
      const a = (e.target as Element | null)?.closest?.<HTMLElement>("a[href]"), href = a?.getAttribute("href");
      if (!a || !href) return;
      const all = read<Record<string, Left>>(localStorage, LINK) ?? {};
      delete all[place];
      const now: Left = { href, n: same(href).indexOf(a), y: Math.round(a.getBoundingClientRect().top - el.getBoundingClientRect().top), line: Math.round(el.scrollTop) };
      write(localStorage, LINK, Object.fromEntries(Object.entries({ ...all, [place]: now }).slice(-KEEP_PLACES)));
    };
    el.addEventListener("click", left, { capture: true });
    el.addEventListener("scroll", moved, { passive: true });
    window.addEventListener("pagehide", keep);
    for (const e of ["wheel", "keydown", "pointerdown"]) el.addEventListener(e, stop, { passive: true, once: true });
    return () => {
      live = false; clearTimeout(timer); clearTimeout(saved); keep();
      el.removeEventListener("click", left, { capture: true }); el.removeEventListener("scroll", moved); window.removeEventListener("pagehide", keep);
      for (const e of ["wheel", "keydown", "pointerdown"]) el.removeEventListener(e, stop);
    };
    // changing a filter does not move the page
  }, [place]);
}
