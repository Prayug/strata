/* What a page shows is kept in its address: a filter, an order and an open row survive Back, a reload and quitting, and a link to
   "the worst loss, on its chart" is just the address. A burst of changes (an arrow key held down, a word being typed) is drawn at
   once and written when it rests: the Mac window's browser takes 100 address changes in ten seconds and refuses the rest. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";

export type Change = Record<string, string | null | undefined>;
const REST = 150;

/** The address with these choices changed; a choice at its default leaves the address. */
export function patch(params: URLSearchParams, change: Change): URLSearchParams {
  const next = new URLSearchParams(params);
  for (const [k, v] of Object.entries(change)) { if (v === null || v === undefined || v === "") next.delete(k); else next.set(k, v); }
  return next;
}

/** `params`: the choices as they are now. `set`: change some, written at once; `step`, when the page then shows something else in their
    place (a table instead of a chart), makes it a step that Back undoes. `later`: change some during a burst.
    `resting`: false while a burst is going on; what is costly to show waits for it (useRested). */
export function useChoice() {
  const [address, setAddress] = useSearchParams();
  const [soon, setSoon] = useState<{ change: Change; resting: boolean } | null>(null);
  const held = useRef<Change>({}), wrote = useRef(0), timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const pending = useRef<Change>({});        // written, and not in the address yet: a second write goes on from it
  const latest = useRef({ address, setAddress });
  latest.current = { address, setAddress };
  const write = useCallback((step = false) => {
    clearTimeout(timer.current);
    const c = { ...pending.current, ...held.current };
    held.current = {};
    pending.current = c;
    wrote.current = Date.now();
    setSoon({ change: c, resting: true });   // drawn until the address itself has it: the router moves a moment later
    latest.current.setAddress(patch(latest.current.address, c), { replace: !step, state: history.state?.usr });
  }, []);
  const set = useCallback((c: Change, step = false) => { held.current = { ...held.current, ...c }; write(step); }, [write]);
  const later = useCallback((c: Change) => {
    const quiet = Date.now() - wrote.current > REST && !Object.keys(held.current).length;
    held.current = { ...held.current, ...c };
    if (quiet) { write(); return; }
    setSoon({ change: { ...pending.current, ...held.current }, resting: false });
    clearTimeout(timer.current);
    timer.current = setTimeout(write, REST);
  }, [write]);
  useEffect(() => () => clearTimeout(timer.current), []);
  const there = !soon || (soon.resting && Object.entries(soon.change).every(([k, v]) => (address.get(k) ?? "") === (v ?? "")));
  if (there) pending.current = {};
  useEffect(() => { if (there) setSoon(null); }, [there]);
  const params = useMemo(() => (there || !soon ? address : patch(address, soon.change)), [address, soon, there]);
  return { params, set, later, resting: !soon || soon.resting };
}

/** The value once a burst has come to rest. */
export function useRested<T>(x: T, resting: boolean): T {
  const kept = useRef(x);
  if (resting) kept.current = x;
  return kept.current;
}
