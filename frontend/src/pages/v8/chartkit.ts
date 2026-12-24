/* What every chart of the notebook shares: the colours (the same as the CSS variables of v8.css) and the width of the column. */
import { useEffect, useRef, useState } from "react";
import { T } from "../v12/theme";

export const C = { paper: T.paper, paper2: T.paper2, mute: T.mute, faint: T.faint, rule: T.rule, rule2: T.rule2, amber: T.amber, amber2: "#f2bd6b", up: T.gain, down: T.loss, ink: T.surface };

export function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(720);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver((e) => setW(Math.max(280, Math.floor(e[0].contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}
