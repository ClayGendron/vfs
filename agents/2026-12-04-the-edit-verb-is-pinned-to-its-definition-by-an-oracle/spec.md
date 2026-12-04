# The edit verb is pinned to its definition by an oracle

A draft, written on 2026-12-04. It is not reviewed, and nothing of it is built. It is the `edit` half of [the derived-verbs spec](../2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/spec.md), cut from that spec on 2026-12-04 so that its `tree` half lands first, whole on its own; decisions 5 to 9, 15 and the `edit` row of decision 16 of that spec's earlier draft are restated here against `dev` at `bd9bc4d1`. The vid series it rested on (`origin/every-row-carries-a-vid`, `origin/write-requires-a-vid`, `origin/edit-requires-a-vid`) is merged on `dev` (READ: `f115f05a`, "the vid and kernel-store landings reach dev"), so every shape below is cited at `dev` and nothing waits on a branch.

## The outcome wanted

A reader of the test suite finds one readable definition of `edit` in terms of the verbs it is derived from, and a test on every engine leg that goes red when a storage's own `edit` departs from it.

- `edit` of a file returns what a `read` of the file, the same edits applied to the text through the shared edit semantics, and a `write` that requires the vid the read returned would return: the same status, version, body, media type and refusal kind, for a caller who holds the verb's own rung, `read_write`.
- The composition, given a rival write of another body between its read and its write, is refused `conflict` and leaves the rival's body.
- The two places where the composition answers other than the native `edit` are pinned as differences by named tests, and never compared as parity.

## Builds on

