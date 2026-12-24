/* ⌘K: every page, saved result, notebook, builder run and strategy, found by any words of it. */
import { useQuery } from "@tanstack/react-query";
import { Command } from "cmdk";
import { Blocks, FlaskConical, FolderOpen as Library } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { StatusDot } from "@/components/common";
import { api } from "@/lib/api";
import { trapTab } from "@/lib/focus";
import { cn } from "@/lib/format";
import { runPage } from "@/pages/results/runPage";
import { ALL_PLACES } from "./nav";

/** Recheck H: /api/runs/search lists only backtest, study, discovery and portfolio runs unless asked for kinds (research_api.py
    runs_search; db.list_runs splits the parameter on commas), so an optimization or ML run, which opens on its own page
    (results/runPage.ts), could never be found here. */
const PALETTE_RUN_KINDS = "backtest,study,discovery,portfolio,optimization,ml";

const SHORTCUTS: [string, string][] = [
  ["\u2318K", "Search everything"], ["?", "Open this list"], ["g, then a letter", "Go to a page: its letter stands beside it above"], ["\u2318\\", "Narrow or widen the sidebar"],
  ["\u2191 \u2193", "Walk through a list of trades or days"], ["\u2190 \u2192", "Read a chart bar by bar, once it is selected"], ["+  \u2212  0", "Zoom a chart in, out, and back to the whole day"],
  ["L  S  X, then \u21b5", "Practice: long, short or skip, then decide"], ["space  \u2192  J  N", "Practice: play, one bar, the outcome, the next day"],
  ["\u2318\u21b5  \u2318S", "Strategy builder: run, save"], ["space  \u2190 \u2192", "Trade replay: play, step"],
];

export function Palette({ onClose }: { onClose: (navigated: boolean) => void }) {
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
  return (
    <div className="cmdk-overlay" onClick={() => onClose(false)}>
      {/* a dialog: Tab stays inside it (users r2 B4: Tab reached the page behind it); Escape gives the focus back to the opener */}
      <div ref={box} role="dialog" aria-modal="true" aria-label="Search and commands" className="contents"
        onKeyDown={(e) => { if (e.key === "Tab") trapTab(box.current, e.nativeEvent); }}>
      <Command className="mx-auto mt-[14vh] w-[560px] max-w-[calc(100vw-24px)] overflow-hidden rounded-md border border-line-2 bg-bg-1 shadow-2xl" onClick={(e) => e.stopPropagation()}
        filter={paletteMatch} onKeyDown={(e) => e.key === "Escape" && onClose(false)}>
        <Command.Input autoFocus value={term} onValueChange={setTerm} placeholder="Search results, notebooks, strategies and pages" className="h-10 w-full border-b border-line bg-transparent px-3 text-sm outline-none placeholder:text-faint" />
        <Command.List className="max-h-[52vh] overflow-auto p-1 text-xs">
          <Command.Empty className="p-3 text-muted" data-testid="palette-empty">
            Nothing here contains every word typed.
          </Command.Empty>
          <Command.Group heading="Pages" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {ALL_PLACES.map((n) => (
              <Command.Item key={n.to} value={`page ${n.label} ${n.to.slice(1)} ${n.what}`} onSelect={() => go(n.to)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <n.icon className="size-3.5 shrink-0 text-muted" /> <span className="shrink-0">{n.label}</span>
                <span className="truncate text-faint">{n.what}</span>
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
          <Command.Group heading="Older notebooks" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
            {(sessions.data || []).map((x) => (
              <Command.Item key={x.id} value={`research ${x.title} ${x.id} ${x.match || ""}`} onSelect={() => go(`/ask/${x.id}`)} className="flex items-center gap-2 rounded-sm px-2 py-1.5 data-[selected=true]:bg-bg-3">
                <FlaskConical className="size-3.5 shrink-0 text-muted" /> <span className="truncate">{x.title}</span>
              </Command.Item>
            ))}
          </Command.Group>
          <Command.Group heading="Builder runs" className="[&_[cmdk-group-heading]]:label [&_[cmdk-group-heading]]:px-2 [&_[cmdk-group-heading]]:py-1.5">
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
            {SHORTCUTS.map(([k, l]) => (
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
