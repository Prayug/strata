#!/bin/sh
# The research tools for an AI assistant (`strata mcp`, `strata plan`, `python -m strata.mcp_server`,
# `python -m strata.plan`) speak to their client on standard output and standard input, read the data
# folder that is mounted, and use no network. For them this script does nothing at all: no database
# is prepared, nothing is downloaded and nothing is printed, because a single line on standard output
# before the server's first message would break the client's connection.
#
# V11, after the evaluation: the command is recognised by its words, not by text anywhere in it. The
# program may be named by a full path (/usr/local/bin/strata, /usr/local/bin/python3.12); Python's
# options may come before -m, and the module may be joined to it (-mstrata.mcp_server); and
# `python -m strata.cli mcp|plan` is the same program as `strata mcp|plan`. A command run through
# a shell (`sh -c "strata mcp"`) is not looked into, and an argument of another command that merely
# contains "-m strata.plan" does not count.
#
# V11, after the evaluation: Python's short options are read as Python reads them, also when several
# are written together (-Bm strata.plan, -um strata.mcp_server, -Bmstrata.plan). In a group, the first
# of c, m, W and X decides: after c the rest is code, so the command is not a tool; after W or X the
# rest of the group, or else the next word, is its value; after m the rest of the group, or else the
# next word, is the module. The long option --check-hash-based-pycs takes the next word as its value.
strata_tool() {
  case "${1##*/}" in
    strata) case "${2-}" in mcp|plan) return 0 ;; esac; return 1 ;;
    python|python3|python3.[0-9]*) shift ;;
    *) return 1 ;;
  esac
  # Python's own options, up to -m and its module; anything else (a script, -c, -, --) is not a tool
  strata_mod=
  while [ $# -gt 0 ]; do
    case "$1" in
      -|--) return 1 ;;
      --check-hash-based-pycs) [ $# -ge 2 ] || return 1; shift ;;
      --*) ;;
      -?*)
        # a group of short options: the letters before the first of c, m, W, X take no value
        strata_opts=${1#-}
        strata_pre=${strata_opts%%[cmWX]*}
        if [ "$strata_pre" != "$strata_opts" ]; then
          strata_rest=${strata_opts#"$strata_pre"}
          strata_val=${strata_rest#?}
          case "$strata_rest" in
            c*) return 1 ;;
            m*)
              if [ -n "$strata_val" ]; then strata_mod=$strata_val; shift
              else [ $# -ge 2 ] || return 1; strata_mod=$2; shift 2
              fi
              break ;;
            *) if [ -z "$strata_val" ]; then [ $# -ge 2 ] || return 1; shift; fi ;;
          esac
        fi ;;
      *) return 1 ;;
    esac
    shift
  done
  case "$strata_mod" in
    strata.mcp_server|strata.plan) return 0 ;;
    strata.cli) case "${1-}" in mcp|plan) return 0 ;; esac ;;
  esac
  return 1
}
if strata_tool "$@"; then
  exec "$@"
fi

# Create the SQLite schema. Market data is never invented: on first start the container
# downloads free real daily/intraday history (a few MB) unless STRATA_SKIP_FETCH=1.
#
# Exit code 3 from `strata init` means another copy of Strata (the app running directly on
# the computer) holds this data directory. A database cannot be shared across the container
# boundary, so nothing is initialised or downloaded and the server starts on standby: it
# explains this in the browser and takes over by itself once the other copy has stopped.
#
# Whatever the preparation prints goes to standard error, as this script's own messages do, so the
# script never puts a line on standard output before the program it starts. A research tool started
# in a form that is not recognised above (through a shell, for instance) is then prepared first,
# which it does not need, but its client's connection is not broken by a line of the preparation.
rc=0
if [ "${STRATA_SKIP_FETCH:-0}" = "1" ]; then
  strata init >&2 || rc=$?
else
  strata init --fetch >&2 || rc=$?
fi
if [ "$rc" = "3" ]; then
  echo "[strata] another copy of Strata holds this data directory: starting on standby" >&2
elif [ "$rc" != "0" ]; then
  if [ "${STRATA_SKIP_FETCH:-0}" = "1" ]; then
    echo "[strata] the database could not be prepared (exit $rc)" >&2
    exit "$rc"
  fi
  echo "[strata] market data download failed; use Data > Get free data in the app" >&2
fi
exec "$@"
