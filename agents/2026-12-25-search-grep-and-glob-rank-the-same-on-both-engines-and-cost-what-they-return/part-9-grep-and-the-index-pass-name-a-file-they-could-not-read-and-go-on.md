# Grep and the index pass name a file they could not read and go on

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-9-spec-review.md) is answered in the text. Nothing is built. It is part 9 of [the plan](plan.md), and belongs to spec 9 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves the finding verbs of [the roadmap](../../context/standards/roadmap.md); no numbered story asks for it by name. Its sources are [a pass survives a stored body that is not text](../2026-12-24-a-pass-survives-a-stored-body-that-is-not-text/spec.md), [a scan grep over stored text that is not UTF-8 raises](../2026-12-04-a-scan-grep-over-stored-text-that-is-not-utf8-raises/spec.md), [grep says how many bytes rows it could not read](../2026-12-04-grep-says-how-many-bytes-rows-it-could-not-read/spec.md) and [a grep skips a file the index refuses when it cannot match](../2026-12-23-a-grep-skips-a-file-the-index-refuses-when-it-cannot-match/spec.md). It rests on [part 2](part-2-the-index-of-a-mount-is-built-with-one-call-from-either-face.md) and [part 8](part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md).

EXECUTED marks a fact run by a probe of this part at `0b0dbfda`. READ marks a fact read at the place named. INFERRED marks a conclusion from the two. Files named without a folder are in `src/vfs/storage/backends/database/`. The probes are:

- [what_a_damaged_body_does_today](probes/part-9/what_a_damaged_body_does_today.py) and its [output](probes/part-9/what_a_damaged_body_does_today_output.md): "the damage probe".
- [what_the_stamp_must_hold](probes/part-9/what_the_stamp_must_hold.py) and its [output](probes/part-9/what_the_stamp_must_hold_output.md): "the stamp probe". It writes the state this spec asks for by hand and runs today's code over it.
- [what_grep_can_say_of_pending_binaries](probes/part-9/what_grep_can_say_of_pending_binaries.py) and its [output](probes/part-9/what_grep_can_say_of_pending_binaries_output.md): "the pending probe".
- [what_the_review_asked_to_be_run](probes/part-9/what_the_review_asked_to_be_run.py) and its [output](probes/part-9/what_the_review_asked_to_be_run_output.md): "the review probe".

## The outcome wanted

One damaged or unrendered file body costs a warning, never a call or a pass.

```python
answer = await fs.grep("needle", after_context=1, authority=ada)
[str(row.path) for row in answer.rows]   # ["/bad.md", "/ok.md"]; today the call raises UnicodeDecodeError
answer.rows[0].lines[1].content          # "plain \ufffd"
answer.errors[0].message                 # "Unavailable: the stored text is not UTF-8", a warning at /bad.md

passed = await storage.rebuild()
passed.success                           # True; today False, for the whole store
passed.errors[0].data
# {"leg": "text", "reason": "not_utf8", "texts": 1, "renderings": 0, "paths": ["/bad.md"]}
```

- **A `grep` serves the lines it found.** A damaged line comes back with replacement characters and one warning for the file.
- **A `grep` says what it did not search.** It counts the binaries that wait for a rendering, in the words of `search`.
- **An index pass leaves a damaged text out of the index and finishes.** Every other file is indexed.
- **A pass makes a damaged rendering again** from the bytes it came from.
- **The next good write of the text brings the file back** into the index.

## Builds on

