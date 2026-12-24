/** Another copy of Strata (on the other side of a container boundary) holds this data directory. This copy has not opened
 * the database, so nothing here would be saved: say so on the whole page, and point at the copy that is running. */
export function Standby({ s }: { s: any }) {
  const h = s.holder || {};
  const started = h.started ? `${String(h.started).slice(0, 16).replace("T", " ")} UTC` : null;
  return (
    <div className="flex h-full items-center justify-center bg-bg p-6" data-testid="standby">
      <div className="max-w-[560px] rounded-sm border border-warn/40 bg-bg-1 p-6">
        <div className="text-2xs uppercase tracking-wider text-warn">Standby</div>
        <h1 className="mt-1 text-lg text-fg">{s.starting ? "The other copy has gone. Starting…" : "This copy of Strata is not running the app"}</h1>
        {!s.starting && (
          <>
            <p className="mt-3 text-sm leading-relaxed text-fg-2">
              The same data folder is already open in another copy of Strata: <span className="text-fg" data-testid="standby-holder">{h.where || "another machine"}</span>
              {(h.engine_version || started) && <span className="text-muted"> ({[h.engine_version && `engine ${h.engine_version}`, started && `started ${started}`].filter(Boolean).join(", ")})</span>}.
            </p>
            <p className="mt-2 text-sm leading-relaxed text-fg-2">
              A copy on your computer and a copy in a container cannot share one database: each silently drops what the other saved. So this copy has not opened it, and <span className="text-fg">nothing entered here would be saved</span>.
            </p>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              {h.url && <a className="rounded-sm bg-accent px-3 py-1.5 text-sm text-bg hover:opacity-90" href={h.url} data-testid="standby-open">Open the running copy</a>}
              <span className="text-xs text-muted">{h.url ? "or stop" : "Stop"} that copy and this page continues by itself within about 20 seconds.</span>
            </div>
            {s.checking && <p className="mt-3 text-2xs text-muted">Checking whether that copy is still running…</p>}
          </>
        )}
      </div>
    </div>
  );
}
