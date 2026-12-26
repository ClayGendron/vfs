# The trials of the eight readings: scripts, lists, faults and recordings

Throwaway measurement for [study 01](../../studies/01-the-verdicts-that-hold-save-a-sixth-of-the-python-step-and-little-on-postgres.md), made on 2026-12-25 and 2026-12-26 at `42df3736`. Nothing here is part of the package, and `tests/` was not edited.

`$V` is a scratch directory outside the repository that holds a copy of this directory. The collected ids (`lists/collected-*.txt`) and the recordings (`<run>/phases`) are made again by the commands below. The commands run at the root of the repository.

| What | Command | Kept result |
|---|---|---|
| Collected ids of a leg | `uv run --no-sync pytest --collect-only -q -n 0`, with `-m postgres` or `-m postgres_psycopg` and the server's URL for the others, into `lists/collected-<leg>.txt` | none |
| The rows as sets of ids | `python $V/rows.py` | `lists/B-*`, `lists/C-*`; `A` is made again by the script |
| A recorded run | `V=$V $V/run.sh <name> <deadline> <pytest arguments>` | `results/runs.txt` |
| A run with a set deselected | `DROP_IDS=$V/lists/<list>.txt V=$V $V/run.sh <name> <deadline> -p drop_ids -n 4 --cov=vfs --cov-report=term-missing:skip-covered` | `results/missing-lines.txt` |
| Seconds of each test | `python $V/durations.py <name>` | `results/durations-sqlite.tsv.gz`, `results/durations-postgres.tsv.gz` |
| Seconds of each row | `python $V/seconds.py sqlite <name>` | in `results/rows.tsv` |
| Which test alone covers a line | a run of the set alone with `--cov-context=test`, then `python $V/who_covers.py <coverage file> <missing lines>` | `results/missing-lines.txt` |
| The final statuses, sets and totals | `python $V/final.py` | `results/rows.tsv`, `lists/final-*` |
| The study's tables | `python $V/table.py verdicts yes`, `verdicts no`, `cheaper` | in the study |
| The steps to expect | `python $V/predict.py`, with the recordings of the cheaper-tests study | `results/predicted.txt` |
| Faults put in one at a time | `python $V/mutate.py $V/<book>.py [key ...]`, in a copy of the tree named by `TREE`; `JOBS=0` on a server | `results/mutants.tsv` |
| The seeds that catch each fault of the walk | `python $V/seeds.py` | in the study |
| Ledger rows that the set touches, and rows whose names are gone | `python $V/ledger_rows.py` | in the study |
| The commit that added each test | `git log --reverse -p -U0 --format=%x01%H%x02%cs%x02%s -- tests > tests.log`, then `python $V/history.py tests.log` | `results/history.tsv.gz` |
| What a language case asks of its host | `HOST_ASKS=<file> pytest -p host_asks tests/shell/test_host.py` | `lists/language-cases.json` holds the cases kept |
| The two waits of twenty seconds | `pytest -n 0 -p held_writer <the two tests>`, then the same with `START_WAIT_MS=1000` | `results/held-writer.txt` |

The plugins under `plug/` are found with `PYTHONPATH=$V/plug`. The Postgres server is pg19 of `docker/compose.test.yml`, started as `spikes/02` of the cheaper-tests work records.

The lists of the Python leg are kept compressed; `gunzip lists/*.gz` first. Only the rows of the final sets are kept for the Postgres legs, and `rows.py` and `final.py` write the rest again.

| List | Holds |
|---|---|
| `A`, `B`, `C` | The rows of high confidence; and of medium; and of low, with the upper bound of Unsure |
| `final-verified`, `final-conditional` | The ids of the rows with each status |
| `final-refuted`, `final-open` | The ids that stay, and those whose row was not settled |
| `final-cut` | Verified and conditional without the folded rows, whose cases still run inside one test. This is the list the timing runs deselect |

| Book | The faults in it |
|---|---|
| `book_ledger.py` | Rows of the mutant ledger whose killer is in the set, and five faults of the in-memory store |
| `book_fixes.py` | Faults that tests of the set were added with, put back |
| `book_thin.py`, `book_big.py` | The most plausible fault only the cases taken away could catch |
| `book_mem.py` | Two faults of the in-memory store that hang a call, with 20 seconds a test |
| `book_pg.py` | Faults for the rows of the Postgres legs; `lists/PG-sqlite.txt` and `lists/PSY-sqlite.txt` are `final-both-postgres` and `final-both-psycopg` under the names the script asks for |
| `book_again.py` | The faults that moved a row, with the final set deselected |

`results/mutants.tsv` gives, for each fault, the outcome with the set deselected: `killed without the set`, `ONLY IN THE SET`, or `survives everything`. A fault with several lines was run again after its book or its scope was corrected, and the last line counts.
