# A scan `grep` that prints lines from stored text that is not UTF-8 answers with a result, never a raw `UnicodeDecodeError`

A draft, written on 2026-12-04 on the branch `a-read-refuses-a-body-that-fails-its-recorded-hash` at `455fdcf0`, which is `dev` at `bd9bc4d1` with the read check of [the hash-check-on-read spec](../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md). That spec names this defect in its Scope and its Left as it is, and says it owes a spec of its own. It is not reviewed, and nothing is built. It serves no roadmap story.

## The outcome wanted

`grep(pattern, allow_scan=True)` on SQLite, over a tree that holds a text body whose stored bytes are not UTF-8, returns a `Result`: every other file's matches as before, the planted file's matching line in a form every face can encode, and a classified fact that says the stored text is not UTF-8. No call raises out of `grep`.

## The problem

- **A scan in `lines` mode raises.** (RUN, [the probe beside this spec](probe-a-scan-grep-raises-on-text-that-is-not-utf8.py).) On a SQLite file, `/ok/a.txt` holds `needle here` and `/bad/b.txt` was planted by a raw `UPDATE` with the bytes `needle \xff` cast to text. `grep("needle", allow_scan=True)` raises `UnicodeDecodeError` from `src/vfs/pattern_matching/grep.py:369`. The caller gets no result and no classified error, and loses the healthy file's hit with it.
- **The other two output modes serve the file.** (RUN, the same probe.) `output_mode="count"` and `output_mode="files"` each return both files as hits with no error, so the failure is in turning a hit line back into text, not in matching.
- **A scope that misses the file is unaffected.** (RUN.) `grep("needle", paths=("/ok",), allow_scan=True)` returns `/ok/a.txt` and no error.
- **`read` of the same file answers with a classified error.** (RUN.) A plain `read` of `/bad/b.txt` is refused as `vfs.unavailable.integrity`, `reason` `mismatch`, since the body no longer meets its recorded hash; a body restamped with its own hash is refused as `vfs.unavailable`, "the stored text is not UTF-8", by the same spec's decision 25.
- **Where the decode sits.** (READ.) `hit_lines` in `src/vfs/pattern_matching/grep.py:355-370` matches on bytes and decodes each hit line with `content.decode("utf-8", "surrogatepass")`; `surrogatepass` admits encoded surrogates and refuses a byte such as `\xff`. `_as_bytes` at `:250-252` encodes a `str` body the same way. SQLite's profile declares `content_bytes`, so the scan fetches each text body as its stored bytes (READ, the `DialectProfile` docstring in `src/vfs/storage/backends/database/dialects.py`), and nothing between the fetch and the decode checks them.
- **How such text gets stored.** (READ, INFERRED.) Every vfs write stores text as UTF-8, and since the hash-check branch a SQLite file whose encoding is not UTF-8 is refused at first touch. Text that is not UTF-8 is then written only by an out-of-band writer with SQL credentials, the case the integrity check exists for. Postgres refuses bytes that are not UTF-8 in a text column of a UTF-8 database, so the defect is SQLite's alone (INFERRED, not run on Postgres).

## Decisions to make

1. **What a hit line that is not UTF-8 serves.** Recommended: decode it with U+FFFD for each invalid sequence and add one `vfs.unavailable` warning a file, `retryable=False`, detail "the stored text is not UTF-8", the words and kind the read uses for the same bytes. It keeps the healthy hits, keeps the hit visible as a pointer to `read`, which the hash-check spec's decision 17 says a hit is, and matches how `LineResult` decodes a line's output. The other options drop the row with that warning, or decode with surrogate escapes, which break JSON encoding on every face.
2. **Where the decode is fixed.** Recommended: in `hit_lines` itself, the one place a hit line becomes text, so the scan tier, a chained grep over rows in hand and the shell's served grep all take it. The warning needs the file's path, which `hit_lines` does not hold, so the call site in `src/vfs/storage/backends/database/grep.py:383` reports it; a flag a row in the returned spans carries is the seam between the two.
3. **Whether `count` and `files` gain the warning.** They already serve the file and never decode it. Recommended: no warning there, since nothing they return is wrong.

## Tests

- `tests/storage/database/test_grep.py`: on a SQLite file with `/bad/b.txt` planted as above and `/ok/a.txt` healthy, `grep("needle", allow_scan=True)` returns both hits, the planted line holding U+FFFD where the byte was, and one `vfs.unavailable` warning at `/bad/b.txt` with `retryable is False`; seen failing first with `UnicodeDecodeError`.
- The same file under `output_mode="count"` and `"files"`: both hits and no error, as today.
- A unit test of the matcher's `hit_lines` over `b"needle \xff"`: one span whose text holds U+FFFD, and nothing raised.

## Scope

In: `src/vfs/pattern_matching/grep.py` (`hit_lines`), `src/vfs/storage/backends/database/grep.py` (the warning at the call site), and the tests above. Out: the read check and its salvage read, which [the hash-check-on-read spec](../2026-11-25-a-read-refuses-a-body-that-fails-its-recorded-hash/spec.md) holds; hashing the bodies a grep serves, which that spec's choice 1 declines.

## Not checked

- Postgres: no attempt was made to store such text there.
- The index tier, a grep with `allow_scan=False` on an indexed mount, and the scan tier of `search`, which may decode a body elsewhere.
- Context lines (`before_context`, `after_context`) that are not UTF-8 while the hit line is.
- The shell's `grep` program over such a file, and a chained `grep` over rows in hand.

## One line

A scan `grep` on SQLite that prints a line from stored text that is not UTF-8 raises `UnicodeDecodeError` and loses the whole call; it should serve the line with replacement characters and one warning.
