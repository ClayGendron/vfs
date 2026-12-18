#!/usr/bin/env bash
# Runs loadtest.py on 1 and 2 pinned vCPUs; one JSON object a line in $1 (default results.jsonl).
# Each run carries its own 120 s deadline, so a hung run is stopped and recorded, never waited on.
set -u
here="$(cd "$(dirname "$0")" && pwd)"
out="${1:-$here/results.jsonl}"
seconds="${SECONDS_PER_RUN:-20}"
: > "$out"

run() {  # run <cpu-list> <cpu-count> <loadtest args...>
  local cpus="$1" n="$2"; shift 2
  PYTHON_CPU_COUNT="$n" RAYON_NUM_THREADS="$n" timeout 120 \
    taskset -c "$cpus" uv run --no-sync python "$here/loadtest.py" --seconds "$seconds" "$@" >> "$out" \
    || echo "{\"failed\": \"$cpus $*\", \"exit\": $?}" >> "$out"
}

for spec in "0:1" "0,1:2"; do
  cpus="${spec%%:*}" n="${spec##*:}"
  for c in 1 4 16 64; do run "$cpus" "$n" --workload mixed --concurrency "$c"; done
  for w in noop echo cat grep ls write grep_r find; do run "$cpus" "$n" --workload "$w" --concurrency 16; done
done

# Two processes, one a core, each with its own store: how 2 vCPUs scale out past one event loop.
for core in 0 1; do
  PYTHON_CPU_COUNT=1 RAYON_NUM_THREADS=1 timeout 120 \
    taskset -c "$core" uv run --no-sync python "$here/loadtest.py" --seconds "$seconds" \
    --workload mixed --concurrency 16 > "$out.proc$core" &
done
wait
{ printf '{"two_processes": ['; cat "$out.proc0"; printf ','; cat "$out.proc1"; printf ']}\n'; } >> "$out"
rm -f "$out.proc0" "$out.proc1"
