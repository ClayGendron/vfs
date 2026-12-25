#!/bin/bash
# run.sh <name> <deadline> <pytest args...>: records under $O/<name>
O=$OUT  # a scratch directory outside the repository
S=agents/2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spikes
name=$1; dl=$2; shift 2
rm -rf $O/$name; mkdir -p $O/$name
cd "$(git rev-parse --show-toplevel)"
export PYTHONPATH=$PWD:$S/01:$S/02:$O/trials PHASE_RECORDER_DIR=$O/$name/phases COST_LEDGER_DIR=$O/$name/ledger VFS_TEST_PROGRAMS_REQUIRED=1 VFS_TEST_HANG_DIR=$O/$name/hangs UV_NO_SYNC=1
[ -n "$NOLEDGER" ] && unset COST_LEDGER_DIR PHASE_RECORDER_DIR
COSTP="-p cost_ledger"; [ -n "$NOCOST" ] && COSTP=""
cg=$(ls -d /sys/fs/cgroup/cpuacct/docker/*/ 2>/dev/null | head -1)
c0=$(cat ${cg}cpuacct.usage 2>/dev/null || echo 0)
t0=$(date +%s.%N)
TIMEFORMAT="wall %R user %U sys %S"
{ time timeout $dl uv run --no-sync pytest -p phase_recorder $COSTP -q --durations=60 --durations-min=0.5 "$@" > $O/$name/out.txt 2> $O/$name/err.txt; rc=$?; } 2> $O/$name/time.txt
c1=$(cat ${cg}cpuacct.usage 2>/dev/null || echo 0)
echo "$name rc=$rc wall=$(echo "$(date +%s.%N)-$t0"|bc) server_cpu=$(echo "scale=1;($c1-$c0)/1000000000"|bc) $(cat $O/$name/time.txt) | $(grep -E '^[0-9]+ (passed|failed)|passed' $O/$name/out.txt|tail -1)" | tee -a $O/runs.txt
