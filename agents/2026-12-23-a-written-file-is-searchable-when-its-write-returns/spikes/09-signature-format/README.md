# Spike 09: the signature's format

Standalone. Nothing goes through vfs's schema; its fold, gram plans and matcher are the real ones. The study is `../../studies/09-the-signatures-format.md`.

Run from `/home/user/vfs`, in this order. Large files go to the scratch directory named `SCRATCH` in `data.py`. The Postgres runs drop and create the database `spike_09` and drop it at the end, so only one runs at a time.

```bash
D=agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/09-signature-format
S=/tmp/claude-0/s/006390282487/scratchpad/09
uv run --no-sync python $D/data.py                    # corpus, patterns, truth; 40 s, 900 MB of scratch
uv run --no-sync python $D/spread.py                  # trigrams a file, by size and kind
rustc --edition 2021 -O -C target-cpu=native -o $S/formats $D/formats.rs
$S/formats $S tier > $S/formats.jsonl                 # 148 formats, 2 minutes on 3 threads
$S/formats $S tier sizes > $S/sizes.jsonl             # floors, steps and caps
$S/formats $S refused sizes > $S/refused.jsonl        # the same over the files the index gate refuses
$S/formats $S tier widths > $S/widths.jsonl           # how many trigrams of a group to test
$S/formats $S tier hashes > $D/results/hashes.jsonl
$S/formats $S tier cpu > $D/results/cpu.jsonl
uv run --no-sync python $D/show.py 25000              # the tables; writes formats.json, sizes.json, widths.json
uv run --no-sync python $D/signature.py               # the format in Python, Rust and SQLite SQL, asserted equal; the examples
uv run --no-sync python $D/run_where.py postgres      # or sqlite: where the test runs
uv run --no-sync python $D/run_storage.py postgres    # or sqlite: column settings, pages read
uv run --no-sync python $D/run_tiers.py postgres      # or sqlite: whole reads; 25 minutes and 5 minutes on a busy machine
uv run --no-sync python $D/run_wal.py                 # log bytes a write, Postgres
uv run --no-sync python $D/run_small.py               # SQLAlchemy's cost, refused files, build CPU
```

`formats.rs` holds every filter compared. `kernel.rs` is the recommended format alone, called through ctypes. `kit.py` holds the tables and reuses the database faces of `../03-gram-shapes/engines.py`.

Two readings to know. The Postgres WAL figures in `storage-postgres.json` and in the `writes` part of `tiers-postgres.json` are too low, because a full page image swallows the row it carries; `wal-postgres.json` corrects them. The refused run of `formats.rs` holds no truth, so only `run_small.py` checks those files against the matcher.
