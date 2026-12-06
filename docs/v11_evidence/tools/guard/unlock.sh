#!/bin/zsh
# Put back the modes lock.sh took away (<scratch>/v11/guard/lock_state.txt holds them).   unlock.sh <scratch folder>
[[ $# -eq 1 && -d $1 ]] || { print -u2 "usage: unlock.sh <scratch folder>"; exit 1; }
S=${1:A}; G=$S/v11/guard; STATE=$G/lock_state.txt
chmod u+rwx $S $S/v11 $G 2>/dev/null
[[ -s $STATE ]] || { print -r -- "unlock: nothing was locked"; exit 0; }
n=0; bad=0
while IFS= read -r line; do
  m=${line%% *}; p=${line#* }
  if [[ -e $p ]] && chmod $m $p; then n=$((n+1)); else bad=$((bad+1)); fi
done < $STATE
if (( bad == 0 )); then mv -f $STATE $STATE.last; else print -u2 "unlock: $bad entries could not be put back (the record is kept)"; fi
print -r -- "unlocked: $n entries put back"
(( bad == 0 ))
