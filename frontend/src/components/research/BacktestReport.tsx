/* Compact option-backtest report used inside the research workspace. */
import { cn } from "@/lib/format";

export function PricingBadge({ modeled, className }: { modeled: boolean; className?: string }) {
  return modeled ? (
    <span className={cn("rounded-[2px] border border-warn/60 bg-warn/10 px-1.5 py-px text-[10px] font-semibold tracking-wider text-warn", className)} title="Option premiums are theoretical estimates from a pricing model, not observed market prices">MODELED · ESTIMATED PREMIUMS</span>
  ) : (
    <span className={cn("rounded-[2px] border border-up/50 bg-up/10 px-1.5 py-px text-[10px] font-semibold tracking-wider text-up", className)} title="Fills and marks use observed historical option quotes">HISTORICAL OPTIONS · OBSERVED QUOTES</span>
  );
}

export function dataResolutionLines(meta: any): string[] {
  return Object.entries(meta?.data_resolution || {}).map(([sym, r]: any) => {
    const mix = Object.entries(r.underlying_sessions_by_resolution || {}).map(([k, n]) => `${n} sessions at ${k}`).join(", ");
    return `${sym} - options: ${r.options}${r.trade_based ? " (some fills from last-trade prints; no spread invented)" : ""}; underlying: ${mix}`;
  });
}

export function excludedRows(diag: any): { reason: string; count: number; sample: string[] }[] {
  const ex = diag?.excluded_sessions;
  if (!ex) return [];
  return Object.entries(ex).map(([reason, days]: any) => ({ reason, count: days.length, sample: days.slice(0, 4) })).sort((a, b) => b.count - a.count);
}

