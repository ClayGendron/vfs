#!/usr/bin/env bash
# Run from the repo root. Provide an existing empty scratch directory and fresh PG databases.
set -eu
here="$(dirname "$0")"
out="${1:?provide a fresh scratch directory}"
rustc --edition 2024 -O "$here/fold.rs" -o "$out/fold"
for n in 100000 1000000; do
    for engine in pg sqlite; do
        if [[ "$engine" == pg ]]; then
            createdb "leaf$n"
            target="dbname=leaf$n"
        else
            target="$out/leaf$n.db"
        fi
        for phase in cold fold; do
            uv run --no-sync python "$here/leaf.py" "$target" "$phase" "$n" --exe "$out/fold"
        done
    done
done
