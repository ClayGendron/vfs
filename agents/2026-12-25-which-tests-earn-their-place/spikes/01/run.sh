#!/bin/bash
# run.sh <name> <deadline> <pytest args...>: one recorded run; phases, output and coverage under $V/<name>
V=${V:?a scratch directory outside the repository}
name=$1; dl=$2; shift 2
rm -rf $V/$name; mkdir -p $V/$name
cd "$(git rev-parse --show-toplevel)"
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD:$V/plug PHASE_RECORDER_DIR=$V/$name/phases COVERAGE_FILE=$V/$name/coverage.db VFS_TEST_PROGRAMS_REQUIRED=1 VFS_TEST_HANG_DIR=$V/$name/hangs UV_NO_SYNC=1
t0=$(date +%s.%N)
timeout $dl uv run --no-sync pytest -p phase_recorder -q -rfE -o cache_dir=$V/cache "$@" > $V/$name/out.txt 2> $V/$name/err.txt; rc=$?
echo "$name rc=$rc wall=$(echo "$(date +%s.%N)-$t0"|bc) boot=$(cut -d. -f1 /proc/uptime) | $(tail -1 $V/$name/out.txt)" | tee -a $V/runs.txt
