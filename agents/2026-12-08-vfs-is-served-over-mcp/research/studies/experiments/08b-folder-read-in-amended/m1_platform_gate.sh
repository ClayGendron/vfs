#!/usr/bin/env bash
# Runs the coverage and ty legs over a Windows-only block laid out as decisions 8 and 12 lay it out.
# Run from the repository root: bash <this directory>/m1_platform_gate.sh > <this directory>/m1_platform_gate.out
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cp "$HERE/m1_platform_block.py" "$HERE/m1_run_lock.py" "$WORK/"
printf '[run]\ncore = sysmon\n[report]\nshow_missing = true\nexclude_lines =\n    pragma: no cover\n    raise NotImplementedError\n' > "$WORK/.coveragerc"
echo "== names absent on Linux: stat.IO_REPARSE_TAG_MOUNT_POINT, os.stat_result.st_reparse_tag"
timeout 60 uv run python -c "import stat,os; print(hasattr(stat,'IO_REPARSE_TAG_MOUNT_POINT'), hasattr(os.stat_result,'st_reparse_tag'))"
echo "== coverage, the guarded block, the exclusion rules of pyproject.toml [tool.coverage.report]"
(cd "$WORK" && timeout 60 uv run --project "$OLDPWD" python -m coverage run --include=m1_platform_block.py m1_run_lock.py && timeout 60 uv run --project "$OLDPWD" python -m coverage report)
for platform in "" "--python-platform win32"; do
  echo "== ty check ${platform:-(host platform, as CI runs it)} m1_platform_block.py"
  timeout 60 uv run ty check $platform "$HERE/m1_platform_block.py" 2>&1 | grep -E "^error|^Found|All checks"
  echo "== ty check ${platform:-(host platform, as CI runs it)} m1_unguarded.py"
  timeout 60 uv run ty check $platform "$HERE/m1_unguarded.py" 2>&1 | grep -E "^error|^Found|All checks"
done
