#!/bin/zsh
# Close, while agents of the scoring run, everything in the session's scratch folder but the agents' own folders, and
# the sealed folders of the repository (decision D12 of eval/scoring_log.md, condition 2). The harness tells every
# agent of a session of one and the same scratch folder; the first round of calculators left working files in it.
#
#   lock.sh <scratch folder> [<inbox root> ...]        each root lies under <scratch folder>/v11/inbox
#
# - the scratch folder, <scratch>/v11, <scratch>/v11/inbox, each root given and every folder between the inbox and a
#   root: no listing, no writing. A path known in full is still walked, so an agent reaches its own folder (it is told
#   that path and no other) and nothing beside or above it;
# - every other folder at those levels (beside a root, not inside one): closed altogether; every file lying directly
#   at those levels (not inside a root): neither read nor written;
# - in the repository: the run folder, the folder of the sealed questions and the folder of the audit's records:
#   closed altogether.
# The modes are written first to <scratch>/v11/guard/lock_state.txt (itself in a folder that is then closed);
# unlock.sh puts them back. While the lock is on no tool can run on the run folder: lock, run the agents, unlock,
# audit, collect. It keeps out an accident, not an agent set on getting in (agents run as the same user): what the
# agents named is audited afterwards in any case.
set -u
[[ $# -ge 1 && -d $1 ]] || { print -u2 "usage: lock.sh <scratch folder> [<inbox root> ...]"; exit 1; }
S=${1:A}; shift
EV=${0:A:h:h:h}                    # this script is <evidence>/tools/guard/lock.sh
IN=$S/v11/inbox; G=$S/v11/guard; STATE=$G/lock_state.txt
[[ -d $IN && -d $G ]] || { print -u2 "lock: that folder holds no v11/inbox and v11/guard"; exit 1; }
[[ -e $STATE ]] && { print -u2 "lock: already locked (unlock first)"; exit 1; }
typeset -a way roots full files links
way=("$S" "$S/v11" "$IN"); roots=()
for d in "$@"; do
  d=${d:A}
  [[ -d $d && $d == $IN/* ]] || { print -u2 "lock: not a folder under the inbox: $d"; exit 1; }
  p=$IN
  for seg in ${(s:/:)${d#$IN/}}; do p=$p/$seg; (( ${way[(Ie)$p]} )) || way+=("$p"); done
  roots+=("$d")
done
for r in $roots; do for q in $way; do
  [[ $q == $r/* ]] && { print -u2 "lock: one root lies inside another"; exit 1; }
done; done
full=(); files=(); links=()
for q in $way; do
  (( ${roots[(Ie)$q]} )) && continue          # inside a root lie the agents' own folders
  for p in $q/*(ND/); do (( ${way[(Ie)$p]} )) || full+=("$p"); done
  files+=($q/*(ND.)); links+=($q/*(ND@))
done
for p in $EV/heldout_run $EV/eval/heldout $EV/eval/agents; do [[ -d $p ]] && full+=("$p"); done
(( ${#links} )) && { print -u2 "lock: ${#links} links lie at the levels to be closed (remove them first)"; exit 1; }
for p in $way $full $files; do [[ $p == *$'\n'* ]] && { print -u2 "lock: a name holds a line break"; exit 1; }; done
stat -f '%Lp %N' -- $way $full $files > $STATE.new || { print -u2 "lock: cannot record the modes"; rm -f $STATE.new; exit 1; }
[[ $(wc -l < $STATE.new) -eq $(( ${#way} + ${#full} + ${#files} )) ]] || { print -u2 "lock: the record is not complete"; rm -f $STATE.new; exit 1; }
mv $STATE.new $STATE
(( ${#files} )) && chmod u-rw $files
for p in $full; do chmod u-rwx $p; done
for p in ${(Oa)way}; do chmod u-rw $p; done      # deepest first
print -r -- "locked: ${#way} folders closed for listing and writing (${#roots} of them roots), ${#full} folders altogether, ${#files} files"
