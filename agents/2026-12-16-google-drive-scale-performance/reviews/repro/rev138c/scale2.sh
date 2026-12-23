#!/bin/bash
S=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c
for cfg in "0 10000" "99 50000" "0 50000"; do set -- $cfg
  cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138; VACUUM=1 ONLY=grep,search,ls_h_page timeout 900 uv run --no-sync python $S/plans.py postgresql+asyncpg://vfs:vfs@127.0.0.1:15418/vfs $2 $2 $1 fresh $S/sv_h_$1_$2.json > $S/sv_h_$1_$2.log 2>&1
  cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr137; BASE=1 CAPTURE=all VACUUM=1 ONLY=grep,search,ls_h_page timeout 900 uv run --no-sync python $S/plans.py postgresql+asyncpg://vfs:vfs@127.0.0.1:15418/vfs $2 $2 $1 fresh $S/sv_b_$1_$2.json > $S/sv_b_$1_$2.log 2>&1
done; echo done > $S/scale2.done