- **Part 2, decision 6**: `for_caller` removes from a pass's records every path the caller may not read. It judges `path`, `data["vfs.target"]` and `data["paths"]`.
- **Part 2, decision 7**: a path that a deeper mount covers is dropped. **Decision 8**: `Maintenance` gives `data["paths"]` its mount.
- **Part 2, decision 9**: a pass's record names a file only in `path`, `data["vfs.target"]`, `data["paths"]` or `data["entry_id"]`, and never in the message. The record of this part keeps that rule.
- **Part 2, decision 10**: a driver's failure in a pass is an answer. It stays the rule for every failure that this part does not remove.
- **Part 8** changes how a pattern is read and compiled. It leaves `hit_lines` to this part.
- The words `the stored text is not UTF-8` and `the stored rendering is not UTF-8`, which `read` answers (`integrity.py:68-69`). Built. For a text whose bytes changed after it was written, `read` answers the hash first: `the body does not match its recorded hash` (EXECUTED, review probe). `grep` and a pass check no hash, so they say what they saw, that the text is not UTF-8. For a rendering, which has no recorded hash, the words are the same.
- `raw_content`, which selects a text column as bytes where the engine's profile says so (`dialects.py:819`). Built.
- `unrendered_records`, the count that `search` gives (`render.py:431`). Built.
- Part 2's catch around a whole pass, in `DatabaseStorage.rebuild` and `refresh` (its decision 10). Decision 8 here adds a record to what it answers.
- [Part 10 of the plan](plan.md) waits on this part. It pages the rows and records of `grep`.
- Part 5 of [the other half's plan](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md) moves the split of a slice out of SQLite's writer. How a body is decoded there stays here. Whichever lands second merges the first. Once that part has landed, a slice is read by `read_slice`, split by `split_slice` and written by `chunk_dirty`, and the body is decoded between the read and the split.

## Terms

- **Damaged text**: a stored text whose bytes a strict UTF-8 decode refuses. An encoded surrogate, such as `ed a0 80`, is refused too.
- **Rendering**: the text vfs made from a file that is not text, such as a PDF. It is stored where a text file's text is stored.
- **Pending binary**: a file that is not text and whose rendering has not been made. Its `render_status` is `pending`.
- **Pass**: one run of `rebuild` or `refresh`. It splits texts into chunks slice by slice, then builds the index, then publishes it.
- **Stamp**: the flags and hashes on a file's row that say what the index holds of it. `chunked` says that a pass has looked at the text. `indexable` says that the index takes it. `encoded` says that the published index holds it.
- **Overlay**: the files whose `encoded` is false. `grep` and `search` read them directly, beside the index.
- **Fresh row**: the row of `vfs_fresh` that holds a small signature of an overlay file's text, so that a `grep` can skip a file that cannot match.
- **Replacement character**: U+FFFD, which stands for bytes that are not UTF-8.

## What the code does today

### A grep

- EXECUTED (damage probe): `grep` in `lines` mode raises `UnicodeDecodeError` where a served line or a context line holds a bad byte. The caller gets no answer for any file.
- EXECUTED: it raises the same error where every served line is clean, if `content` is among the columns. `_observe_hit` decodes the whole body (`grep.py:804`).
- EXECUTED: it answers with no warning where every served line is clean and `content` is not asked for. `count` and `files` answer too, since they decode nothing.
- EXECUTED: a line that holds an encoded surrogate is served as `needle \ud800`, and the answer then cannot be turned into JSON (`PydanticSerializationError`). The decode uses `surrogatepass` (`src/vfs/pattern_matching/grep.py:376`).
- EXECUTED ([the plan's probe](probes/plan_what_dev_does_today_output.md)): with a pending binary in scope `grep` says nothing, and `search` says `1 binary in scope is still pending a rendering and not searched; run refresh`.
- EXECUTED (pending probe): the rows a `grep` already fetches from the overlay hold every pending binary of its scope. The same function over them gives the record `search` gives, on SQLite and on Postgres 16, for a caller with hidden folders too. The number of statements does not change.
- EXECUTED (review probe): where the store keeps session folders, `grep` and `search` see different files. With one pending PDF beneath `/tmp` and one outside, the first scan of `grep` holds 2 pending rows, with the index and under `allow_scan`, and `search` says 1. `search` leaves `/tmp` out by its `index_bounds` (READ, `backend.py:825`), and `grep` does read there.
- EXECUTED (review probe): a PDF written beneath `/tmp` between a pass's render step and its chunk pass is stamped `encoded` while it still waits for its rendering. Only the second scan of `grep` holds it.

### A pass

| The text was damaged | `refresh` | `rebuild` |
|---|---|---|
| before any pass saw it | fails, and the file written after it stays out of the index | the same |
| after it was indexed | succeeds and does not read the text | fails while it builds, and no index is published |

EXECUTED (damage probe). The failure is `Could not decode to UTF-8 column 'content' with text ...`, raised by the driver. Every later pass fails in the same way until the file is written again.

- EXECUTED: a damaged rendering fails a later pass that meets a new file of the same bytes. The stage that lends a finished rendering reads it as text (`render.py:248`). The call raises.
- EXECUTED: writing the same healthy text again repairs a damaged text file, and the next pass takes it.
- EXECUTED: writing the same bytes again does not repair a damaged rendering. The write is unchanged, and `read` still warns.

### Where it can happen

- EXECUTED: Postgres 16 with a UTF-8 database refuses to store such bytes in a text column, by three routes. So a damaged text is met on SQLite, whose columns take any bytes.
- READ: vfs never stores such a text itself. `writes.py` takes `str`, and `accept_body` refuses an altered text that is not UTF-8 (`acceptance.py:514`). The bytes come from a disk fault, or from a program that writes to the file beside vfs.

### The refused file

EXECUTED: `tests/storage/database/test_fresh.py::TestGrepReadsOnlyWhatASignatureAdmits::test_a_refused_file_is_read_only_by_a_grep_that_can_match_it` passes. It counts the bodies fetched: none for a word the file lacks, one for a word it holds. The draft of 2026-12-23 is therefore built and tested, and this part adds nothing to it.

## The problem

One file with one bad byte stops the search of the whole store. A `grep` that touches it gives no answer about any other file. A pass that reads it publishes nothing, so every file written since then stays in the overlay, which grows with each day. The error names no file, so nobody can tell which one to repair.

The second fault is silence. A `grep` over a folder of new PDFs answers "no match" when it has read none of them. `search` says so over the same folder.

## Decisions

### 1. One function says whether a stored body is UTF-8

Decided 2026-12-25: `integrity.py` gains a public function beside the words that `read` uses, because the pass, the render stage and `grep` must agree with `read` about which bytes are UTF-8.

```python
def strict_text(body: str | bytes) -> str | None:
    """*body* as text, or None where its bytes are not UTF-8; a str is answered as it is."""
```

- It decodes with `body.decode("utf-8")` and catches `UnicodeDecodeError`.
- A `str` passes as it is. A driver has decoded it already.
- `_UNDECODABLE_RENDERING` loses its underscore, since `grep.py` uses it.
- A missing body is `None` before this function is called. Each caller handles that case first, as it does today.

### 2. A line is decoded with replacement characters, and never raises

Decided 2026-12-25: `_RustMatcher.hit_lines` decodes a line of a `bytes` body with `errors="replace"` in place of `surrogatepass`. A `str` body keeps `surrogatepass`, because the matcher encoded it itself with that rule (`_as_bytes`, `src/vfs/pattern_matching/grep.py:259`) and the line must come back as it was.

- Python's own rule decides how many replacement characters stand for a run of bad bytes. `\xff` gives one, and `ed a0 80` gives three.
- `start`, `end` and `number` are line numbers and do not change. The match runs over the stored bytes, before any decode, so which files match does not change either.
- A healthy body reads the same under both rules.
- The decode stays on the worker thread, where it is today.
- `MatchSpan` keeps its four fields. A fifth field that says "this line was replaced" was considered. It would change every user of the type: the manual's grep, the worker hop, the oracle and their tests. Decision 3 learns the same fact without it.

The precedent is the overlay half of `search`, which already replaces bad bytes in its previews (`search.py:998`).

### 3. A grep warns once for each file whose served text was damaged

Decided 2026-12-25: in `lines` mode, for each file that has a hit, `grep_rows` decides as follows. It needs the strict decode in two cases only: `content` is to be served, or a served line holds U+FFFD.

```python
altered = any("\ufffd" in content for _s, _e, _m, content in row)
whole = strict_text(text) if carry_content or altered else None
damaged = whole is None and (carry_content or altered)
```

- **Where `damaged` is true**, one record joins the answer:

  `classified(ErrorKind.unavailable, path, severity=Severity.warning, retryable=False, detail=...)`

  The detail is `UNDECODABLE_TEXT` where the row's `render_status` is null, and `UNDECODABLE_RENDERING` otherwise.
- **A healthy file may hold U+FFFD** as a character of its own. It decodes strictly, so it gets no warning.
- **A damaged file whose served lines are clean gets no warning** when `content` is not asked for. The answer holds nothing altered, and finding out would cost a decode of every body that has a hit.
- **`content` of a damaged file is `None`.** Its lines are still served. `_observe_hit` takes the decoded text as an argument in place of decoding it. The populated mask does not change, so the field reads as asked for and empty. `read` serves a damaged rendering in the same way: `content` is `None` and a warning stands beside it (`integrity.py:238`). A whole body with replacement characters in it would be the more dangerous answer, since a caller can write it back and lose the original bytes.
- **The path is the one the row is reported under**: the row's own path, or `trash_path_of(path)` in the trash view, which is what `reported_rows` gives the row (`descent.py:569`).
- **`count` and `files` warn of nothing.** They serve no text. Whether a file matched, and how often, is exact over its bytes.
- **Nothing cuts the list.** There is at most one record for each row answered, and none without a row.
- **The byte budget is charged as today**, by the stored size, before the decode.

The answer's `success` stays true, since a warning is no failure. A served `grep -r` prints each record once on standard error as `grep: PATH: warning: ...` and its exit status does not change (READ, `src/vfs/shell/invocation.py:377`).

### 4. A grep counts the binaries that wait for a rendering, with the function search calls

Decided 2026-12-25: `grep_rows` calls `unrendered_records` once, over the rows its scans admitted, because the plan rules one function and one wording for both verbs.

- **Both scans are counted.** The rows are the `admitted` rows of the first `entries_for_scan` call (`grep.py:389`) and of the second, for bodies the index never takes (`grep.py:420`), each after the gates. Both scans are already limited to what the caller may read, so the count names no hidden file. No row is in both, since the first reads rows that are not `encoded` and the second rows that are. Where the first scan reads everything, the second does not run.
- **`exact`** is true only where each scan that ran was judged whole and did not overflow, the second was not left out for want of room (`room` at 0 with directories in `kept_out`, where the first scan did not read everything), and the deadline stands. Under `allow_scan` with a pattern the index cannot narrow, or under an inverted match, the first scan reads everything and the second never runs (READ, `grep.py:418`), so nothing was left out and a first scan that fills the budget exactly is still exact.
- **The two verbs count alike over what both read.** `search` never reads beneath `/tmp` where the store keeps session folders, and `grep` does. So `grep` counts a binary that waits there and `search` does not. Everywhere else the two numbers are equal while neither scan is cut. Under a cut each is a floor and says so, and the floors may differ, since the scans of `grep` have only the budget its index side left.
- **The trash view counts nothing**, as in `search`.
- **Where no scan was consulted** for want of budget there is no count. The answer then already holds the `truncated` record that says so.
- **A skipped first scan hides no pending binary.** It is skipped only when no file waits for the index. A pending binary waits for it, but for one beneath `/tmp` that a pass has stamped `encoded`, and the second scan holds that one.
- **All three output modes** get the record, since it is about files not searched.
- A pending binary has no fresh row, so the signature filter never removes it from the scan (EXECUTED, pending probe).

**The column.** All three fetches ask for `render_status`: `_entries_for_docs` and both `entries_for_scan` calls. It goes in a set of its own, `read_columns = fetched | {"render_status"}`. `fetched` stays what the caller asked for, because it also makes the row's projection and mask.

**The order of the records**: those of today, then the pending count, then the damaged files in path order.

### 5. A pass reads bodies as bytes and decodes them on the worker

Decided 2026-12-25: the three reads of a pass select the body through `raw_content(content.c.content, profile)`: the dirty rows of `chunk_dirty` (`indexing.py:444`), the scan of `build_epoch` (`:555`) and the posting scan of `_delta_scans` (`:1073`). The driver then decodes nothing and cannot fail. `build_epoch` and `_delta_scans` gain a `profile` argument for it.

**In the chunk pass.** `_assess_and_split` calls `strict_text` once for each row and hands the text to `_plan_entry` as an argument beside the row.

- `_PlannedEntry` gains `damaged: bool`. A damaged row plans no split and no links, asks for no parse, and is not `indexable`.
- `_gather` appends the `(entry_id, version)` of a damaged row to a new list `_ChunkWork.damaged` and returns. It adds nothing to `flips` or `resplit_ids`. Going through `_gather` keeps the rule of the cut: a row past the cut belongs to the next slice.
- A row with no body keeps today's treatment.

**In the build.** `_feed_docs` takes the bodies as fetched, decodes each on the worker, feeds the healthy ones and returns the row ids of the damaged ones.

- `_post_epoch` keeps a map from row id to `entry_id` for the rows in its current feed. It removes each damaged entry from `covered` after the feed, and returns the damaged `(entry_id, version)` pairs beside `covered`.
- `build_epoch` and `build_delta` keep them in a new field `damaged` of `RebuildState` and `DeltaState`. The field is assigned and never appended to, since a build that met a rival runs again from the start. `build_delta` assigns it before its early return for nothing posted.
- The word index is built from `covered` or `posted` alone (READ, `indexing.py:561` and `:607`), so a damaged file enters neither index.
- `_doc_size` is unchanged: `len` of the bytes is the true size.
- The fallback of `_feed_docs` for a lone surrogate stays. It serves a `str` body.

There is one decode for each body read, as today. It moves from the driver's thread to the worker.

### 6. A damaged text is stamped as looked at and not indexable, and what the index kept of it goes

Decided 2026-12-25: one function in `indexing.py`, `retire_damaged`, does all of it in the transaction that is open. It indexes nothing in the file's place. Indexing the text with replacement characters was considered and not taken: the index would hold words that the file does not.

```python
class Retired(NamedTuple):
    """The files a transaction took out of the index because their stored text is not UTF-8."""
    texts: int
    renderings: int
    paths: list[str]

async def retire_damaged(
    session: AsyncSession, tables: VFSTables, profile: DialectProfile,
    parameter_budget: int, membership_budget: int, pairs: list[tuple[str, int]],
) -> Retired: ...
```

With no pairs it answers at once and sends nothing. Its `paths` holds at most `DAMAGED_PATHS_KEPT` of them (decision 8). Otherwise:

1. `_flip_flags` over the pairs, guarded on the version as every flip is, sets the columns of the table.
2. A select over the ids, in chunks of `membership_budget`, reads `entry_id`, `path`, `render_status` and whether the file's row of `vfs_blobs` exists, of those that landed: `chunked`, not `indexable`, `chunk_source_hash` null, and live.
3. The rows of `vfs_chunks` and of `vfs_fresh` of those ids are deleted, in the same chunks.
4. The renderings among them whose bytes are stored are put back to wait, as decision 7 says.

| Column | Value | What goes wrong otherwise |
|---|---|---|
| `chunked` | true | the next pass reads the file again, and every pass warns |
| `indexable` | false | the builds take the file up again |
| `encoded` | false | a file an older index held would be taken as indexed, and `grep` would never look at it |
| `indexed_epoch` | null | a later refresh would take the old postings as the file's own |
| `chunk_source_hash` | null | see below |
| `link_source_hash` | null | the links of the repaired text would be taken as already read |
| `chunk_generation`, `link_generation` | today's ordinary stamps | the next rebuild would take the file as made under an older generation and read it again |

**The chunk hash must go.** EXECUTED (stamp probe): the same healthy text is written again and a refresh runs. With the hash kept, the pass concludes that the chunks still stand, leaves the file with no chunk, and `search` does not find it. With the hash cleared, the file has its chunk and is found.

**The chunk rows must go.** The vector half of `search` ranks chunks, and an old chunk would be served as the file's present text.

**The fresh row must go.** Its signature is of the text the file had. EXECUTED (stamp probe): with the row kept, `grep quagga` misses a word that stands in the damaged body. With the row gone, the body is read and the word is found. A missing row is slow and never wrong (READ, `fresh.py`). A signature of the damaged bytes was considered and not taken: the row would then claim to belong to a text it was not made from.

**The old postings stay until the next build of a whole index.** No answer rests on them: both verbs take an indexed file only while its `encoded` is true (READ, `search.py:640`), and a whole build leaves the file out.

**The extracted links stay.** They are the references of the last text that could be read. The next write of the text replaces them. Removing them would change `traverse` because of one bad byte.

`retire_damaged` is called in two places.

- **In `chunk_dirty`**, directly after the flips, with `work.damaged`.
- **In `publish_epoch` and `publish_delta`**, before the pointer moves, with `state.damaged`. A publish that loses its race rolls the stamps back with everything else.

`_refresh_phases` publishes when `state.kept or state.posted` (`maintenance.py:678`). The condition gains `or state.damaged`. A delta with nothing posted has no epoch, and `publish_delta` handles that today.

**What clears the stamp.** A write of the text sets `chunked` to false, as every write does, and the next pass takes the file (EXECUTED). A new chunk generation makes the next `rebuild` read it again. A `rebuild` with neither does not try again (EXECUTED: `rebuild` twice over a stamped file, once with other work to do, both succeed and leave the stamp).

**Until then the file is still found.** It is in the overlay, so `grep` and the word half of `search` read its stored bytes (EXECUTED).

### 7. A pass makes a damaged rendering again

Decided 2026-12-25: for a file whose `render_status` is not null and whose bytes are stored, step 4 of decision 6 also sets `render_status` to `pending`, sets `render_source_hash`, `render_generation`, `render_detail` and `render_units` to null, and deletes its row of `vfs_content`. The next pass then renders the file from its bytes.

**One file is never put back: one whose row of `vfs_blobs` is missing.** Its own bytes cannot be rendered, so unless a healthy twin of the same bytes lends its text (READ, `render.py`, `render_rows`), each pass would say that one binary is pending and to run it again, and the damaged text that `grep` can still search would be gone (EXECUTED, review probe). The select of step 2 outer-joins `vfs_blobs` on its key and reads that key, never the bytes. A row without it is left out of step 4. The file keeps its damaged text under the stamp of a damaged text, `grep` still reads it (EXECUTED, review probe), and `read` of its bytes reports them missing. It counts under `renderings`. The next write of other bytes brings it back.

The plan rules that the stamp is cleared by a write of the text. That cannot work here. Nobody writes a rendering, and writing the same bytes again changes nothing (EXECUTED, damage probe). A stamp alone would leave the file unread for good, although vfs holds the bytes to make it from.

- EXECUTED (stamp probe): after this state is set by hand, `search` answers `1 binary in scope is still pending a rendering`. A refresh renders the file, and `grep` finds its word.
- It cannot go round for ever. Every text a renderer gives is cleaned of lone surrogates before it is stored (READ, `src/vfs/rendering/seam.py:231-242`), and what vfs writes from such a `str` is UTF-8. A text the engine will not take lands as `failed` (READ, `maintenance.py`, `_land`).
- It is not done in the same pass. The render stage is over when the chunk pass meets the body. The record says that the next pass does it.

**The lender.** `cached_renderings` selects the lent text through `raw_content` and gets it through `strict_text`, in one `call_offloaded` for the rows it read. A donor whose text is damaged lends nothing: its key is left out of the answer, and the new file is rendered from its own bytes. The donor itself is not touched there. It is met by a later pass that reads its text.

### 8. A pass answers one record for all the damaged files it stamped

Decided 2026-12-25: one record for a pass, because a store with ten thousand damaged files must not answer ten thousand records.

```python
classified(
    ErrorKind.unavailable,
    severity=Severity.warning,
    retryable=False,
    detail="3 stored bodies are not UTF-8: a text stays out of the index until it is written again, "
           "and a rendering is made again by the next pass where the file's own bytes are stored",
    data={"leg": "text", "reason": "not_utf8", "texts": 2, "renderings": 1, "paths": ["/a.md", "/b.md", "/c.pdf"]},
)
```

For one file the detail begins `1 stored body is not UTF-8:`.

- **`path` is the first path** of the list, as for the refused chunks. Part 2's filter replaces a hidden one.
- **`paths` holds at most 4,096**, the first met. The constant `DAMAGED_PATHS_KEPT` in `indexing.py` holds the number, which is the bound of the list of refused chunks. `texts` and `renderings` count all. The files past the bound are stamped and are not named by any later pass. `read` with `verify` still names each one.
- **One value collects them.** `DamageMet`, a small dataclass in `indexing.py`, has `add(retired)`, which sums the two counts and keeps the first paths, and `records()`, which answers the one record or none. `MaintenanceContext` gains a field `damage: DamageMet = field(default_factory=DamageMet)`. `_maintenance()` (`backend.py:1948`) builds one context a pass, so each pass starts with an empty one. `_chunk_slices`, `_gram_phases` and `_refresh_phases` add to it.
- **Only committed stamps are counted.** `chunk_dirty` writes what a slice retired to `cursor.next_retired`, set to nothing at its start as the other `next_*` values are. `_chunk_slices` adds it to `context.damage` beside `cursor.adopt()`, after the commit. `publish_epoch` and `publish_delta` write theirs to `state.retired`, assigned and never appended to. `_gram_phases` and `_refresh_phases` add it once the publish has succeeded. A transaction that ran again is counted once.
- **The record joins the answer at the outermost place**: in `rebuild`, on what `_rebuild_phases` answered, and in `refresh`, on what `_refresh_phases` answered, before `_embedded` in both. It goes after the errors already there. So a pass whose later phase answers a failure still names the files beside the failure. No later pass would, since the files are stamped.
- **It is appended with `result.model_copy(update={"errors": [*result.errors, *context.damage.records()]})`**, and only where there is a record. `with_notes` is not used: it builds an answer of `ops` and `errors` alone, so it would drop the `rendering` report, and it puts the notes first (READ, `maintenance.py:298-302`).
- **Where a phase raises**, `rebuild` and `refresh` add nothing that reaches the caller. A read of the embed step can raise a driver's error after the publish has committed (EXECUTED, review probe: `rebuild` raised and its file was already `chunked` and `encoded`). The catch of part 2's decision 10, in `DatabaseStorage.rebuild` and `refresh`, then appends the record to the refusal: `refused(verb, classify_failure(...), *context.damage.records(), answer=Maintenance)`. Each of the two methods keeps its context in a local, made before the `try`. A pass either answers or raises, so the record is given once.
- **A later pass says nothing** of a file already stamped.

The record's `leg` follows the grammar record (`"leg": "grammar"`), so a host tells the two apart by one key.

## Cost

| Decision | Multiplier | What is added |
|---|---|---|
| 2 | a hit line | nothing |
| 3 | a `lines` hit | one scan of each served line for U+FFFD. A strict decode only where one is found, or where `content` is served and is decoded today |
| 4 | a `grep`, about 150,000 verb calls a day in all | no statement; one short column on fetches already made; one walk of at most `SCAN_TIER_BUDGET` rows in memory, which the two scans share |
| 5 | an index visit, 11,000,000 a day | no statement; the decode moves from the driver to the worker |
| 6, 7 | a damaged file met | nothing at all when a slice or a publish has none |
| 8 | a pass | at most 4,096 paths in memory |

**Statements for `n` damaged files in one transaction**, with `m` the membership budget: the flips of `_flip_flags`, then `ceil(n/m)` for each of one select and two deletes, and for `r > 0` renderings `ceil(r/m)` for each of one update and one delete. Each is chunked, so none grows with the batch. The select's join to `vfs_blobs` is one seek of its key a damaged file.

**On the slice that meets the damage** nothing else changes. The stamps are written in the transaction the slice already holds, so no lock is held longer for a store with none.

**Each stamped file costs a body** in every `grep` whose scope holds it, because it has no fresh row. That is the price of a true answer, paid by the damaged files alone until they are repaired.

**A repaired text is embedded again.** Its old vectors went with its chunk rows, so each repair costs the provider that one file.

**Per corpus**: nothing. A `rebuild` with no other work reads no body today and reads none after this.

## Left as it is

- **`search` gives no warning for a damaged file.** It finds the file through the overlay, and its previews hold replacement characters (EXECUTED, stamp probe). The plan gives this part the records of `grep` alone.
- **`read` keeps its answers**: an error for a damaged text, a warning for a damaged rendering, `salvage` for the text that can be saved.
- **A damaged chunk row**, of a file whose body is healthy, still fails every `rebuild` that has work to do, at the word build, and the failure names no file (EXECUTED, review probe). It also fails each `search` that serves the chunk; `grep` and a `refresh` of other files are not touched (EXECUTED). `read` does not find it, since it checks the body (EXECUTED). Writing the same text again does not help: its chunk hash still stands, so the old rows are kept (EXECUTED). A different text, or a new chunk generation, makes the rows again. No part takes this case yet: the word build is part 4's file, the embed step part 3's, and the plan gives this part neither. It is named in "Choices to confirm".
- **A pass that ends with no answer names nothing.** That is a process that dies, a cancelled call, and the refused connection that part 2 leaves raised. A slice or a publish whose commit is in doubt adds nothing to the record either, though its stamps may have landed. The files are then out of the index and unnamed, `grep` and the word half of `search` still find them, and `read` names each one.
- **A second scan left out for want of room** adds no `truncated` record where the first scan filled the budget exactly (READ, `grep.py:417-418`). It is so today.
- **A file that was damaged after it was indexed** is noticed only when a pass reads its text. A `refresh` does not, and nor does a `rebuild` with no work. Its postings stay, so `grep` still finds it by its old words and reads the stored bytes. `read` with `verify` is the check of a whole store.
- **A text whose bytes were altered and are still UTF-8** is not noticed by `grep` or a pass. That is the hash, which `verify` checks.
- **A file with no stored body at all** is skipped by `grep`, as today. `read` reports it.
- **Binaries that failed to render or that no renderer takes** are not counted. A further pass would not change them. `search` leaves them out too.
- **Raw bytes are never matched by `grep`.** A test holds that departure from GNU (`tests/shell/test_programs.py`, `test_a_served_grep_leaves_out_a_body_stored_as_bytes`).
- **The oracle matcher** keeps its strict rule. The parity tests hold no damaged body, and its regular expressions run over text, where a bad byte has no place.

## Tests

Each new test is written first and seen failing. A damaged body is made with the statement that `_plant_text_bytes` in `tests/storage/database/test_integrity.py` uses. That helper moves to `tests/support/integrity_contract.py` as `plant_text_bytes`, and takes any storage. These tests run on SQLite, since Postgres refuses the bytes. The count tests run on both engines.

**The matcher**, in `tests/pattern_matching/test_grep.py`, class `TestVerifyAndMatchTexts`:

- `test_a_line_of_a_damaged_body_comes_back_with_replacement_characters[ff]`, `[surrogate]`: first failing. The body is `bytes`. The contents are `needle \ufffd` and `needle \ufffd\ufffd\ufffd`; the span and number are those of the healthy line.
- `test_a_str_body_with_a_lone_surrogate_keeps_it`: passes before and after.

**The verb**, in `tests/storage/database/test_grep.py`, a new class `TestDamagedBodies`:

- `test_a_damaged_line_is_served_with_one_warning[overlay]`, `[indexed]`: first failing. Two damaged lines in one file give one record. Its kind, severity, path, message and `retryable` are compared whole. A healthy file beside it is answered.
- `test_a_damaged_context_line_warns`: the hit is clean and the context line is not.
- `test_a_clean_hit_in_a_damaged_file_says_nothing`, and `test_count_and_files_say_nothing[count]`, `[files]`.
- `test_content_of_a_damaged_file_is_none_and_its_lines_are_served`.
- `test_a_healthy_file_that_holds_a_replacement_character_gets_no_warning`.
- `test_an_answer_over_an_encoded_surrogate_turns_into_json`: `model_dump_json` returns.
- `test_a_damaged_rendering_is_named_in_the_words_of_read`: the message equals the one `read` answers for the same file.
- `test_a_grep_and_a_read_of_a_changed_text_each_say_what_they_saw`: for a text whose bytes changed, `grep` says it is not UTF-8 and `read` answers the hash.
- `test_the_warning_for_a_deleted_file_names_its_trash_address`: a `grep` of the trash view. The record's path equals the row's.

**The count**, one contract for both engines:

- `tests/support/storage_contract.py`: `test_grep_counts_the_pending_binaries_in_its_scope_until_a_pass_settles_them[lines]`, `[count]`, `[files]`. First failing. The record equals the one `search` answers in the same scope. The storage keeps no session folders.
- `tests/support/grants_contract.py`: `test_hidden_pending_binaries_never_reach_a_grep_count`.
- `tests/storage/database/test_trash.py`: `test_a_trash_view_grep_reports_no_pending_count`.
- `tests/storage/database/test_grep.py`: `test_a_pattern_read_by_scan_counts_pending_binaries_too` (`allow_scan`), `test_a_scan_cut_by_its_budget_counts_at_least` (`exact` is false), and `test_the_pending_count_sends_no_statement`: the statements of one call are counted with the number of pending binaries at 0 and at 50, each over a store whose overlay is not empty, and are equal.
- `tests/storage/database/test_grep.py`, over a storage after `keep_session_folders()`: `test_a_pending_binary_beneath_tmp_is_counted_by_grep_alone[index]`, `[allow_scan]`, with one binary there and one outside (2 against 1); `test_a_pending_binary_already_stamped_encoded_beneath_tmp_is_counted`, whose row is set by hand, with no other file awaiting the index; and `test_a_second_scan_left_out_for_want_of_room_makes_the_count_a_floor`, with `SCAN_TIER_BUDGET` lowered to the rows of the first scan (`exact` is false).
- `tests/storage/database/test_grep.py`, over the same store: `test_a_scan_of_everything_that_fills_its_budget_exactly_is_exact[allow_scan]`, `[invert_match]`, with `SCAN_TIER_BUDGET` lowered to the number of files the scan reads. `exact` is true and the message does not say "at least".
- `tests/shell/test_programs.py`: `test_a_served_grep_prints_its_warnings_and_keeps_its_exit_status`. A pending binary and one match give the line on standard error and exit status 0; with no match the status is 1.

**The pass**, in `tests/storage/database/test_indexing.py` and `test_refresh.py`, each a new class `TestDamagedBodies`:

- `test_a_pass_stamps_a_damaged_text_and_indexes_the_rest[rebuild]`, `[refresh]`: first failing. The whole record is compared. The healthy file written after it is `encoded`. The seven columns of decision 6 are read back. The file has no chunk row and no fresh row.
- `test_a_text_damaged_after_its_chunks_were_made_is_stamped_by_the_build[rebuild]`, `[refresh]`: first failing. A file is indexed and then damaged. For `rebuild` a second file is written, so that the build has work. For `refresh` the test sets `encoded` to 0 and `indexed_epoch` to null on the row, so that the delta posts it. In both the chunk pass does not read the file and the build does. The file is in neither index, and its old word is not answered by the vector half.
- `test_a_refresh_that_finds_only_damage_publishes_the_stamp`.
- `test_a_second_pass_says_nothing_and_reads_no_damaged_body`: the bodies that reach `_assess_and_split` and `_feed_docs` are counted. The file is in neither.
- `test_the_same_text_written_again_is_split_and_found`: `search` and `grep` answer it, and it has its chunk rows. This is the test that fails where the chunk hash is kept.
- `test_a_new_chunk_generation_reads_it_again`.
- `test_a_grep_finds_a_stamped_file_by_a_word_it_got_with_the_damage`: this fails where the fresh row is kept.
- `test_a_write_that_races_the_stamp_wins[rebuild]`, `[refresh]`: the build meets the damage, as in the test above, and the file is written at `before-publish`, where the pass holds no transaction. The stamp misses, the file stays to be chunked, and no record names it. In the chunk pass no write can come between on SQLite, whose slice holds the writer: a write at `before-chunk-split` ends as a conflict (EXECUTED, review probe). The guard there is the one that every flip has.
- `test_a_lost_publish_leaves_no_stamp_and_no_record`.
- `test_a_pass_that_fails_later_still_names_what_it_stamped[answered]`, where a later phase answers a failure, and `[raised]`, where the embed step's read of the stored identity raises a driver's error. Each answer holds the failure and the record once.
- `test_the_record_keeps_the_rendering_report`: a pass that renders one file and meets a damaged one answers both, and `rendering` equals that of a pass with no damage.
- `test_a_damaged_row_past_the_cut_waits_for_the_next_slice`.
- `test_the_record_names_at_most_its_bound_and_counts_all`: `DAMAGED_PATHS_KEPT` is lowered to 2, over three files.
- `test_a_pass_with_no_damage_sends_the_statements_it_sent`: counted on both engines.
- `test_many_damaged_files_are_stamped_in_chunks`: the membership budget is lowered, and the statements are the formula of the Cost section.

**The renderings**, in `tests/storage/database/test_render.py`:

- `test_a_damaged_rendering_is_put_back_and_made_again_by_the_next_pass`: the first pass's record has `renderings` 1; after the second, `read` answers the text with no warning.
- `test_a_damaged_rendering_with_no_stored_bytes_is_stamped_and_not_put_back`: its row of `vfs_blobs` is deleted. `render_status` and the row of `vfs_content` stay, `renderings` is 1, `grep` finds a word of it, and a second pass says nothing.
- `test_a_damaged_donor_lends_nothing`: first failing. A second file of the same bytes is rendered, and the renderer is called once more.

**The rights**, in `tests/base/test_index_passes.py`, which part 2 makes: `test_a_pass_names_no_damaged_file_the_caller_may_not_read`. One damaged file stands beneath a folder posed `none` and one beside it. The caller's dumped answer holds the second path, not the first and not its folder's name, and `texts` is 2.

**Tests that change:**

- `tests/base/test_index_passes.py::test_a_drivers_text_reaches_the_system_actor_alone[damaged_body]`, from part 2, makes a driver's failure out of a damaged body. There is none after this part. The case becomes `[damaged_chunk]`: the bytes are planted in `vfs_chunks.content` of a file whose `encoded` is set to 0, and the word build's driver raises.
- `tests/storage/database/test_indexing.py`: the doubles of `_feed_docs` in `TestPostingBatches` return what the real one returns. `test_feed_docs_falls_back_on_lone_surrogate` stays.
- `tests/support/plan_store.py`: the double of `_delta_scans` passes its arguments on and needs no edit. The plans it records gain a cast in the select list and no other term.
- Any test that asserts `errors == []` on a `grep` with a pending binary in its scope gains the record. A search of the tests by name found none; the build runs `tests/storage/database/test_grep.py`, `test_fresh.py`, `test_trash.py`, `test_render.py` and `tests/shell/test_programs.py` to be sure.

## Scope

**In:**

- `src/vfs/pattern_matching/grep.py`: the decode in `hit_lines`.
- `src/vfs/storage/backends/database/integrity.py`: `strict_text`, and the public name of the second phrase.
- `src/vfs/storage/backends/database/grep.py`: decisions 3 and 4.
- `src/vfs/storage/backends/database/indexing.py`: decisions 5, 6 and 7, and the fields of decision 8.
- `src/vfs/storage/backends/database/maintenance.py`: the field `damage`, the way of the record, and the condition of the publish.
- `src/vfs/storage/backends/database/backend.py`: the record in the catch that part 2 makes.
- `src/vfs/storage/backends/database/render.py`: what `cached_renderings` reads.
- The docstrings and pages of the section below, and the tests above.

**Out:**

- The lease, the transactions of a slice, and taking the split out of SQLite's writer: part 5 of the other half.
- The word index's own reads (`lexical.py`): part 4. The embed step (`embed.py`): part 3.
- The filter of a pass's records by the caller's rights: part 2, built before this.
- How a pattern is parsed and compiled: part 8.
- Pages of `grep`, and which of its records repeat on a later page: part 10.
- A damaged chunk row, in the word build, the embed step and the texts that `search` serves: no part has it. It is named in "Choices to confirm".
- A warning from `search` for a damaged file it previews: no part has it. It is named in "Choices to confirm".
- Any change to the Rust crate, a table, an index options hash or a stored format. There is none.

## What the docs must say

- **`grep`** (`src/vfs/base.py`, the docstring), after the paragraph on indexes: "A stored text that is not UTF-8 is served with replacement characters, and one `unavailable` warning names the file; its `content` is `None`. Files that are not text and wait for a rendering are not searched, and one warning counts them, those beneath `/tmp` that the caller reaches among them."
- **`SupportsRebuild`** (`src/vfs/storage/protocol.py`): "A stored text that is not UTF-8 stays out of the index and out of nothing else: the pass names it in one warning and goes on. It is taken again when it is next written, or by a `rebuild` under a new chunk generation. A rendering that is not UTF-8 is made again by the next pass, where the file's bytes are stored."
- **[What an Index Pass Returns](../../documentation/reference/python-api/results.md)**: a paragraph after the one on parses. It gives the record's kind, severity and the five keys of its `data`, the bound of 4,096 paths, and the way to repair a text: write it again.
- **[The shell's reference](../../documentation/reference/shell.md)**, where it describes a verb's warning: the example "that binaries in scope are still pending a rendering" is now true of `grep` as well as of `search`. The sentence on `grep` gains the damaged file.
- **The docstrings of `chunk_dirty`, `build_epoch`, `build_delta` and `cached_renderings`** each gain one sentence on a damaged body.

## Earlier decisions this reverses

- **One raised error for a damaged line.** The draft of 2026-12-04 on scan greps offered an error for the file as one way. A warning is taken, as the plan rules, since the hit is true.
- **A damaged rendering waits for a write.** The plan's ruling for part 9 names one stamp, cleared by a write of the text or a new chunk generation. For a rendering, decision 7 replaces it.
- **One number for both verbs.** The plan says that the two verbs cannot differ. They share the function and the words, and decision 4 lets `grep` count what waits beneath `/tmp`, which `search` never reads.
- **`surrogatepass` on a stored line.** It made an answer that cannot be turned into JSON.
- **Part 2's test of a damaged body** as a driver's failure, as the Tests section says.

Nothing under `context/` is reversed.

## Not checked

- No saved probe of this part runs `retire_damaged` as code. The saved ones write its end state by hand and run today's code over it. The second round of the review built decisions 5 to 8 in a throwaway copy and ran `rebuild` and `refresh` on SQLite, and found them to hold; that prototype was not kept, and it left out decisions 1 to 4, part 2's catch and Postgres. That the record survives a raised phase rests on part 2's catch, which is not built.
- A Postgres database whose encoding is not UTF-8, such as `SQL_ASCII`, was not run. There the driver decodes and may raise. What vfs says of such a database is not part of this spec.
- Postgres versions other than 16 were not asked whether they refuse the bytes.
- That a new chunk generation makes a damaged chunk row again is INFERRED from the rule that re-splits every file under it.
- How `copy` treats a damaged body was not run.
- The new plan of `_delta_scans` with a cast in its select list was not compared with the pinned one. INFERRED: a cast in the select list changes no access path.
- The generic floor was not run. It fetches `str` and has no fresh rows; the two deletes find nothing there.

## Choices to confirm

1. **A damaged text is not indexed.** The other side indexes it with replacement characters, so the index finds its healthy words. Side taken: nothing false is stored, and the overlay still finds the file.
2. **A damaged rendering is made again by the next pass.** The other side stamps it as a text is stamped, and leaves it until the bytes change or a new chunk generation comes.
3. **A grep warns only where the text it serves was altered or left out.** The other side warns for every damaged file that matched, in all modes, at the price of a decode of each matching body.
4. **`content` of a damaged file is `None` in a grep.** The other side serves it with replacement characters.
5. **One record a file in a grep, one record a pass.** The other side gives a grep one record with a list.
6. **`search` stays silent about a damaged file it previews.** The other side gives it the warning of `grep`, and one more part a change to `search.py`.
7. **The links found in the last good text stay** until the text is written again. The other side removes them with the chunks.
8. **A pass names at most 4,096 damaged files**, and no later pass names the rest.
9. **A damaged chunk row still stops a `rebuild`**, and a `search` that serves it. The other side reads the chunk rows as bytes in the word build and in `search`, and splits the file again when one is damaged. Side taken: left out, since it changes `lexical.py`, which is part 4's, and `search.py`. It can be added later and changes no answer that is given today.
10. **`grep` counts the binaries that wait beneath `/tmp`, and `search` does not.** The other side leaves them out of both, so the numbers are always equal and `grep` is silent about files it was asked to search. Side taken: each verb counts what it reads.

## One line

A file whose stored text is not UTF-8 costs one warning in the `grep` that serves it and one in the pass that leaves it out, and `grep` counts the binaries it could not yet search.
