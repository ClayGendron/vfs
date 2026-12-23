#!/bin/bash
S=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c
cd /tmp/claude-0/s/369549116152/scratchpad/wt/pr138
for m in "$@"; do
  PYTHONPATH=$S/mut_$m VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15419/vfs timeout 1200 uv run --no-sync pytest tests/storage/database/test_roads.py tests/storage/database/test_grants_read.py tests/storage/database/test_rights.py tests/storage/database/test_ranges.py tests/storage/test_grants.py -n 2 -p no:cacheprovider -q -x > $S/mut_$m.log 2>&1
  echo "$m exit $?" >> $S/mutants.txt
done
echo done >> $S/mutants.txt
