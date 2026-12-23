#!/bin/bash
S=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c
cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138
for g in 0 9 99; do for n in 100 1000 10000 50000; do
  ONLY=grep,ls_h_page,search,ls_h timeout 900 uv run --no-sync python $S/plans.py postgresql+asyncpg://vfs:vfs@127.0.0.1:15418/vfs $n $n $g fresh $S/sc_${g}_${n}.json > $S/sc_${g}_${n}.log 2>&1
done; done
echo done > $S/scale.done
