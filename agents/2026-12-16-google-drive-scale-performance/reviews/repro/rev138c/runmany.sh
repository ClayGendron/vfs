#!/bin/bash
# usage: runmany.sh CHECKOUT PREFIX ENGINE SEEDS...
co=$1; pre=$2; eng=$3; shift 3
S=/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c
for s in "$@"; do echo $s; done | xargs -P 3 -I{} bash -c "cd $co && timeout 600 uv run --no-sync python $S/world.py {} '$eng' $S/$pre{}.json > $S/$pre{}.log 2>&1"
