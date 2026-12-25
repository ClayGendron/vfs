# The second spike of the worker, behind the spec's amendment

These sources produced the figures the [spec](../../spec.md) marks **second follow-up**. They change the worker of [`../04/`](../04/README.md) so that an answer carries places in the body and no text. They are a spike and not a design to copy. All was run on Linux, on a shared four-core machine; counts repeat, and times do not.

## To build

Run `../04/build.sh CHECKOUT OUT`, apply `crate.patch` in `OUT/tree` with `patch -p1`, run the `cargo rustc` line of that script again, and copy the library to `OUT/lib`. About two minutes more. `LIB` below is `OUT/lib`, `STOCK` is the extension file of CHECKOUT, and `CORPUS` is the list `../01/corpus.py` makes.

## Which command gives which figure

| Figure in the spec | Command |
|---|---|
| Rows equal to the shipped extension's over 41,329 files and 1,558 documents, the two that differ, the odd bodies, the size of an answer and the worker's peak (decision 3) | `python3 places.py LIB STOCK CORPUS`; about three minutes |
| The hostile set through the changed answer, and the largest peak of a worker, 351 MB (decisions 3 and 4) | `python3 hostile_places.py LIB`; about 90 seconds |
| One cheap body for each ending, its seconds and its starts (tests) | `python3 endings.py LIB`; about five seconds, four of them at the shipped read count |
| What a repair leaves on the scanned side, three ways (decision 7) | in CHECKOUT, `PYTHONPATH=. .venv/bin/python mark.py 300`, with its path |
| Whether a waiting write gets a turn between two slices (decision 10) | in CHECKOUT, `PYTHONPATH=. .venv/bin/python turns.py 1`, then `1 0.15`, `11` and `11 0.15`; and `0.1` and `0.5` for the draft on SQLite's writer |

In `places.py` one body, 2 MiB of `` `/` `` a line, meets the heap cap in its Markdown blocks and gives no answer. That is the bound at work.
