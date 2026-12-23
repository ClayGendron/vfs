#!/bin/bash
# Each mutant: copy the package, apply one python replace, run the pinning test(s) with the copy first on PYTHONPATH.
set -u
M=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138b/mut
W=/tmp/claude-0/s/369549116152/scratchpad/wt/pr138
export VFS_TEST_POSTGRES_URL=postgresql+asyncpg://vfs:vfs@127.0.0.1:15416/rv138b_tests
D=$W/src/vfs/storage/backends/database

mutant() {
  name=$1; file=$2; old=$3; new=$4; shift 4
  rm -rf $M/$name; mkdir -p $M/$name; cp -r $W/src/vfs $M/$name/vfs
  python3 - "$M/$name/vfs/storage/backends/database/$file" "$old" "$new" <<'EOF'
import sys
p, old, new = sys.argv[1:4]
s = open(p).read()
assert s.count(old) == 1, (p, s.count(old), old)
open(p, "w").write(s.replace(old, new))
EOF
  echo "=== $name"
  (cd $W && PYTHONPATH=$M/$name timeout 600 uv run --no-sync python -c "import vfs; assert vfs.__file__.startswith('$M'), vfs.__file__" && \
   PYTHONPATH=$M/$name timeout 600 uv run --no-sync pytest -n 0 -p no:cacheprovider -q -o addopts="" "$@" 2>&1 | grep -E "passed|failed|error" | tail -3)
}

case "${1:-all}" in
sweep|all) mutant sweep rights_materialization.py \
  "select(closure.c.ancestor_id).where(closure.c.member_id == st.c.principal_id).correlate(st)" \
  "select(closure.c.ancestor_id).where(closure.c.member_id == st.c.principal_id)" \
  tests/storage/database/test_rights_materialization.py -k "sweep_keeps" ;;&
torn|all) mutant torn rights.py \
  "    if cache is not None and closed == opened:" \
  "    closed = opened
    if cache is not None and closed == opened:" \
  tests/storage/database/test_rights.py tests/storage/database/test_authorized.py -k "admin_write_landed_inside or RightsFence" ;;&
slices|all) mutant slices rights_materialization.py \
  "for chunk in chunked(rows, rows_per_statement(parameter_budget, rows)):" \
  "for chunk in chunked(rows, len(rows)):" \
  tests/storage/database/test_rights_materialization.py -k "bounded_slice" ;;&
sweeponetx|all) mutant sweeponetx rights_materialization.py \
  "doomed = select(*child.primary_key.columns).where(*key).limit(max(1, parameter_budget // len(child.columns)))" \
  "doomed = select(*child.primary_key.columns).where(*key)" \
  tests/storage/database/test_rights_materialization.py -k "bounded_slice" ;;&
silent|all) mutant silent engine.py \
  '_log.warning("stored spans for principal %r were not written: %s", principal_id, driver_origin(exc))' \
  'pass' \
  tests/storage/database/test_rights_materialization.py -k "queue_holds" ;;&
iso|all) mutant iso engine.py \
  "            options = write_execution_options(self.profile)
            await session.connection(execution_options={**options, BEGIN_TAG: RIGHTS_MATERIALIZATION_NAME})
            await work(session)" \
  "            options = op_execution_options(self.profile, writer=True)
            await session.connection(execution_options={**options, BEGIN_TAG: RIGHTS_MATERIALIZATION_NAME})
            await work(session)" \
  tests/storage/database/test_rights_materialization.py -k "another_writer_committed" ;;&
closure|all) mutant closure rights.py \
  "    affected = sorted({member, *map(str, gone.scalars())})" \
  "    affected = [member]" \
  tests/storage/database/test_rights.py -k "closure_holds_exactly" ;;&
hintsqlite|all) mutant hintsqlite rights_materialization.py \
  "    if profile.live_index_hint is not None:
        lookup = lookup.with_hint" \
  "    if False:
        lookup = lookup.with_hint" \
  tests/storage/database/test_rights_materialization.py -k "seeks_the_listed_targets_road" ;;&
hintexists|all) mutant hintexists rights_materialization.py \
  "        .limit(1)
        .scalar_subquery()
        .label(ROAD_HINT_COL)" \
  "        .exists()
        .label(ROAD_HINT_COL)" \
  tests/storage/database/test_rights_materialization.py -k "whatever_the_grants_held_elsewhere" ;;&
esac
