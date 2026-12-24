/* Where everything is: one list of pages, one name for each, used by the sidebar, the tools page, ⌘K and the "g" shortcuts.
   A page added to Strata is added here once. Old addresses keep working (main.tsx); `match` says which of them light up an entry. */
import {
  BadgeCheck, BarChart3, Blocks, BookOpenText, BrainCircuit, Briefcase, ChartCandlestick, CircleHelp, Code2, Compass, Crosshair, Database, FlaskConical, FolderOpen, Grid3x3,
  Library as LibraryIcon, Microscope, PlayCircle, Scale, Settings as SettingsIcon, ShieldCheck, Sigma, Snowflake, Wrench, Waves,
} from "lucide-react";

export type Place = { to: string; label: string; icon: any; key: string; match?: string[]; what: string };

/** The sidebar, in the order of the work: ask, find it again, futures, practice, account rules, what the lab found. */
export const PLACES: Place[] = [
  { to: "/", label: "Ask", icon: CircleHelp, key: "a", match: ["/ask", "/c/"], what: "Ask a question about stored market history, or start from a ready one" },
  { to: "/library", label: "Library", icon: FolderOpen, key: "l", match: ["/r/", "/i/", "/compare"], what: "Everything you have run: studies, backtests, comparisons and conversations" },
  { to: "/futures", label: "Futures", icon: ChartCandlestick, key: "u", what: "Price paths, sessions and simulated trades on stored futures bars" },
  { to: "/practice", label: "Practice", icon: Crosshair, key: "h", what: "Trade a hidden past session, then see whether your calls beat a coin flip" },
  { to: "/account", label: "Account rules", icon: ShieldCheck, key: "c", what: "Would a backtest's trades have survived an account's rules?" },
  { to: "/discover", label: "Lab findings", icon: Compass, key: "v", what: "Ideas a program searched through by itself, and why nearly all of them failed" },
];
export const SUPPORT: Place[] = [
  { to: "/tools", label: "All tools", icon: Wrench, key: "q", what: "Every other page of Strata, with what it is for" },
  { to: "/data", label: "Data", icon: Database, key: "d", what: "What price history is stored, and how to add more" },
  { to: "/settings", label: "Settings", icon: SettingsIcon, key: "s", what: "Who answers questions, keys, time zone" },
];

/** The specialist pages, by what you would be doing. They are on the All tools page and in ⌘K. */
export const TOOLS: { id: string; label: string; what: string; items: Place[] }[] = [
  { id: "explore", label: "Look for something", what: "Patterns and market behaviour, without writing a strategy first", items: [
    { to: "/patterns", label: "Patterns", icon: Waves, key: "w", what: "Search the daily history for repeating behaviour" },
    { to: "/encyclopedia", label: "Market behaviour", icon: BookOpenText, key: "e", what: "Reference pages: gaps, ranges, times of day" },
    { to: "/sensitivity", label: "Sensitivity", icon: Grid3x3, key: "n", what: "How a pattern changes as its threshold moves" },
    { to: "/findings", label: "Notes and findings", icon: LibraryIcon, key: "k", what: "Conclusions you saved from notebooks" },
    { to: "/explore", label: "Chart explorer", icon: Microscope, key: "m", what: "Browse any stored day and its option prices" },
    { to: "/ml", label: "Machine learning", icon: BrainCircuit, key: "j", what: "Fit a model on past sessions and test it on later ones" },
    { to: "/lab", label: "Research notebook", icon: FlaskConical, key: "y", what: "The older notebook: questions answered by built-in rules" },
  ] },
  { id: "build", label: "Build a strategy by hand", what: "When you want every rule under your own control", items: [
    { to: "/builder", label: "Visual builder", icon: Blocks, key: "b", match: ["/strategies"], what: "Assemble legs, entries and exits" },
    { to: "/ide", label: "Strategy code", icon: Code2, key: "i", what: "Write a strategy as code" },
  ] },
  { id: "validate", label: "Check a strategy harder", what: "Older runs, optimisation and forward tests", items: [
    { to: "/check", label: "Check the numbers", icon: BadgeCheck, key: "z", what: "Calculate your earlier answers again, and see what came out differently" },
    { to: "/results", label: "Builder backtests", icon: BarChart3, key: "r", what: "Results of the builder and the code page" },
    { to: "/forward", label: "Forward tests", icon: Snowflake, key: "f", what: "Freeze an idea today and judge it only on the days that follow" },
    { to: "/optimize", label: "Optimisation", icon: Sigma, key: "o", what: "Try many settings, with the penalty for having tried them" },
    { to: "/registry", label: "Experiment record", icon: Scale, key: "x", what: "Every experiment, including the ones that failed" },
    { to: "/replay", label: "Trade replay", icon: PlayCircle, key: "t", what: "Step through a builder backtest's trade minute by minute" },
    { to: "/portfolio", label: "Portfolio", icon: Briefcase, key: "p", what: "Combine several builder backtests" },
  ] },
];

export const ALL_PLACES: Place[] = [...PLACES, ...SUPPORT, ...TOOLS.flatMap((g) => g.items)];

/** Whether `path` belongs to this place. "/" is only itself (and what `match` adds). */
export function isAt(p: Place, path: string): boolean {
  const own = p.to === "/" ? path === "/" : path === p.to || path.startsWith(`${p.to}/`);
  return own || (p.match ?? []).some((m) => (m.endsWith("/") ? path.startsWith(m) : path === m || path.startsWith(`${m}/`)));
}