- [The derived-verbs spec](../2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/spec.md), built: `tests/support/oracles/derived.py` holds the `tree` oracle, and `tests/support/derived_contract.py` holds `DerivedContract`, mixed into the three conformance classes of `tests/storage/test_conformance.py`. This spec adds a second function to that module and rows to that mixin.
- [The vid spec](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built on `dev`: the seam's `write` and `edit` take `if_vids: Mapping[Path, VidOrAbsent]` (`src/vfs/storage/protocol.py:203`, `:216`); `edit` judges a required vid after the miss and before every other judgment of the row (`src/vfs/storage/backends/database/writes.py:1441-1444`); the mark `ABSENT` (`src/vfs/vid.py:33`); one constructor `vfs.results.stale_vid(path, version, vid)` (`src/vfs/results/envelope.py:308`).
- The shared edit semantics: `vfs.storage.editing.edited_entry` (`src/vfs/storage/editing.py:30`).
- The native edit: `edit_rows` (`src/vfs/storage/backends/database/writes.py:281`) admits every live target at the verb's rung before anything else (`admit_targets(session, "edit", ...)`, `:315`), then the miss, the required vid, the bytes refusal (`_binary_target`, `:1217`), the edits, and stages the update with the row's own `mime_type` and `owner_id` (`:1460-1461`).

## Decisions

1. **The oracle is `edit` in `tests/support/oracles/derived.py`, an async function over the storage seam.** Its steps, in order: `read(path)` at the authority, a refusal being its answer; the vid required is the given `if_vid`, or the read row's `vid`, and when it is not the read row's vid the answer is `stale_vid(path, row.version, row.vid)` with the edits not applied (`ABSENT` is never a vid, so it is always refused here); a row with `source == "bytes"` is `wrong_kind`; `edited_entry(path, kind=row.kind, content=row.content, edits=edits)`, a `ResultError` being its answer; the entry carries the read row's `mime_type`; a `between` callable, when given, is awaited; then `write(entries=[entry], if_vids={path: required})` at the authority, whose `Result` is the answer. Reason: the vid judged before the body follows the native order; a read of a bytes file returns its rendering, which written back would turn bytes into text; a replacing `write` with no `mime_type` stores none, where `edit` keeps the row's.

2. **`edit` and its oracle are compared on two files of identical history in one storage.** Compared: `success`; each result row's `status`, `version`, `kind`, `size_bytes` and populated mask; each result row's `vid` equal to the vid a `stat` of its own path returns afterwards; each file's `content`, `content_hash`, `mime_type`, `source` and `version` from a `read` afterwards; each refusal's `kind`, its path the side's own file, and for `conflict` its `data["version"]` equal and its `data["vid"]` the `stat` vid of its own file. Reason: a vid is minted from the entry id, so two files never share one.

3. **The cases, at the system actor unless named.** Two edits in sequence (`updated`, version 2); a later edit misses (`invalid`); the result holds a NUL (`invalid`); `old` equals `new` (`invalid`); two edits restore the body (`unchanged`, version 1); `replace_all` (`updated`); a caller-set `text/markdown` kept (`updated`); a bytes file (`wrong_kind`); a directory (`wrong_kind`); a missing path (`not_found`); a deleted file (`not_found`); the read's vid given (`updated`); a stale vid with an edit that would miss (`conflict`); `ABSENT` over a file (`conflict`); callers holding `read_write` (`updated`), `read` (`permission_denied`), `list` (`permission_denied`) and nothing (`not_found`) on the directory. The three vid rows and the four text-and-kind rows run again at the `read_write` holder. Reason: these are the native pins of `tests/support/storage_contract.py:820-850` and `:3381`, and of `tests/support/vid_contract.py:334-399`, and the four rungs below and at the verb's.

4. **The rows that require a vid, and the rows refused for the text or the target's kind, run only at callers who hold `read_write`.** Reason: the native `edit` judges rights before the vid and before the text; the oracle's `read` passes at `read`.

5. **The oracle, given a rival write of another body between its read and its write, is refused `conflict`**, with `data` naming the rival's row, and a read afterwards returns the rival's body. Reason: that is what a guarded composition means.

6. **Two differences are pinned as counted facts and never compared.** `test_below_read_write_the_native_edit_refuses_before_it_reads_the_text`: at a caller holding `read`, the native `edit` answers `permission_denied` for an edit that misses, a NUL result, a bytes file and a directory, where the oracle answers `invalid`, `invalid`, `wrong_kind`, `wrong_kind`, and every target stays at version 1. `test_the_oracle_answers_unchanged_to_a_rival_that_wrote_the_body_it_carries`: a rival that wrote the very body the oracle carries leaves the oracle `unchanged` at the rival's version, because a `write` drops an equal body before it compares a required vid. Reason: no verb of the seam judges a write's rights, or a vid against an equal body, without writing; an oracle that answered as the native `edit` does would need such a call.

7. **No code under `src/` changes.** Reason: every shipped backend answers `edit` natively; a composed `edit` in the router is [unit 179-10](../2026-11-25-a-backend-that-lacks-a-derivable-verb-is-still-served-it/spec.md)'s, held to this oracle only inside decision 4's claim.

## Tests

In `DerivedContract`, on the memory, SQLite-file and Postgres legs: `test_edit_equals_read_then_a_guarded_write`, parametrized over decision 3's rows; `test_the_oracle_refuses_a_rival_write_between_its_read_and_its_write`; and the two tests of decision 6. Each is seen red by a mutation of the oracle: drop the vid step, the bytes step or the media-type step, or pass no `if_vids` to the write.

## Not checked

- None of the decisions above was run against `dev` at `bd9bc4d1`; the earlier draft's probes ran on `dev` at `27f3d24d` with `if_versions` in place of `if_vids`, and are not repeated here.
- Whether a `stat` returns the same vid a `write` result row carries on every leg, which decision 2 compares; `tests/support/vid_contract.py:168` pins one vid from every verb.

## Choices to confirm

none: each choice is carried over from the derived-verbs spec, where its earlier draft took a side and the review of 2026-12-04 recorded the side not taken; a review of this draft rules them again.

## One line

A readable oracle defines `edit` as a read, the shared edits and a write that requires the read's vid, and conformance rows on every leg hold the native `edit` to it at a caller who holds `read_write`, with its two known differences pinned by name.
