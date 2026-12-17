#!/bin/bash
# usage: run_mut.sh <name> <file> <python-regex-to-neutralise>
set -u
M=/tmp/claude-0/s/369549116152/scratchpad/agents/rev140/mut
PY=/tmp/claude-0/s/369549116152/scratchpad/wt/pr140/.venv/bin/python
name=$1; file=$2; pat=$3
cp $M/src/vfs/$file $M/$name.bak
$PY - "$M/src/vfs/$file" "$pat" <<'PYEOF'
import re,sys
p,pat=sys.argv[1],sys.argv[2]
s=open(p).read()
n=len(re.findall(pat,s))
s2=re.sub(pat, lambda m: m.group(0).split('await')[0]+'pass  # MUTANT', s, count=1)
assert n>=1, 'pattern not found'
open(p,'w').write(s2)
print('mutated', n)
PYEOF
cd $M && PYTHONPATH=$M/src timeout 900 $PY -m pytest -p no:cacheprovider -n 2 -o addopts="" -q -x \
  tests/storage/database/test_search.py tests/storage/database/test_lexical.py tests/storage/database/test_indexing.py tests/storage/database/test_refresh.py 2>&1 | tail -3
cp $M/$name.bak $M/src/vfs/$file
