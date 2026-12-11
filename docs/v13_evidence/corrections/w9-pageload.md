# w9: full page loads (the ~820 ms wait)

S = <scratch>, P = $S/pageload. Worked on an APFS clone of the repository's frontend
($P/frontend); the repository, its frontend/dist, the real data folder, ports 8765/8850 and Strata.app were only read.

## The cause, as measured

The ~820 ms was two things, only one of them in the page.

1. **Real, in the page: about 300 ms. React 19's Suspense reveal throttle on the route's `<Suspense fallback>`.** On a full load every
   route is `lazy()`, so the first render suspends and commits the `Loading` fallback (~30 ms). The page's chunk arrives at ~45 ms,
   but React does not reveal a boundary that has shown its fallback until the fallback has been up for 300 ms
   (FALLBACK_THROTTLE_MS). Page clock, backtest page, files cached (`$P/tools/probe.mjs`): fallback on at 32 ms, chunk in by ~46 ms,
   fallback off and page mounted at 331 ms; only then does the page ask for its data (`/api/lib/results/<id>` 331->343) and the
   lead is in the document at 355 ms.
2. **Not in the page: about 450-500 ms. The measuring tool's polling.** `page.waitForSelector(..., {state: "visible"})` in
   Playwright 1.65 checks at 0, 20, 50, 100, 100 ms and then **every 500 ms** (`retryWithProgressAndBackoff`, backoff
   `[20, 50, 100, 100, 500]` in playwright-core lib/coreBundle.js). Content that appears at ~350 ms is first seen by the check at
   ~770-800 ms. Every "~815-840 ms" figure (trace_load.mjs, perf/browser.mjs, raw.json, raw_final.json) is that grid: before the
   change the same loads measured by the page's own clock show the content at 323-408 ms (table below), and Playwright reported
   796-833 ms for all nine pages alike.
   - "A directly loaded result took 365 ms before tonight and 839 ms now" is the same step of the grid, not a 470 ms wait. browser.mjs
     awaits goto() and then polls from there, so the poll before the 500 ms step lands at ~310-340 ms. Before tonight the result
     page's content was ready just ahead of it; now (347 ms, page clock, files cached) it is just after, and the next look is at
     ~800 ms. I did not build the pre-tonight sources to measure their exact time, so this part is inferred from the polling grid.

**The lead's guess**: half right. The 300 ms throttle on the route `<Suspense>` is real and was the only wait in the page. There
are no lazy parts nested in pages: the only `lazy()` calls are the 29 route pages in main.tsx, and nothing else in src suspends.
So nothing pays the throttle twice. The rest of the 820 ms is Playwright's 500 ms polling step.

## What changed (frontend/src/main.tsx, frontend/src/index.css; nothing outside src)

- `page(load)` replaces `lazy(load)` for the 29 route pages. It is still a `React.lazy` component, but its module is kept once
  loaded, and from then on it is given to React.lazy as a thenable that resolves synchronously (React's lazyInitializer then marks it
  resolved before it reads the status, in both the production and development builds of React 19.3.1), so it never suspends again.
- `S(Page)` renders `<Lazy page={Page}/>`. **Only for the page rendered by the application's first render** (`booting`, cleared by
  an effect in `<Booted/>` after the first commit), while that page's chunk is still loading, Lazy draws the same `<Loading/>` as
  state instead of suspending, and renders the page as soon as the chunk is in. Because no fallback was committed, there is no
  300 ms throttle. If the chunk fails, React.lazy throws the error to the route's errorElement, as before.
  **Every other render** (all navigation inside the running page) is `<Suspense fallback={<Loading/>}><Page/></Suspense>`, as before.
- **The first-data hold, so that no layout jump is added.** The old 300 ms wait used to hide each page's first data arriving.
  Without it, Home was drawn about 40 ms before `/api/data/coverage` answered, and its stored-history sentence then grew by two
  lines and pushed the question box down 53 px: CLS 0.129 on most loads. The lab summary did the same on /discover (0.095). So the
  first page is mounted at once (its queries start, and its autofocus works) but kept transparent and out of the flow behind the
  same Loading line. CSS: `[data-boot-hold] ~ *` = position absolute, opacity 0, pointer-events none. It stays that way until no
  react-query request is in flight, checked in react-query's own notify batch so that the page gets its data in the same render
  that reveals it, or for at most 250 ms. The page stays at the same place in the tree, so it is not mounted again when the hold
  ends. A first attempt hid the page with clip-path, and Chrome still counted those elements as moving; opacity 0 is not counted.
- Why it is safe: what a page shows once loaded is the same component tree with the same data. The Loading fallback still shows
  while a page file is slow (checked). In-page navigation takes the unchanged path (checked). The hold is capped below the old
  wait, so no page is shown later than before.

## Before / after (median of 5; page clock: ms from navigation start to the first frame with the selector visible)

