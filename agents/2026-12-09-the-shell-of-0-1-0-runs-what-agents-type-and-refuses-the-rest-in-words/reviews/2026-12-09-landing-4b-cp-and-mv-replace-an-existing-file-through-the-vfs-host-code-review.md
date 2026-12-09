# Code review: cp and mv replace an existing file through the vfs host (2026-12-09)

Scope: `8ca78ef7..9b1752f9` on `wt/file-ops`, two commits: `bf9fc3ff` (failing tests) and `9b1752f9` (the change). Surface: `_Host._mutate`'s copy and move branch, the new `_Host._replace` and `_REPLACING` in `src/vfs/shell/host.py`, the `executable` parameter on `Router.write` in `src/vfs/shell/invocation.py`, `tests/shell/test_occupied_targets.py`, one paragraph of `documentation/reference/shell.md`, and six decisions dated 2026-12-09 in `agents/2026-11-22-shell-file-operations/spec.md`. The findings of `2026-12-09-landing-4b-file-commands-validate-operands-code-review.md` are not repeated.

Time box: 30 minutes, started 10:55 EST; the review closed at about 11:10 with every lens run. Not reached: a deadline firing inside the fallback (judged by reading `_within` only), a mount with `deny_ops`, a mount point or `/dev/null` as the target, and the Postgres leg.

## Disposition

1, fixed in `781d995c`. `_replace` writes the row as it was read, `data` when set, else `content`, with no decode. `test_a_bytes_row_lands_byte_for_byte_and_stays_bytes` covers every byte value, a NUL body and a bytes row that is valid UTF-8, for `cp` and `mv` on both storages, and asserts the target is a bytes row; `test_a_text_row_stays_text` holds the text side. The NUL and UTF-8-bytes cases failed before the fix.

2, fixed in `781d995c`. `test_a_replacement_is_judged_as_the_caller_where_the_transfer_reaches_the_target` runs under posture `none` with `add` on the target's directory and the target written by the system actor: `cp` with read on the source, and `mv` with `read_write` on the source, the one shape found where `move` answers `exists` first (shapes tried for the source: read, add, contribute, read_write; for the target's directory: read, add, contribute). Both expect `Permission denied` and both files kept. Under the mutation that runs `_replace` as the system actor, applied from a backup copy and restored from it, all four cases failed; restored, they pass.

3, fixed in `fc24710f` and `781d995c`, reversing the decision that the machine sends nothing new. The machine marks a `copy` or `move` with `replace` only onto a file it saw and accepted; the mark crosses the wire, where a request without it reads as unmarked, and the binding; the host replaces only on a marked request, and the reference host refuses an unmarked one onto a file with `Exists`. No recorded case changed. Pinned by `test_a_target_that_appears_after_the_look_is_kept` (`cp -n`, `mv -n`, `cp -i` answered `n`, `cp`, `mv`, each `File exists`, status 1, the appeared target and the source kept), `a_transfer_onto_a_file_it_saw_is_marked_and_no_other_is`, `cp_ri_marks_only_the_files_it_replaces`, `the_reference_host_replaces_a_file_only_on_a_marked_transfer`, and the wire tests `every_request_reads_back_as_itself` and `a_transfer_without_the_replace_mark_reads_as_unmarked`. The Python race tests failed before the host change; the Rust tests did not compile before the field existed.

4, accepted. The spec and the reference page say a spent budget between the write and the delete ends the line first, with both files standing.

5, accepted. `_replace`'s docstring states that the whole body is held once, as a `cat` of the file holds it, uncounted against the reading bound, and names a replacing transfer in the storage as the direction. No cap is added.

## Verdict

Does not land yet. The rights hold: every probe of a grant shape found the fallback judged as the caller, and no caller read, changed or deleted through `cp` or `mv` what the `read`, `write` and `delete` verbs refuse it. Three things stop the landing. A binary file whose bytes decode as UTF-8 and hold a NUL cannot be copied or moved onto an existing file, though it copies to a fresh name. The spec's rights decision has no test that would fail if it were broken: the fallback made with the system actor's authority passes all 50 tests. And `cp -n`, `mv -n` and `cp -i` now overwrite a target that appears between the machine's look and the verb, where before this change the verb's `exists` refusal kept it; closing that needs the machine to say that a replacement was accepted, which goes against the decision that the machine's requests do not change, so it is a decision to make, not a fix to apply.

