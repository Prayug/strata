/* What an address that is not a page shows (and what a page that fails to load shows), inside Strata's own frame, instead of
   the router's developer screen ("Unexpected Application Error! 404 ... Hey developer"). */
import { useEffect, useState } from "react";
import { isRouteErrorResponse, Link, useLocation, useRouteError } from "react-router-dom";

/** A page's own file could not be read: Strata was updated under an open window, or the engine is away. */
const FILE_GONE = /dynamically imported module|importing a module script failed|error loading .* module|load failed/i;
const RELOADED = "strata.reloaded-for";

export function NotFound() {
  const loc = useLocation();
  return (
    <div className="v8 v12 v12-page" data-testid="not-found">
      <div className="v12-narrow">
        <h1 className="display">There is no page here.</h1>
        <p className="lede mt-4">Strata has no page at <code>{loc.pathname}</code>. Nothing was changed.</p>
        <p className="mt-6"><Link className="link" to="/">Ask a question</Link> · <Link className="link" to="/library">Library</Link></p>
      </div>
    </div>
  );
}

/** An address that names something Strata does not hold (any more): what is missing, and where everything that is saved can be found. */
export function NoSuch({ what }: { what: string }) {
  return (
    <div className="v8 v12 v12-page" data-testid="no-such">
      <div className="v12-narrow">
        <h1 className="display">There is no {what} at this address.</h1>
        <p className="lede mt-4">It may have been deleted, or made on another Mac. Everything saved here is in the Library.</p>
        <p className="mt-6"><Link className="link" to="/library">Open the Library</Link></p>
      </div>
    </div>
  );
}
/** A request that failed because the thing it asked for is not there, not because something went wrong. */
export const missing = (error: unknown): boolean => (error as { status?: number } | null)?.status === 404;

/** A page that threw: what happened in words, and what to do. A page whose file is gone (an update under an open window) is
    loaded again by itself, once. `alone`: the frame itself failed, so there is no sidebar beside this. */
export function PageError({ alone }: { alone?: boolean }) {
  const err = useRouteError();
  const at = useLocation().pathname;
  const msg = err instanceof Error ? err.message : isRouteErrorResponse(err) ? `${err.status} ${err.statusText}` : String(err);
  const gone = FILE_GONE.test(msg);
  const [again] = useState(() => gone && sessionStorage.getItem(RELOADED) !== at);
  useEffect(() => { if (again) { sessionStorage.setItem(RELOADED, at); location.reload(); } }, [again, at]);
  if (isRouteErrorResponse(err) && err.status === 404) return <NotFound />;
  if (again) return <div className="v8 v12 v12-page" data-testid="page-again"><div className="v12-narrow"><p className="lede">Loading this page again…</p></div></div>;
  return (
    <div className="v8 v12 v12-page" data-testid="page-error">
      <div className="v12-narrow">
        <h1 className="display">This page could not be shown.</h1>
        <p className="lede mt-4">{gone ? "Its file could not be read. If Strata was just updated, choose Strata, Restart Strata in the menu bar." : "Something on it failed. Nothing you saved was changed."}</p>
        <p className="mt-6"><button className="btn2" onClick={() => location.reload()} data-testid="page-reload">Load it again</button>{alone && <> <a className="lnk" href="/">Go to Ask</a></>}</p>
        <details className="more mt-6"><summary>What went wrong</summary><p>{msg}</p></details>
      </div>
    </div>
  );
}
