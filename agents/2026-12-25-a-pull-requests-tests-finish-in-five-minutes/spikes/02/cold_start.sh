#!/bin/bash
# cold_start.sh <scratch>: seconds four workers take to collect the suite with no bytecode, with it, and after two ways to make it.
# The selection matches no test, so the workers start, collect and end; under --collect-only xdist starts none.
# An empty PYTHONPYCACHEPREFIX stands for a fresh runner: neither the packages nor the tests have bytecode.
cd "$(git rev-parse --show-toplevel)"; export UV_NO_SYNC=1; unset VFS_TEST_POSTGRES_URL; TIMEFORMAT="%R s wall, %U s user"
collect(){ timeout 280 uv run --no-sync pytest -q -n 4 -k no_test_has_this_name -p no:cacheprovider > /dev/null 2>&1; }
for round in 1 2; do
  rm -rf "$1/pyc"; export PYTHONPYCACHEPREFIX=$1/pyc
  echo -n "round $round cold: "; time collect
  echo -n "round $round warm: "; time collect
  rm -rf "$1/pyc"
  echo -n "round $round compileall of packages and src: "; time uv run --no-sync python -m compileall -q -j 4 .venv/lib src > /dev/null 2>&1
  echo -n "round $round collect after compileall: "; time collect
  rm -rf "$1/pyc"
  quarter(){ timeout 280 uv run --no-sync pytest -q -n 0 --collect-only -p no:cacheprovider $(git ls-files 'tests/**/test_*.py' 'tests/test_*.py' | sort -u | awk -v q=$1 'NR%4==q') > /dev/null 2>&1; }
  echo -n "round $round four quarters collected at once: "; time { for q in 0 1 2 3; do quarter $q & done; wait; }
  echo -n "round $round collect after the quarters: "; time collect
done
