/* What every chart of the notebook shares: the colours (the same as the CSS variables of v8.css) and the width of the column. */
import { useEffect, useRef, useState } from "react";

export const C = { paper: "#ece8e0", paper2: "#c4beb3", mute: "#8f897f", faint: "#615d56", rule: "#262a32", rule2: "#353a44", amber: "#e8a33d", amber2: "#f3c071", up: "#45b58f", down: "#e3654f", ink: "#0c0d10" };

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
