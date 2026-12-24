/* What data collection and forward tests did while nobody was looking. */
import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui";
import { api, queryClient } from "@/lib/api";
import { ago, cn } from "@/lib/format";

export function Notes() {
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api.get<{ notifications: any[]; unread: number }>("/api/notifications?limit=30"), refetchInterval: 30_000 });
  const n = q.data?.unread || 0;
  const read = async () => { if (n) { await api.post("/api/notifications/read", {}); queryClient.invalidateQueries({ queryKey: ["notifications"] }); } };
  return (
    <Popover onOpenChange={(o) => { if (!o) read(); }}>
      <PopoverTrigger asChild>
        <button className="go" aria-label={`Notes from data collection and forward tests${n ? `: ${n} unread` : ""}`} data-testid="notifications">
          <Bell aria-hidden style={n ? { color: "var(--amber)" } : undefined} /><span>Notes</span>{n > 0 && <span className="num" style={{ color: "var(--amber)" }}>{n}</span>}
        </button>
      </PopoverTrigger>
      <PopoverContent side="right" align="end" className="w-[380px] !p-0">
        <div className="border-b border-line px-3 py-2 text-xs font-medium">What happened while you were away
          <div className="mt-0.5 text-2xs font-normal text-muted" data-testid="notifications-what">Data collection cycles, sessions that could not be recovered and forward checks. A result made with an earlier engine says so on its own card and page.</div>
        </div>
        <div className="max-h-[340px] overflow-auto">
          {(q.data?.notifications || []).length === 0 && <div className="px-3 py-5 text-xs text-muted">Nothing yet. Collection cycles and forward evaluations leave a note here. Strata sends nothing to any outside service.</div>}
          {(q.data?.notifications || []).map((x) => (
            <a key={x.id} href={x.link || "#"} className={cn("block border-b border-line/60 px-3 py-2 text-xs hover:bg-bg-2", !x.read && "bg-accent/[0.04]")}>
              <div className="flex items-center gap-2"><span className={cn("size-1.5 rounded-full", x.level === "error" ? "bg-down" : x.level === "warn" ? "bg-warn" : "bg-up")} /><span className="font-medium text-fg">{x.title}</span><span className="ml-auto shrink-0 text-faint">{ago(x.created_at)}</span></div>
              {x.body && <div className="mt-0.5 pl-3.5 text-muted">{x.body}</div>}
            </a>
          ))}
        </div>
      </PopoverContent>
    </Popover>
  );
}
