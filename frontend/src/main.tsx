import "./index.css";
import "./pages/v8/v8.css";
import "./pages/v12/v12.css";
import "./app/app.css";
import "./app/controls.css";
import { QueryClientProvider, notifyManager } from "@tanstack/react-query";
import { type ComponentType, StrictMode, Suspense, lazy, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { NotFound, PageError } from "@/components/NotFound";
import { createBrowserRouter, Navigate, RouterProvider } from "react-router-dom";
import { Toaster } from "sonner";
import { Loading } from "@/components/common";
import { Frame } from "@/app/Frame";
import { placeToRestore } from "@/app/place";
import { TooltipProvider } from "@/components/ui";
import { queryClient } from "@/lib/api";

const Tools = page(() => import("@/app/ToolsPage"));
const Lab = page(() => import("@/pages/lab/Lab"));
const Home = page(() => import("@/app/Home"));
const Library = page(() => import("@/app/library/Library"));
const Result = page(() => import("@/app/result/ResultPage"));
const Conversation = page(() => import("@/app/conversation/Conversation"));
const Investigation = page(() => import("@/pages/v12/Investigation"));
const Check = page(() => import("@/app/recheck/CheckPage"));
const Compare = page(() => import("@/app/compare/ComparePage"));
// V13: what the research lab tried, futures on the stored sample, and a strategy's trades checked against account rules
const Discover = page(() => import("@/app/lab/LabPage"));
const Futures = page(() => import("@/app/futures/FuturesPage"));
const Account = page(() => import("@/app/account/AccountPage"));
const Notebook = page(() => import("@/pages/v8/NotebookPage"));
const Explorer = page(() => import("@/pages/Explorer"));
const Settings = page(() => import("@/app/settings/SettingsPage"));
const Practice = page(() => import("@/app/practice/StartPage"));
const PracticeSet = page(() => import("@/app/practice/RoundPage"));
const Status = page(() => import("@/app/settings/Status"));
const Builder = page(() => import("@/pages/builder/Builder"));
const Results = page(() => import("@/pages/results/Results"));
const Replay = page(() => import("@/pages/Replay"));
const Optimize = page(() => import("@/pages/Optimize"));
const Portfolio = page(() => import("@/pages/Portfolio"));
const Strategies = page(() => import("@/pages/Strategies"));
const DataPage = page(() => import("@/app/data/DataPage"));
const Sensitivity = page(() => import("@/pages/research/Sensitivity"));
const Encyclopedia = page(() => import("@/pages/research/Encyclopedia"));
const Patterns = page(() => import("@/pages/explore/Patterns"));
const Findings = page(() => import("@/pages/explore/Findings"));
const MlLab = page(() => import("@/pages/explore/MlLab"));
const Ide = page(() => import("@/pages/build/Ide"));
const Forward = page(() => import("@/pages/validate/Forward"));
const Registry = page(() => import("@/pages/validate/Registry"));

/* A page's code is loaded when the page is first opened (React.lazy). On the first load of the application this cost
   about 300 ms more than the file did: the route's <Suspense> showed its "Loading" fallback while the file arrived (some
   15 ms later), and React 19 holds back revealing a boundary's content until its fallback has been on screen for 300 ms
   (measured: fallback committed at ~30 ms, the page's file in at ~45 ms, the page shown at ~330 ms, its data asked for only
   then). So the page the address opens is not suspended on: until its file arrives the same "Loading" line is drawn by
   state, and the page is drawn the moment it is there; its module, once loaded, is handed to React.lazy synchronously, so
   it never suspends after that. Every later navigation inside the running page goes through <Suspense> exactly as before. */
type Page = ComponentType & { load: () => Promise<unknown>; loaded: () => boolean };
function page(load: () => Promise<{ default: ComponentType }>): Page {
  let mod: { default: ComponentType } | undefined;
  let pending: Promise<{ default: ComponentType }> | undefined;
  const start = () => (pending ??= load().then((m) => (mod = m), (e) => { pending = undefined; throw e; }));
  // an already loaded module is given as a thenable that answers at once: React.lazy then resolves it without suspending
  const C = lazy(() => (mod ? ({ then: (ok: (m: { default: ComponentType }) => void) => ok(mod!) } as unknown as Promise<{ default: ComponentType }>) : start()));
  return Object.assign(C as unknown as ComponentType, { load: start, loaded: () => !!mod });
}
// true until the application's first render is on screen: only a page rendered then is waited for by state
let booting = true;
function Booted() {
  useEffect(() => { booting = false; }, []);
  return null;
}
/* That page is then laid out at once but kept out of sight, behind the same "Loading" line, until the data it asked for
   on its first render has arrived (no request of the application in flight), for at most HOLD_MS: the old 300 ms wait
   used to cover that data, and without the hold a page whose first data comes a few ms after it (Home's stored history,
   the lab's summary) would be drawn once without it and then jump. A page that keeps asking (or a slow engine) is shown
   at HOLD_MS, no later than before. Hidden by index.css ([data-boot-hold] ~ *): out of the flow, transparent, not
   clickable, still focusable (Home's question box keeps its autofocus). */
const HOLD_MS = 250;
function Lazy({ page: P }: { page: Page }) {
  const [ready, setReady] = useState(() => {
    if (P.loaded() || !booting) return true;
    void P.load().catch(() => undefined);   // a failed load is thrown again by React.lazy below, to the route's error page
    return false;
  });
  const [held, setHeld] = useState(() => !ready);
  useEffect(() => {
    if (ready) return;
    let live = true;
    const done = () => { if (live) setReady(true); };
    P.load().then(done, done);
    return () => { live = false; };
  }, [P, ready]);
  useEffect(() => {
    // runs after the page's own effects, so the queries it started on mounting are already counted as fetching
    if (!ready || !held) return;
    const release = () => setHeld(false);
    const check = () => { if (queryClient.isFetching() === 0) release(); };
    // the cache tells its listeners before the pages' own queries pass the data on (react-query schedules that): looked at
    // in the same scheduled batch, after them, so that the page is given its data in the same render that shows it
    let live = true;
    const unsubscribe = queryClient.getQueryCache().subscribe(() => notifyManager.schedule(() => { if (live) check(); }));
    const timer = setTimeout(release, HOLD_MS);
    check();
    return () => { live = false; unsubscribe(); clearTimeout(timer); };
  }, [ready, held]);
  if (!ready) return <Loading />;
  // the page keeps its place in the tree when the hold ends (it is not mounted again); only the line before it goes
  return (
    <>
      {held && <div data-boot-hold=""><Loading /></div>}
      <Suspense fallback={<Loading />}><P /></Suspense>
    </>
  );
}
const S = (P: Page) => <Lazy page={P} />;

// Strata opens where it was left. The address is changed before the router reads it, so that no page is drawn and left again
const left = placeToRestore(location.pathname + location.search);
if (left) history.replaceState(null, "", left);

// a page that fails is replaced inside the frame (the inner errorElement): the sidebar stays, and with it every other page
const router = createBrowserRouter([
  {
    path: "/",
    element: <Frame />,
    errorElement: <PageError alone />,
    children: [{ errorElement: <PageError />, children: [
      { index: true, element: S(Home) },
      { path: "library", element: S(Library) },
      { path: "r/:id", element: S(Result) },
      { path: "c/:sid", element: S(Conversation) },
      { path: "i/:gid", element: S(Investigation) },
      { path: "compare", element: S(Compare) },
      { path: "check", element: S(Check) },
      { path: "discover", element: S(Discover) },
      { path: "futures", element: S(Futures) },
      { path: "account", element: S(Account) },
      { path: "practice", element: S(Practice) },
      { path: "practice/:id", element: S(PracticeSet) },
      { path: "practice/:id/:n", element: S(PracticeSet) },
      { path: "ask/:sid", element: S(Notebook) },
      { path: "lab", element: S(Lab) },
      { path: "lab/:sid", element: S(Lab) },
      { path: "explore", element: S(Explorer) },
      { path: "settings", element: S(Settings) },
      { path: "builder", element: S(Builder) },
      { path: "results", element: S(Results) },
      { path: "results/:id", element: S(Results) },
      { path: "replay", element: S(Replay) },
      { path: "replay/:id/:tid", element: S(Replay) },
      { path: "optimize", element: S(Optimize) },
      { path: "optimize/:id", element: S(Optimize) },
      { path: "research", element: <Navigate to="/explore" replace /> },
      { path: "portfolio", element: S(Portfolio) },
      { path: "portfolio/:id", element: S(Portfolio) },
      { path: "strategies", element: S(Strategies) },
      { path: "data", element: S(DataPage) },
      { path: "sensitivity", element: S(Sensitivity) },
      { path: "encyclopedia", element: S(Encyclopedia) },
      { path: "encyclopedia/:id", element: S(Encyclopedia) },
      { path: "patterns", element: S(Patterns) },
      { path: "findings", element: S(Findings) },
      { path: "ml", element: S(MlLab) },
      { path: "ml/:id", element: S(MlLab) },
      { path: "ide", element: S(Ide) },
      { path: "forward", element: S(Forward) },
      { path: "forward/:id", element: S(Forward) },
      { path: "registry", element: S(Registry) },
      { path: "status", element: S(Status) },
      { path: "tools", element: S(Tools) },
      { path: "*", element: <NotFound /> },
    ] }],
  },
]);

// the Mac application uses it to open a page without reloading the one on screen; a path that is taken is said to be
// taken (the event is cancelled), so that the sender loads the address itself only when this page did not move. Only a
// plain path of this site is taken: a browser reads "/\example.com" as "//example.com", and a control character (a tab or a
// line break) is dropped from an address before it is read, so either could turn a path into another site's address
const NOT_PLAIN = /[\\\u0000-\u001f\u007f]/;
window.addEventListener("strata:navigate", (e) => {
  const to = (e as CustomEvent).detail;
  if (typeof to === "string" && to.startsWith("/") && !to.startsWith("//") && !NOT_PLAIN.test(to)) {
    e.preventDefault();
    router.navigate(to);
  }
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={250}>
        <RouterProvider router={router} />
        <Booted />
        <Toaster theme="dark" position="bottom-right" toastOptions={{ style: { background: "var(--ink-3)", border: "1px solid var(--rule-2)", color: "var(--paper)", fontSize: 13, borderRadius: 3 } }} />
      </TooltipProvider>
    </QueryClientProvider>
  </StrictMode>,
);
