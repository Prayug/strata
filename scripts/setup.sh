#!/usr/bin/env bash
# One-shot local install: Python venv + backend, frontend deps, database, and free REAL
# market data (daily + recent intraday bars for SPY/QQQ/IWM and VIX - a few MB, no account).
# Skip the download with:  STRATA_SKIP_FETCH=1 scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || cp .env.example .env
if [ -e backend/.venv ] && ! backend/.venv/bin/python -c 'pass' >/dev/null 2>&1; then
  aside="backend/.venv-not-working-$(date +%Y%m%d-%H%M%S)"
  mv backend/.venv "$aside"; echo "The Python environment did not run any more: it was put aside as $aside, and a new one is made."
fi
if command -v uv >/dev/null 2>&1; then
  uv venv --allow-existing -p 3.12 backend/.venv
  uv pip install -p backend/.venv/bin/python -e 'backend[dev,mcp,ml]'   # mcp: Claude Code's research tools; ml: the models
else
  python3 -m venv backend/.venv
  backend/.venv/bin/pip install -e 'backend[dev,mcp,ml]'
fi
if command -v pnpm >/dev/null 2>&1; then (cd frontend && pnpm install); else (cd frontend && npm install); fi
if [ "${STRATA_SKIP_FETCH:-0}" = "1" ]; then
  backend/.venv/bin/strata init
else
  backend/.venv/bin/strata init --fetch || echo "Could not download market data (offline?). Run 'strata fetch' later, or use Data, Get more in the app."
fi
echo
echo "Setup complete. Start everything with:  scripts/dev.sh"
echo "Optional: real SPY end-of-day option chains (free, ~350 MB):  backend/.venv/bin/strata fetch SPY --options"
