/* How a decided session is shown bar by bar. Nothing here knows more than the bars already shown: how far the trade is, and that it is over,
   are read from those alone, so that no line, label or scale gives the end away before its bar. */
import type { Bar, Choice, Decided, Side } from "./api";

/** How many bars there are from the moment on. */
export const after = (bars: Bar[]) => bars.reduce((n, b) => n + (b[0] >= 0 ? 1 : 0), 0);
/** The warm-up and the first `step` bars from the moment on. */
export const upTo = (bars: Bar[], step: number) => bars.slice(0, bars.length - after(bars) + Math.max(0, step));

/** After how many bars the trade is over: the bar that decided it is the last one needed. Null when there is no trade to follow. */
export function endOf(bars: Bar[], trade: Side | null): number | null {
  if (!trade) return null;
  const last = trade.decisive.minute;
  return bars.reduce((n, b) => n + (b[0] >= 0 && b[0] <= last ? 1 : 0), 0);
}
/** Where a jump to the outcome lands: the end of the trade; without a trade, the flat time. */
export function outcomeAt(r: Decided): number {
  return endOf(r.bars, r.trade) ?? r.bars.reduce((n, b) => n + (b[0] >= 0 && b[0] < r.minutes_to_flat ? 1 : 0), 0);
}
export type Stage = "watching" | "over" | "past";
/** Whether the trade still runs at this step, has just been decided, or lies behind. */
export const stageOf = (r: Decided, step: number): Stage => { const end = outcomeAt(r); return step < end ? "watching" : step === end ? "over" : "past"; };

/** What the open trade is worth at a close, before costs. */
export function openWorth(side: Side, close: number, pointValue: number, contracts: number): { points: number; dollars: number } {
  const points = (side.side === "long" ? 1 : -1) * (close - side.entry.price);
  return { points, dollars: points * pointValue * contracts };
}

const two = (n: number) => String(n).padStart(2, "0");
/** The session clock `minute` minutes from the moment: "09:35" and -5 is "09:30". */
export function clockAt(at: string, minute: number): string {
  const [h, m] = at.split(":").map(Number), t = (((h * 60 + m + minute) % 1440) + 1440) % 1440;
  return `${two(Math.floor(t / 60))}:${two(t % 60)}`;
}

/** The place in the list where the chart begins and ends, in bars. Room on the right is always the same, so its size says nothing. */
export function windowOf(before: number, shown: number): { from: number; to: number } {
  const room = Math.max(14, Math.round((Math.min(before, 60) + shown) * 0.16)), from = shown > 30 ? Math.max(-0.5, before - 60.5) : -0.5;
  return { from, to: before + shown + room };
}

/** The lines a choice would draw before it is made: the fill is the next open, so they are near, not exact. */
export function plannedLines(choice: Choice | null, price: number, stop: number, target: number): { price: number; label: string; tone: "gain" | "loss" }[] {
  if (choice !== "long" && choice !== "short") return [];
  const up = choice === "long" ? 1 : -1;
  return [{ price: price + up * target, label: "Target, about", tone: "gain" }, { price: price - up * stop, label: "Stop, about", tone: "loss" }];
}

/** Names on lines that lie close: the highest line carries its name above it, the lowest below, and one in between is named only where it has the room. */
export function apart<T extends { y: number; under: boolean }>(tags: T[], room = 17): T[] {
  const by = [...tags].sort((a, b) => a.y - b.y), last = by.length - 1;
  return by.flatMap((t, i) => (i > 0 && i === last ? [{ ...t, under: true }] : i === 0 || t.y - by[i - 1].y >= room ? [t] : []));
}

export type Key = "long" | "short" | "skip" | "commit" | "play" | "one" | "jump" | "next";
const KEYS: Record<string, Key> = { l: "long", s: "short", x: "skip", Enter: "commit", " ": "play", ArrowRight: "one", j: "jump", n: "next" };
/** The key's meaning, or null: nothing while text is written, with a command key, or for a key that is held down (a held arrow may go on). */
export function keyOf(e: { key: string; repeat: boolean; metaKey: boolean; ctrlKey: boolean; altKey: boolean; target: EventTarget | null; defaultPrevented?: boolean }): Key | null {
  if (e.metaKey || e.ctrlKey || e.altKey || e.defaultPrevented) return null;
  const el = e.target as HTMLElement | null, tag = el?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el?.isContentEditable) return null;
  const k = KEYS[e.key.length === 1 ? e.key.toLowerCase() : e.key] ?? null;
  if (e.repeat && k !== "one") return null;
  // Enter and Space on a button press that button and nothing else; on the one of several that is chosen already, Enter goes on
  if ((k === "commit" || k === "play") && (tag === "BUTTON" || tag === "A" || tag === "SUMMARY")) return k === "commit" && el?.getAttribute("aria-checked") === "true" ? k : null;
  return k;
}
export const SPEEDS: [number, string][] = [[2, "Slow"], [7, "Normal"], [24, "Fast"]];
