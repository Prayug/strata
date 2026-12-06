#!/bin/zsh
# Decision D12 of eval/scoring_log.md: the first round of reference calculators is set aside, unopened. Nothing here
# reads a file's content into view: files are copied, compared byte for byte without printing (cmp/diff -q, output
# discarded), and removed.
#   set_aside_first_round.sh check|move <scratch folder>
set -u
[[ $# -eq 2 && -d $2 ]] || { print -u2 "usage: set_aside_first_round.sh check|move <scratch folder>"; exit 1; }
S=${2:A}
EV=${0:A:h:h:h}                    # this script is <evidence>/tools/guard/set_aside_first_round.sh
ROOT=$EV/heldout_run
IN=$S/v11/inbox
D=$EV/heldout_run_first_round
TOP=(a29tmp b03_check.py b03_explore.py b03_explore2.py b03_hand1.py b03_hand1b.py b03_hand1c.py b03_hand2.py b03_hand3.py
     b18 b23gen b_q0c.py b_q46.py b_q84.py b_qcb.py calcB18_common.py calcB36 calcwork chk1.py chk1b.py chk2.py chk4.py
     common_A06.txt common_b09.py dbg1.py dbg2.py ec_check.py explore.py explore2.py gen gen_a24.py)
V11=(calcA21_build work36)
MINE_V11=(inbox report_notes.md)   # of the developer, written in the same hour: they stay
LO=202612051420; HI=202612051435
born() { stat -f %SB -t %Y%m%d%H%M "$1"; }
fail() { print -u2 -- "set_aside: $*"; exit 1; }

[[ ${#TOP} -eq 31 && ${#V11} -eq 2 ]] || fail "the lists do not hold 31 and 2 names"
for n in $TOP; do [[ -e $S/$n ]] || fail "missing at the top: $n"; b=$(born $S/$n); [[ $b -ge $LO && $b -le $HI ]] || fail "not of the window: $n"; done
for n in $V11; do [[ -e $S/v11/$n ]] || fail "missing one level down: $n"; b=$(born $S/v11/$n); [[ $b -ge $LO && $b -le $HI ]] || fail "not of the window: $n"; done
# nothing else at these two levels was made while the calculators ran (14:05 to 14:45), but the developer's two
others=0
for p in $S/*(N) $S/v11/*(N); do
  b=$(born $p); [[ $b -ge 202612051405 && $b -le 202612051445 ]] || continue
  n=${p:t}
  if [[ ${p:h} == $S ]]; then (( ${TOP[(Ie)$n]} )) || { others=$((others+1)); print -- "also of that hour, at the top: $n"; }
  else (( ${V11[(Ie)$n]} || ${MINE_V11[(Ie)$n]} )) || { others=$((others+1)); print -- "also of that hour, one level down: $n"; }; fi
done
[[ $others -eq 0 ]] || fail "$others entries of that hour are in neither list"
for d in $IN/calcA $IN/calcB $ROOT/_numbers/calc_A $ROOT/_numbers/calc_B; do [[ -d $d ]] || fail "not there: ${d:t}"; done
for f in $ROOT/_numbers/inbox_calc_A.json $ROOT/_numbers/inbox_calc_B.json; do [[ -f $f ]] || fail "not there: ${f:t}"; done
print -- "check: 31 + 2 leftovers of the window, the two inbox folders (calcA: $(find $IN/calcA -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ') batch folders, calcB: $(find $IN/calcB -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ')), and the four entries of _numbers are there"
[[ ${1:-check} == move ]] || exit 0

[[ -e $D ]] && fail "the set-aside folder exists already"
mkdir -p $D/scratch_top $D/scratch_v11 $D/numbers || fail "cannot make the set-aside folder"
copy_then_remove() {  # src dst : copy, compare without printing, remove the source
  cp -pR "$1" "$2" || fail "copy failed: ${1:t}"
  if [[ -d $1 ]]; then diff -rq "$1" "$2" >/dev/null 2>&1 || fail "the copy differs: ${1:t}"
  else cmp -s "$1" "$2" || fail "the copy differs: ${1:t}"; fi
  rm -rf "$1" || fail "cannot remove: ${1:t}"
}
for n in $TOP; do copy_then_remove $S/$n $D/scratch_top/$n; done
for n in $V11; do copy_then_remove $S/v11/$n $D/scratch_v11/$n; done
copy_then_remove $IN/calcA $D/inbox_calcA
copy_then_remove $IN/calcB $D/inbox_calcB
for n in calc_A calc_B inbox_calc_A.json inbox_calc_B.json; do mv $ROOT/_numbers/$n $D/numbers/$n || fail "cannot move $n"; done
mkdir $ROOT/_numbers/calc_A $ROOT/_numbers/calc_B
cat > $D/README.md <<'TXT'
# The first round of reference calculators, set aside (decision D12 of the scoring log)

Set aside unread on 2026-12-05, before anything of it was reconciled or used: the two sides' calculators of that round
had been told of one shared scratch folder and left working files in it, so the two sides had not been kept apart by
construction. Both sides were calculated again by fresh agents; nothing in this folder entered the reference set.

- `inbox_calcA/`, `inbox_calcB/`: the calculators' folders of that round, as they were left.
- `numbers/`: what had been collected from the two trial batches, and the two records of the folders.
- `scratch_top/` (31 entries), `scratch_v11/` (2 entries): the working files left in the shared scratch folder.

It holds sealed questions and work on them: not opened before the tally.
TXT
print -- "moved: $(find $D/scratch_top -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ') + $(find $D/scratch_v11 -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ') leftovers, calcA $(find $D/inbox_calcA -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ') and calcB $(find $D/inbox_calcB -mindepth 1 -maxdepth 1 -type d | wc -l | tr -d ' ') batch folders, $(find $D/numbers -mindepth 1 -maxdepth 1 | wc -l | tr -d ' ') entries of _numbers; files in all: $(find $D -type f | wc -l | tr -d ' ')"
chmod 000 $D
print -- "closed: $(stat -f %Sp $D)"
