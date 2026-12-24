import { useState } from "react";
import { plural } from "@/pages/v12/format";
import { usePracticeActions } from "./api";

/** The way out of a set that will not be finished: asked once more, because its open days then stay undecided. */
export function EndSet({ id, decided, count, onEnd }: { id: string; decided: number; count: number; onEnd?: () => void }) {
  const [sure, ask] = useState(false), { stop } = usePracticeActions(id);
  if (stop.isError) return <span className="note warn" role="alert">{(stop.error as Error).message}</span>;
  const left = count - decided, hidden = !decided ? `All ${count} days stay hidden` : left === 1 ? "The other day stays hidden" : `The other ${left} days stay hidden`;
  if (!sure) return <button className="lnk quiet" onClick={() => ask(true)} data-testid="practice-end">End it early</button>;
  return (
    <span className="prac-stop" role="group" aria-label="End this set early" data-testid="practice-end-ask">
      <span>{decided ? `Your ${plural(decided, "decision")} ${decided === 1 ? "stays" : "stay"}. ` : ""}{hidden}; {left === 1 ? "it can come again if you have not looked at it yet" : "those you have not looked at yet can come again"}.</span>
      <button className="btn2" disabled={stop.isPending} onClick={() => { void stop.mutateAsync().then(onEnd, () => { /* said in place of the button */ }); }} data-testid="practice-end-yes">End the set</button>
      <button className="lnk quiet" onClick={() => ask(false)}>Keep it</button>
    </span>
  );
}