## Findings

### 1. Medium, EXECUTED: a binary body that holds a NUL and decodes as UTF-8 is refused on replacement

What a caller sees: with `/w/a` written as `data=b"a\x00b"` and `/w/b` an existing file, `cp a fresh; echo st=$?; cp a b; echo st=$?` prints `st=0`, then `st=1` and `cp: cannot create regular file 'b': Invalid argument`; `mv a b` prints `mv: cannot move 'a' to 'b': Invalid argument`. Both files keep their bytes, so nothing is lost, but bash replaces `b`. Same on the in-memory storage and SQLite.

Cause: `_replace` turns the row back into bytes (`row.data if row.data is not None else (row.content or "").encode()`) and hands them to `_body`, which decodes any UTF-8 as text; the router refuses text with a NUL. The same round trip turns a bytes row whose bytes are valid UTF-8 (`data=b"abc\n"`) into a text row at the target, so a replacement changes the target's representation where `copy` to a fresh name keeps it.

Smallest fix: write the source row as it was read, `{"data": row.data}` when `row.data is not None`, else `{"content": row.content or ""}`, with no decode, and add the NUL body to `test_a_binary_body_lands_byte_for_byte`.

### 2. Medium, EXECUTED: the rights decision is pinned by no test that reaches the fallback

The decision "each call of a replacement ... is judged against the caller's rights like any other; none is made with more authority than the caller's" has three tests, `test_a_replacement_the_caller_may_not_make_leaves_both_files[cp /rw/a /ro/b | mv /rw/a /ro/b | mv /ro/a /rw/b]`. In each, the transfer verb refuses with `permission_denied` before it looks at the target, so the fallback never runs. Mutation, applied from a backup copy and restored from it: `fs, who = self.fs, type(self._authority).system()` in `_replace`. `uv run pytest tests/shell/test_occupied_targets.py -n 2`: 50 passed.

Grant shapes where `copy` answers `exists` and the fallback is the first thing judged, found by calling the verbs directly as a named caller under posture `none`: read on the source and `add`, `contribute` or `read_write` on the target's directory. `move` answered `permission_denied` in every shape short of `read_write` on the source. Through `cp`, the shapes behave as the verbs do: `add` on the target with the target owned by another is refused (`cp: cannot create regular file '/d/b': Permission denied`, both files kept); `add` with the target owned by the caller replaces it, by the owner floor; `contribute` replaces it, as `write` would.

