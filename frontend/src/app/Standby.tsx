/* Shown instead of every page while this copy of Strata does not have the library open: another copy holds it, or its folder is not there.
   Nothing entered now would be kept, so there is nothing to enter. The page goes on by itself as soon as it can. */
interface Holder { where?: string; engine_version?: string; started?: string; url?: string | null; elsewhere?: boolean }
export interface StandbyState { standby: boolean; starting?: boolean; gone?: boolean; checking?: boolean; holder?: Holder; message?: string }

export function Standby({ s }: { s: StandbyState }) {
  const h = s.holder ?? {}, started = h.started ? `${h.started.slice(0, 16).replace("T", " ")} UTC` : null;
  const about = [h.engine_version && `engine ${h.engine_version}`, started && `started ${started}`].filter(Boolean).join(", ");
  // a folder that is away, or in use on another computer: the engine's own sentence says what it is and what to do
  const itself = !s.starting && (s.gone || h.elsewhere) ? s.message : null;
  return (
    <div className="standby" data-testid="standby">
      <div className="pg">
        <h1 className="pg-h">{s.starting ? "Starting…" : s.gone ? "The data folder is not there" : h.elsewhere ? "The data folder is in use on another computer" : "Another copy of Strata has the data open"}</h1>
        {s.starting ? <p className="lead" role="status">{s.gone ? "The data folder is there again." : "The other copy has gone. This one takes over."}</p>
          : itself ? <p className="lead" data-testid="standby-why">{itself}</p> : (
          <>
            <p className="lead">It is open in <span data-testid="standby-holder">{h.where || "another machine"}</span>{about && <span className="q">{` (${about})`}</span>}. Two copies cannot share one library: each would lose what the other saved. So this copy has not opened it, and nothing entered here would be kept.</p>
            <p className="note">{h.url && <a className="btn2 main" href={h.url} data-testid="standby-open">Open the running copy</a>}{h.url ? " Or stop" : "Stop"} that copy, and this page goes on by itself within about 20 seconds.</p>
          </>
        )}
        {s.checking && !s.starting && <p className="note" role="status">Looking whether that copy is still running…</p>}
      </div>
    </div>
  );
}
