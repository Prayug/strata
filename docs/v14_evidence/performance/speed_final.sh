#!/bin/bash
# V13 and the merged V14 (wt/run) on the same stores that never change, one after the other, never at once. Quiet Mac only.
S=SCRATCH; D=$S/understand/speed/data; cd $S/understand/speed
ln -sfn $S/wt/run/backend v14
say() { echo "$(date +%H:%M:%S) $*"; }
say "revision $(git -C $S/wt/run rev-parse --short HEAD), load $(sysctl -n vm.loadavg)"
for i in 1 2 3; do for t in v13 v14; do say "$t s280 one $(bash env.sh $D/s280 $t run_one.py pool 2>&1 | tail -1)"; done; done
for i in 1 2 3; do for t in v13 v14; do say "$t s713 one $(bash env.sh $D/s713 $t run_one.py pool 2>&1 | tail -1)"; done; done
for i in 1 2 3; do for t in v13 v14; do say "$t s280 mixed $(bash env.sh $D/s280 $t run_batch.py mixed 2 2>&1 | tail -1)"; done; done
for t in v13 v14; do say "$t s280 costs $(bash env.sh $D/s280 $t run_batch.py costs 2 2>&1 | tail -1)"; done
for i in 1 2 3; do for t in v13 v14; do say "$t five $(bash env.sh $S/tmp_five/data $t five_time.py $S/plans/five.json 2>&1 | tail -1)"; done; done
say "v13 s280 v13grid20 $(bash env.sh $D/s280 v13 run_batch.py v13grid20 2 2>&1 | tail -1)"
say "v14 s280 grid100 $(bash env.sh $D/s280 v14 run_batch.py grid100 2 2>&1 | tail -1)"
say "v14 s713 grid100 $(bash env.sh $D/s713 v14 run_batch.py grid100 2 2>&1 | tail -1)"
say done
