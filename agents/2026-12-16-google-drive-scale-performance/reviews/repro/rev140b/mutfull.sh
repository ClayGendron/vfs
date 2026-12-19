#!/bin/bash
# usage: mutrun.sh <name> <relative file under src/vfs> <old> <new>   (literal replace, first occurrence)
set -u
M=/tmp/claude-0/s/364334608314/scratchpad/review140/mut
PY=/tmp/claude-0/s/364334608314/scratchpad/wt/pr140/.venv/bin/python
name=$1; file=$2; old=$3; new=$4
cp $M/src/vfs/$file $M/$name.bak
$PY - "$M/src/vfs/$file" "$old" "$new" <<'PYEOF'
import sys
p,old,new=sys.argv[1:4]
s=open(p).read()
assert s.count(old)>=1, 'pattern not found'
open(p,'w').write(s.replace(old,new,1))
PYEOF
cd $M && VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15418/vfs PYTHONPATH=$M/src timeout 2400 $PY -m pytest -p no:cacheprovider -n 2 -o addopts="" -q \
  tests/storage/database/test_search.py tests/storage/database/test_lexical.py tests/storage/database/test_grants_read.py tests/storage/test_conformance.py \
  tests/storage/database/test_indexing.py tests/storage/database/test_refresh.py tests/storage/database/test_trash.py 2>&1 | grep -E "passed|failed" | tail -1
cp $M/$name.bak $M/src/vfs/$file
cmp -s $M/src/vfs/$file /tmp/claude-0/s/364334608314/scratchpad/wt/pr140/src/vfs/$file && echo "$name restored"
