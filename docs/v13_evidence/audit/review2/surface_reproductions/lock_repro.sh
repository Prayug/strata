#!/bin/bash
# Synthetic: a scratch git repository stands in for the owner's checkout. A `git commit` waiting on its editor leaves
# .git/index.lock in place with no file descriptor open on it; desktop._clear_stale_index_lock then removes it.
set -e
R=<scratch>/review2/surface/scratchrepo
rm -rf $R; mkdir -p $R; cd $R; git init -q; git config user.email t@t; git config user.name t
echo a > f; git add f; git commit -qm one
echo b >> f; git add f
(GIT_EDITOR="sleep 25; echo msg >" git commit > commit.out 2>&1; echo "commit exit $?" >> commit.out) &
sleep 12
ls -la .git/index.lock && echo "lsof: [$(/usr/sbin/lsof -t -- .git/index.lock)]"
cd <scratch>/code_c2/backend
PYTHONPATH=. <repo>/backend/.venv/bin/python -c "
from pathlib import Path
import strata.desktop as d
d._repo = lambda: Path('$R')
print('clear:', d._clear_stale_index_lock())
"
wait
cat $R/commit.out; cd $R; git log --oneline | head; git status --short
