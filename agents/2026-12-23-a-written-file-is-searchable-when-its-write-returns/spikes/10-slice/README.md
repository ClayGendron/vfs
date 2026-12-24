# The signature in the tree: how to apply and rerun it

A throwaway slice, not a proposal to land. The study that reads the results is [../../studies/10-the-signature-in-the-tree.md](../../studies/10-the-signature-in-the-tree.md).

- `slice.patch` applies to `dev` at `ca00b3a6`: `git worktree add <dir> ca00b3a6`, then `git -C <dir> apply <this directory>/slice.patch`.
- Build the extension in the worktree: `cargo build --release -p vfs-core --features pyo3/extension-module,python`, then copy `target/release/libvfs_core.so` to `<dir>/src/vfs/_native.abi3.so`.
- Run a script under a tree with `PYTHONPATH=<tree>/src:<spikes>/02-baseline python <script>`. The scripts import `corpus.py` and `meter.py` from `02-baseline`.
- Postgres runs use a database `spike_10` with the `vector` extension, on `localhost:15419`. Create the schema a script names (`costs`, `equality`, `locus`, `sweep`, `render`) before it runs, and drop it between trees.

| Script | What it does | Trees |
|---|---|---|
| `equality.py`, `compare.py` | 600 seeded greps over 2,500 pending files, then the two answer files side by side | both |
| `costs.py` | writes, passes and greps, counted | both |
| `locus.py` | the bit test in the statement against bits fetched and tested in Python; extraction time | slice |
| `render.py` | the bit tests as SQL text and as expressions, with the statement cache | slice |
| `sweep.py` | reclaiming 10,000 rows, and walking 10,000 that must stay | slice |

The new tests are in the patch, `tests/storage/database/test_signatures.py`.
