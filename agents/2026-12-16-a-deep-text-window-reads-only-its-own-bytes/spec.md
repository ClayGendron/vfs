# A deep text window reads only its own bytes

A draft, written on 2026-12-16 against the branch `claude/dreamy-clarke-8bngqn`, whose `src/` is that of spec 5's branch at `e47f0f02`. It is not reviewed, and nothing is built. It is work found while [part 3 of spec 6](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) was written and reviewed, and it is outside that spec's parts. Part 3 does not wait for this: it states today's cost and bounds it by a run's count of verb calls.

## The outcome wanted

A `read` of a range of a large text body costs the engine in proportion to the range, on both engines, as a range of a bytes body on Postgres already does.

How it is seen: a count of the blocks or bytes the engine reads for a 64 KiB range at the end of a 64 MiB text body is near the count for the same range at its start, on Postgres and on SQLite.

## What the code does today

Read at `e47f0f02`, in the module docstring of `src/vfs/storage/backends/database/slices.py:25-37`, which reports its own measurement.

- SQLite loads the whole stored value in process for every slice and returns only the slice.
- Postgres reads only the chunks a `data` slice covers, because the bytes column is stored `EXTERNAL`: 13 blocks for 64 KiB of a 4 MiB body, against 535 for the whole.
- Postgres reads a `content` slice by its stored form. A value stored uncompressed or under `pglz` is read as a prefix of at most four times the slice's end, so a slice deep in a large body reads up to the whole value. A value under `lz4`, the default from Postgres 19, is fetched whole in its compressed form.
- On every engine only the slice leaves the database.

## The problem

A caller that reads a large text body to its end in ranges pays for the body many times. For a body of S bytes read in ranges of W bytes the engine reads about S²/2W where a range reads a prefix and S²/W where it reads the whole value. Part 3 of spec 6 works the figure for a program reading in 1 MiB windows: a 1 GiB text log costs between about 512 GiB and 2 TiB of engine reads on Postgres under `pglz`, and 1,024 loads of 1 GiB on SQLite. The median file of the reference deployment is 4 KB and is untouched. The cost falls on the large text files: logs, exports and data files, which are what a program is most often run over. A ranged read is on the path of a verb call, about 150,000 a day, where `AGENTS.md` asks that a read cost in proportion to what it returns.

## Decisions

1. **The read is made proportional in the storage, not bounded at the caller.** No size of file is refused and no range is capped. Reason: `AGENTS.md` forbids a designed scale cap, and the cost is a fact of how the two engines store a text value.
2. **The build measures before it chooses.** On each supported Postgres version and on SQLite it counts the blocks or bytes read for a range at the start, the middle and the end of text bodies of 4 KB, 4 MiB and 64 MiB, under each stored form, and keeps the counts as a test.
3. **The choice on Postgres is between two sides, taken after the measurement.** Storing `content` `EXTERNAL`, as `data` is, makes a deep range read only its chunks at the price of uncompressed text, which the docstring already names. Keeping compression and storing a large body in parts of a fixed size makes a range read only its parts at the price of a schema change and a rewrite of every reader of `content`.
4. **The choice on SQLite is between two sides, taken after the measurement.** Incremental reads of the stored value read only the range, where the driver in use exposes them. Storing a large body in parts, as on Postgres, serves both engines with one shape.
5. **Both engines answer the same verb results.** Whatever is chosen, `read` with a range answers the same rows on SQLite and on Postgres, and a body under the size at which the change applies is stored and read as today.

## Tests

Written first. Each counts engine work and never time.

- A count of blocks or bytes read for a range at the end of a large text body stays within a stated multiple of the count for the same range at its start, on the Postgres leg and on SQLite.
- A whole read of a body in ranges costs the engine within a stated multiple of the body's size.
- A range of a small body and a whole read of any body answer what they answer today.

## Scope

In: how a text body is stored and how a range of it is read, in `src/vfs/storage/backends/database/`. Out: the provider's window and its count of verb calls, which are part 3 of spec 6; any bound on a run, which is part 5 of spec 6.

## Not checked

- Nothing was run for this spec. The figures are the docstring's own measurement and part 3's arithmetic from it.
- Which stored form each supported Postgres version uses by default for this schema was not read beyond the docstring.
- Whether the SQLite driver in use exposes incremental reads of a value was not read.
- The cost of uncompressed text at the reference deployment's 40 GB of text was not worked.

## Choices to confirm

1. **Which side on each engine**, decisions 3 and 4. No side is taken here: each changes how every text body is stored and is not cheap to reverse, so the build waits for the measurement of decision 2 and a ruling on it.

## One line

A range deep in a large text body makes the engine read up to the whole body, so reading a large text file in ranges costs its size squared; make a range cost what it returns, on both engines.
