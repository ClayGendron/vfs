#!/usr/bin/env bash
# Run the engines sequentially in fresh mounts, outside the checkout.
set -euo pipefail
: "${WORK:?Set WORK to an absolute path outside the checkout containing potion/}"
: "${LOAD_WAL:?Compile the SQLite counter as documented in README.md}"
trial=${1:?Supply a short trial name}
shift
d=$(dirname "$0")
dst=$(mktemp -d "$WORK/night.XXXXXXXX")
printf 'Output directory %s\n' "$dst"
export RAYON_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for engine in pg sqlite
do
    printf 'Running %s in %s\n' "$engine" "$trial"
    timeout "${NIGHT_TIMEOUT:-1500}" uv run --no-sync python "$d/pipeline.py" "$engine" \
        --model "$WORK/potion" --trial "$trial" --locks --profile --progress \
        --files 10000 --batches 2 "$@" > "$dst/$engine.json" 2> "$dst/$engine.log"
    cat "$dst/$engine.json"
done
timeout 20 uv run --no-sync python - "$dst" <<'PY'
import json
import sys
from pathlib import Path

dst = Path(sys.argv[1])
runs = [json.loads((dst / f"{engine}.json").read_text()) for engine in ("pg", "sqlite")]
assert runs[0]["hash_vector_sha256"] == runs[1]["hash_vector_sha256"]
assert all(r["null_rows"] == 0 and r["answered"] == r["files"] * 10 for r in runs)
with (dst / "night.jsonl").open("x") as target:
    target.writelines(json.dumps(r,sort_keys=True) + "\n" for r in runs)
PY
