/* Where the reader stands in a conversation. New text is followed only while the reader is at its end. An answer that is finished is
   shown from its beginning, and so is the last one when a conversation is opened; what is read in above it a moment later does not
   push it away. As soon as the reader moves, the page stays where it was put. */
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useNavigationType } from "react-router-dom";

type At = "end" | "answer" | "reader";
const NEAR = 60;    // this close to the end counts as at the end

const scroller = (el: HTMLElement | null): HTMLElement | null => {
  for (let p = el?.parentElement ?? null; p; p = p.parentElement) if (/auto|scroll/.test(getComputedStyle(p).overflowY)) return p;
  return null;
};

/** `page` holds the turns ([data-n]) and everything under them. Returns whether the reader is away from the end, and the way there. */
export function useStand(page: RefObject<HTMLElement | null>, sid: string | undefined, ready: boolean, running: boolean): { away: boolean; toEnd: () => void } {
  const back = useNavigationType() === "POP";     // Back and a reload return to the line that was read (app/place.ts)
  const at = useRef<At>("reader");
  const put = useRef(-1);                         // the line this page moved to itself: any other is the reader's
  const live = useRef(running);
  live.current = running;
  const [away, setAway] = useState(false);

  const go = useCallback(() => {
    const el = scroller(page.current);
    // while this page keeps the place itself, the browser must not move it as well; for a reader it does (what loads above pushes nothing away)
    page.current?.style.setProperty("overflow-anchor", at.current === "reader" ? "auto" : "none");
    if (!el || at.current === "reader") return;
    const turns = page.current!.querySelectorAll<HTMLElement>("[data-n]"), last = turns[turns.length - 1];
    if (!last) return;
    el.scrollTop = at.current === "end" ? el.scrollHeight : turns.length > 1 ? last.offsetTop : 0;
    put.current = el.scrollTop;
  }, [page]);

  useLayoutEffect(() => { at.current = back ? "reader" : live.current ? "end" : "answer"; put.current = -1; }, [sid, ready]); // eslint-disable-line react-hooks/exhaustive-deps
  const was = useRef(running);
  useLayoutEffect(() => {
    if (was.current && !running && at.current === "end") at.current = "answer";
    was.current = running;
    go();
  }, [running, go]);

  useEffect(() => {
    const el = scroller(page.current);
    if (!el || !page.current || !ready) return;
    const look = () => setAway(el.scrollHeight - el.clientHeight - el.scrollTop > NEAR);
    const moved = () => {
      const top = el.scrollTop, most = el.scrollHeight - el.clientHeight;
      look();
      if (Math.abs(top - put.current) < 2 || (put.current > most && most - top < 2)) return;     // this page's own move, or the page got shorter
      at.current = live.current && most - top < (top < put.current ? 4 : NEAR) ? "end" : "reader";
      put.current = top;
      if (at.current === "reader") go();
    };
    const grown = new ResizeObserver(() => { go(); look(); });
    grown.observe(page.current);
    el.addEventListener("scroll", moved, { passive: true });
    return () => { grown.disconnect(); el.removeEventListener("scroll", moved); };
  }, [page, go, ready, sid]);

  return { away, toEnd: useCallback(() => { at.current = "end"; go(); setAway(false); }, [go]) };
}
