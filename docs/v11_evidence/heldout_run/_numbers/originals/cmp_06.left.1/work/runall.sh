#!/bin/bash
D=/private/tmp/claude-501/-Users-prayugsigdel/933fc6e8-8ed8-4560-b611-d85a5d318c01/scratchpad/v11/inbox/23a851d6c7/cmp_06
PY=/Users/prayugsigdel/Coding/strata/backend/.venv/bin/python
run() { n=$1; shift; "$PY" -I "$D/refrun.py" "$D/programs/$n.py" "$@" > "out$n.json" 2> "err$n.txt"; echo "$n exit $?"; }
run 01
run 02
run 03 --start 2022-01-03 --end 2026-11-27
run 04 --start 2020-01-01 --end 2026-11-27
run 05 --start 2016-01-04 --end 2026-11-27
run 06 --start 2016-01-01
run 07 --start 2016-11-28 --end 2026-11-27
run 08 --start 2016-01-04 --end 2026-11-27
run 09 --start 2016-01-04 --end 2026-11-27
run 10
run 11 --start 1993-01-29 --end 2026-11-27
run 12 --start 1993-01-29 --end 2026-11-27