Built with `pnpm exec vite build`: unchanged sources -> $P/dist0, changed -> $P/dist. Served by `strata.cli serve` on a sandbox
with the library (`mk_sandbox.sh pageload --with-library`), 127.0.0.1:8851. Script: $P/tools/measure.mjs. Raw files:
$P/before.json and $P/after.json (every run, plus Playwright's figure and CLS). "Empty cache" = a new browser context for each
load. "Cached" = one context, one warm-up load, then 5 loads.

| address | selector | before, empty | after, empty | before, cached | after, cached | CLS before -> after (cached) |
|---|---|---|---|---|---|---|
| / | [data-testid="home"] | 357 | 99 | 323 | 77 | 0.008 -> 0.000 |
| /library | [data-testid="entry"] | 393 | 137 | 383 | 108 | 0.007 -> 0.000 |
| /r/12c8f11b3093 (backtest) | [data-testid="result-lead"] | 408 | 169 | 347 | 99 | 0 -> 0 |
| /r/6af032d47cd7 (study) | [data-testid="study-answer"] | 403 | 136 | 352 | 86 | 0 -> 0 |
| /discover | [data-testid="dv-summary"] | 369 | 102 | 332 | 53 | 0 (0.095 on 2 of 5) -> 0 |
| /futures | [data-testid="futures-lead"] | 368 | 97 | 333 | 55 | 0 -> 0 |
| /account | [data-testid="account-backtest"] | 386 | 106 | 348 | 58 | 0.013 -> 0 |
| /compare?ids=12c8f11b3093,9c6fe6a95730 | [data-testid="strategy-toggle"] | 403 | 154 | 350 | 76 | 0 -> 0 |
| /c/e1090fb14db3 (conversation) | [data-testid="turn"] | 369 | 116 | 334 | 59 | 0 -> 0 |

CLS on every one of the 90 after-loads: 0.000, both empty and cached (before: up to 0.095 on /discover, 0.015 on /account).

Playwright's waitForSelector, measured on the same loads (cached, before -> after): 796-807 -> 36-112 ms. After the change this
figure can come out *earlier* than the page clock (Home 37 against 77), because Playwright counts an opacity-0 element as visible
during the hold. So use the page clock, not waitForSelector, to time loads. trace_load.mjs and browser.mjs will keep rounding up
to their 500 ms grid whenever content lands after ~300 ms.

Behaviour checks ($P/tools/behave.mjs; $P/behave_before.txt, $P/behave_after.txt):
- Slow file (the backtest page's chunk held back 1200 ms, other files cached): before, Loading 28-48 -> 1246-1263 ms and lead at
  1290-1306 ms; after, Loading 25-37 -> 1283-1289 ms and lead at 1283-1289 ms. The fallback still shows the whole time.
- Failed file (chunk aborted): the same error page and wording before and after ("...Nothing was changed. Reloading the window
  often helps...").
- In-page navigation, library -> click an entry -> lead (page clock, 5 runs): before median 43 ms (31-87), after median 41 ms
  (41-78); the spinner was seen in 0 of 5 runs in both.

## Checks

- `pnpm typecheck` (tsc --noEmit) in $P/frontend: clean.
- Unit tests: the frontend has none (no test runner in package.json, no *.test.* files).
- Browser suite, run the way w8 ran it, with one change: $P/e2e-w9-snap.sh is $S/e2e-w8-snap.sh with frontend/src and the config
  taken from $P/frontend. The backend and the e2e specs come from the repository; the specs are byte-identical to it (checked
  with diff -r). E2E_DIST=$P/dist, E2E_PORT=8871, PW_CHANNEL=chrome, STRATA_NO_DOTENV=1, the repository's venv python, one worker, no
  retries. Whole suite, run `full`, 09:59: **140 passed, 0 failed, 0 skipped**, 3.0 min, EXIT 0, at the first attempt with
  nothing rerun and no test edited. Log $P/e2e-w9-full.log, tree $P/e2e-w9-tree-full.
- Servers: mine on 8851 and the baseline copy on 8872 (sandbox pageload0) have both been stopped. Nothing is listening on 8851,
  8871 or 8872.

## Patch

$P/pageload.patch (frontend/src/main.tsx and frontend/src/index.css only; no file outside src changed). It was made against the
repository at 0851ed5, whose frontend/src matches eab4b7f, the commit the clone was taken from. `patch -p0 --dry-run` on a fresh
`git archive HEAD frontend/src` checks both files cleanly, and the patched tree is identical to $P/frontend/src.
Apply from <repo> with:

    cd <repo> && patch -p0 < <scratch>/pageload/pageload.patch

(patch says "Ignoring potentially dangerous file name /Users/..." for the absolute old names and uses frontend/src/... instead.)
Then rebuild frontend/dist for the installed app to serve it.

## What I did not do

- No change to the data waterfall. A page still asks for its data only after its chunk has arrived (~15-30 ms on this machine).
  Prefetching the first route's data from main.tsx would save that, but it would need per-route knowledge of the queries.
- Did not change trace_load.mjs, perf/browser.mjs or the PROFILE.md figures. They still use waitForSelector and so still report on
  the 500 ms grid. To time loads they should read a page-clock mark (as measure.mjs does).
- Did not build the pre-tonight sources, so the "365 -> 839 ms tonight" part is explained from the polling grid, not measured.
- Did not commit or touch the repository or its frontend/dist.
