#!/bin/bash
S=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c
port=$1
cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138
for total in 1000 100000 1000000; do
  caller=$([ $total = 1000 ] && echo 500 || echo 10000)
  for st in none fresh stale; do
    ONLY=grep,glob,ls_h,ls_h_page,ls_root,search timeout 900 uv run --no-sync python $S/plans.py postgresql+asyncpg://vfs:vfs@127.0.0.1:$port/vfs $total $caller 3 $st $S/m_${port}_${total}_${st}.json > $S/m_${port}_${total}_${st}.log 2>&1
  done
done
echo done > $S/matrix_$port.done
