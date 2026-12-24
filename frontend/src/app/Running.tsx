import { stopWork, useWork } from "./work";

/** What is being calculated for this page right now, with its Stop. */
export function Running() {
  const w = (useWork().data?.active ?? []).find((x) => x.by === "page");
  return (
    <p className="ready-run" role="status" data-testid="ready-running">
      <i className="pulse" aria-hidden />
      {w ? <>{w.total > 1 ? `${w.done} of ${w.total} done. ` : ""}{w.now || "Calculating"}</> : "Starting…"}
      {w && <button className="lnk" onClick={() => void stopWork(w.id)} disabled={!w.can_stop}>Stop</button>}
    </p>
  );
}
