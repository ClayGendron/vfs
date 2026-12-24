# Spike 03: the stored shape of a gram fresh tier

Standalone prototype tables on both engines, fed vfs's real gram keys and read with grep's real plans. Nothing goes through vfs's schema. The study is `../../studies/03-gram-fresh-tier-shapes.md`.

Run from `/home/user/vfs`, one at a time. SQLite files and the cached corpus go to the scratch directory named in `corpus.py` and `engines.py`. The Postgres runs drop and create the database `spike_03`, and drop it at the end; two of them never run at once.

```bash
S=agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/03-gram-shapes
uv run python $S/run_distribution.py              # distinct trigrams a file, about 1 minute
uv run python $S/run_shapes.py sqlite             # every shape, growing tier; the loose rows need 10 minutes at 25,000
uv run python $S/run_shapes.py postgres --shapes D-signature-scaled,E-scan
uv run python $S/run_joined.py postgres           # the recommended shape inside the scan side's statement
uv run python $S/run_rewrite.py postgres          # ten edits of one file
uv run python $S/run_reclaim.py postgres          # delete, truncate, drop, and who waits
uv run python $S/run_concurrency.py               # eight writers, Postgres only
uv run python $S/run_extras.py postgres           # literal pushed to the engine; the signature at 100,000 rows
uv run python $S/run_fold.py                      # what gram extraction costs in the engine
```

Every run but the first two needs only the corpus cache, which the first to ask for it builds from the checkouts beside this one.

`results/` holds the raw JSON. Two readings to know. In `shapes-sqlite.json`, `bytes_per_file` of `E-scan` is the whole body table over the tier's size, right only at 25,000; the script was corrected afterwards. The `shapes-*` runs shared the machine with other work (load 14 to 22 on 4 cores), the `joined-*` runs less of it (load 5 to 9), so milliseconds compare within one file and not across files.
