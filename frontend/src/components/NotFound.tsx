/* What an address that is not a page shows (and what a page that fails to load shows), inside Strata's own frame, instead of
   the router's developer screen ("Unexpected Application Error! 404 ... Hey developer"). */
import { isRouteErrorResponse, Link, useLocation, useRouteError } from "react-router-dom";

export function NotFound() {
  const loc = useLocation();
  return (
    <div className="v8 v12 v12-page" data-testid="not-found">
      <div className="v12-narrow">
        <h1 className="display">There is no page here.</h1>
        <p className="lede mt-4">Strata has no page at <code>{loc.pathname}</code>. Nothing was changed.</p>
        <p className="mt-6"><Link className="link" to="/">Ask a question</Link> · <Link className="link" to="/library">Library</Link> · <Link className="link" to="/data">Data</Link></p>
      </div>
    </div>
  );
}

/** A page that threw while loading: say so in words, with the message, and a way back. */
export function PageError() {
  const err = useRouteError();
  if (isRouteErrorResponse(err) && err.status === 404) return <NotFound />;
  const msg = err instanceof Error ? err.message : isRouteErrorResponse(err) ? `${err.status} ${err.statusText}` : String(err);
  return (
    <div className="v8 v12 v12-page" data-testid="page-error">
      <div className="v12-narrow">
        <h1 className="display">This page could not be shown.</h1>
        <p className="lede mt-4">It stopped with: {msg}. Nothing was changed. Reloading the window often helps; if it does not, the page is broken in this copy of Strata.</p>
        <p className="mt-6"><a className="link" href="/">Back to the first page</a></p>
      </div>
    </div>
  );
}