Smallest fix: add the `add` shape (read on the source, `add` on the target's directory, the target written by the system actor) to the rights test, expecting `Permission denied` and both files kept; with the mutation above it fails. A second case where the caller may write the target but not read the source cannot reach the fallback, since `copy` refuses `permission_denied` when the source is only listed.

### 3. Medium, EXECUTED: `-n` and a declined `-i` no longer hold against a target that appears after the machine's look

What a caller sees: a target `c` that comes to exist between the machine's `stat` and the `copy` verb (simulated by wrapping `fs.copy` and `fs.move` to write `/w/c` first) is overwritten. `cp -n a c` exits 0 with `c` holding `a`'s body; `mv -n a c` exits 0, `c` replaced and `a` gone; `cp -i a c` with `n` on standard input asks nothing and replaces. Same on both storages. Before this change the verb's `exists` refusal kept the target and `cp` exited 1.

GNU closes the same window: `cp` opens a destination it found absent with `O_CREAT|O_EXCL`, and `mv -n` renames with `RENAME_NOREPLACE`, so neither overwrites a target that appeared (READ, from coreutils' design, not run in the oracle container). On the reference deployment many callers share one mount, and a `cp -n` used as a guard by one agent against another's write is the case `-n` exists for.

Cause: the host cannot tell a replacement the machine accepted from a target the machine never saw; the `copy` and `move` requests carry `source` and `target` only. The spec decides the replacement is the host's alone, "with no change to what the machine sends".

Smallest fix, which needs that decision reopened: the machine marks a `copy` or `move` request as accepting a replacement only when it saw the target and `-n` or `-i` let it through, and `_replace` runs only on that mark; an unmarked `exists` keeps today's refusal. If the decision stands, the window belongs in the reference paragraph beside the two-call `mv`.

### 4. Low, EXECUTED: the budget ending between the write and the delete is not reported in `mv`'s words

With `limits={"verb_calls": 6}`, `mv a b` replaces `b`, keeps `a` and ends the line with status 137 and `bash: the line stopped at its verb_calls budget of 6`. No file is lost and no body is partial; every budget from 1 to 8 left either both files as they were, both with `b` replaced, or the move done. The spec says a failure after the write "is reported in `mv`'s words"; a spent budget ends the line before `mv` can speak, as it does for every program. A sentence in the spec saying so is enough.

### 5. Low, READ: the whole source body passes through the host's memory, uncounted

`_replace` reads the source's whole body and, for text, holds the decoded string and the bytes at once, where `copy` to a fresh name moves no body through Python. A 64 MiB source replaced its target correctly (EXECUTED). The body is not counted against `READING_BYTES`, the bound the host keeps for the bodies opens hold. This is the profile of a `cat` of the same file, so it is a note: the docstring could say the replacement costs the body's size in memory, once finding 1 removes the decode.

## What holds

Same-file forms are refused by the machine before any request: `mv a a`, `mv a ./a`, `mv a /w/a`, `mv a ../w/a`, `mv a /w/./a`, `mv a b/../a`, `cp a ./a`, `cp a /w//a`, each `are the same file`, exit 1, both files kept. Two mounts of one SQLite file cannot alias a file into a replace-then-delete: a transfer across mounts answers `invalid`, never `exists`. A trashed row at the target is replaced. Empty, Latin-1, CRLF and 64 MiB bodies land byte for byte. Under the mutation that runs the fallback on any refusal, `mv /ro/a /rw/b` fails its test, so the `exists` gate is pinned. Mutations of the bit (`None` for both verbs, the source's for both), of the delete (dropped, moved before the write) and of the directory branch each fail a test, by reading the tests against the mutation. `src/vfs/shell/host.py`'s new lines and branches are all reached by `tests/shell/test_occupied_targets.py` alone (`--cov`, project config: lines 842 to 846 and `_replace` absent from the missing list). The call counts match the spec: one `copy`, `read` and `write` for `cp`; one `move`, `read`, `write` and `delete` for `mv`. `_replace` draws each call through the metered `self.fs`, so the budget counts them.

## Security lens

The fallback reads with `read`, writes with `write` and deletes with `delete`, each as the line's authority through the metered router; no call is made with more authority, and no grant shape probed (read, list or none on the source; add, contribute, read, list or none on the target; anonymous under postures `read`, `contribute`, `read_write`; the owner floor) let a caller do through `cp` or `mv` what those verbs refuse it. `cp` now succeeds where the `copy` verb alone would refuse an occupied target to a `contribute` caller, which widens nothing, since `write` already lets that caller replace the file. The residual risk is finding 3, a guard flag that no longer guards under a race.

## Probes run

Throwaway scripts outside the worktree, run with `uv run python` in the worktree on the in-memory storage and SQLite: same-file aliases, two mounts of one SQLite file, fifteen grant shapes through `cp` and `mv`, the direct `copy` and `move` answer for five shapes, a `verb_calls` sweep from 1 to 8 for each verb, the `-n` and `-i` race, a trashed target, six bodies, a 64 MiB body. Two mutations of `src/vfs/shell/host.py`, each restored from a backup and the tree checked clean after. `tests/shell/test_occupied_targets.py` and `tests/shell/test_host.py` under `-n 2`.
