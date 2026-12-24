# A pass survives a stored body that is not text

A draft, written on 2026-12-24. It is not reviewed, and nothing is built. It was checked against `dev` at `58652417`. It serves no roadmap story. It records a defect found while [a pass survives a file its grammar cannot parse](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spec.md) was specified, and left out of that work because no write can cause it.

## The outcome wanted

A `refresh` or a `rebuild` on SQLite finishes when a stored text body holds bytes that are not UTF-8. Every other file is indexed. The damaged file is named in the pass's answer, and is not lost from sight.

## Builds on

- The chunk pass and the two index builds, built on `dev`: `src/vfs/storage/backends/database/indexing.py`.
- `raw_content` and the `content_bytes` profile field, built on `dev`: `src/vfs/storage/backends/database/dialects.py:810` and `:499`. Other reads use them to fetch a body as bytes, so a damaged one never raises on fetch.
- It waits for nothing. [A scan `grep` over stored text that is not UTF-8 raises](../2026-12-04-a-scan-grep-over-stored-text-that-is-not-utf8-raises/spec.md) is the same damage met by another reader. Neither waits for the other, and the words of the two warnings should be the same.
- The grammar spec above changes `indexing.py` too, and adds a record to the pass's answer. Whichever lands second joins the two.

## Terms

- **Damaged body**: a text body whose stored bytes are not UTF-8.
- **Pass**: one `refresh` or `rebuild`.

## What the code does today

- The chunk pass selects the body as text (`indexing.py:350`), and so do the full build (`:456`) and the delta build (`:908`). On SQLite the driver decodes on fetch and raises for a damaged body.
- No write reaches this. Run on `dev`'s source, on SQLite: `write` and `edit` refuse a lone surrogate as invalid, and bytes given as `data`, an append among them, are stored as a blob and never as text. A rendering is cleaned before it is stored (`sanitize`, `src/vfs/rendering/seam.py:231`).
- It takes a writer with SQL credentials, or a damaged file. Postgres refuses such bytes in a text column of a UTF-8 database (not run).

## The problem

One damaged body ends every pass. Run with `needle \xff` cast to text by a raw `UPDATE` on one file awaiting the index ([the probe](../2026-12-24-a-pass-survives-a-file-its-grammar-cannot-parse/spikes/02/not_utf8.py)):

- `refresh` and `rebuild` each end with a failed answer, `refresh failed: Could not decode to UTF-8 column 'content' with text 'needle …'`. The process lives, and the failure is classified.
- The pass stops there. The entry stays pending, so the next pass fails in the same place, and the index never moves past it.
- The message names no path, so an operator cannot tell which file to repair.
- `grep` for a word of another file still answers.

The multiplier is per pass, 96 a day, and the damage is rare. What makes it worth the work is that one bad row stops all indexing.

## Choices this leaves

- **What the pass does with the body.** Decode it with U+FFFD for each bad sequence, chunk and index it, so the rest of its words are found. Or stamp it as not indexable, as a body over the size limit is, so a pass goes by it and `grep` still scans it. The first keeps the file in `search`. The second never indexes a text the file does not hold.
- **Where the bytes are decoded.** `raw_content` in the three selects, with one decode in the offload hop, is the form other reads have. The cost of a decode in Python against one in the driver, over 10,000,000 bodies in a rebuild, is to be measured before it is chosen.
- **What the answer says.** One warning a file with its path and the words the read uses, "the stored text is not UTF-8"; or one record with a count and the first few paths, which stays bounded when a whole table is damaged.

## Tests

Written before the code. States and counts, never clocks. They run on SQLite.

- `tests/storage/database/test_indexing.py`: a store with one planted body and three healthy files. `refresh` succeeds, and so does `rebuild`; the three are found by `search` and `grep`; the answer names the planted path. It fails first with the message above.
- The same with the body damaged after it was chunked, so the full build and the delta build meet it and not the chunk pass.
- A second pass over the same store succeeds and leaves nothing pending.

## Not checked

- Postgres, on any version.
- The rendering pass, which also selects the body as text (`render.py:245`).
- `search` over a pending damaged body, which another spec records.
- The embed step over chunks cut from such a body.

## One line

One stored body that is not UTF-8 ends every index pass on SQLite with a failure that names no file, though no write can put it there.
