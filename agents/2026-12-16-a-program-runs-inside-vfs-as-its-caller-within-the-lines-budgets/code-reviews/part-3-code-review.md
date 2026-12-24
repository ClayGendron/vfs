# Code review of "A program reads the caller's files, and each file call is a verb judged as the caller"

2026-12-22, round 1. A fresh review of one commit, `42ad08e2`, against [part 3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) with its `## Built` section, whose [spec review](../reviews/part-3-spec-review.md) stands at "Fit to build", and [the plan](../plan.md). The tree was a detached worktree, clean at the commit before and after. The method is five lenses in order, each finding tried against its own refutation, then the Security lens. The box was 40 minutes and was not used up. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning alone.

EXECUTED at the commit: `tests/programs/test_caller_files.py`, `tests/programs/test_caller_files_runs.py` and `tests/lint/test_code_shape.py`, 136 passed on three workers with a full program store. `ruff check`, `ruff format --check` and `ty check` are at zero over `src/vfs/programs`, `tests/programs` and `tests/support/caller_files.py`. Nine throwaway scripts, three added tests and 31 mutations were run outside the tree. The whole suite, the engine legs, `scripts/ci.sh` and `scripts/docs.sh check` were not run.

## Scope

- `42ad08e2` Let a program read its caller's files, each file call a verb judged as the caller.
- 7 files, 1,673 lines added and 8 removed: `src/vfs/programs/caller_files.py`, the docstring of `src/vfs/programs/__init__.py`, one rung of `LAYERS`, two test files, one test support module, and the spec.

## Acceptance criteria against evidence

- Decisions 1 to 3, by handle, mounted once at `/`, read-only: met. `test_the_mount_is_read_only_at_the_root`, `test_no_module_imports_the_bare_name_mount_from_wasiverse`, EXECUTED. The class was read against `HandleFileProvider` and its adapter (`python/wasiverse/_types.py`, `_handle_mount.py`); every method, keyword and answer shape agrees.
- Decisions 4 to 6, a step and a row beneath the `exec`, and no stamp from a later window: met. `test_each_file_call_is_a_step_and_a_row_beneath_its_exec`, `test_a_later_window_leaves_no_stamp`, EXECUTED.
- Decisions 7 and 8, one verb and one charge for each call that needs the store: met. The counts were equal in every test and every run by a real program that counted both. EXECUTED.
- Decisions 9 to 11 and 13, the open, the window and the four held: met. The tests of the first section, EXECUTED. A text file and a bytes file of 100 MiB cost 100 and 101 `read` calls and held 1 MiB; 20 opens held 4 MiB. EXECUTED.
- Decision 12, every window from the version the open saw: met for the storages vfs ships, `test_a_file_changed_between_windows_answers_estale`, EXECUTED. Not met for a storage that names no version and no hash (M1). One half of the rule has no test (L1).
- Decision 14, a page is one `ls`, and the trash is a tree: met for `/trash`, whose listing was right for 60 random sets of deleted files at five page sizes, 300 listings, EXECUTED. Not met for the trash of a mount (H1).
- Decisions 15 to 18, `stat`, the handle's record, `close` and `readlink`: met. EXECUTED. That the record keeps `vid` has no test (L1).
- Decisions 19 to 22, the errno table, nothing else of a refusal, the evidence, and no exception for a refusal: met. The 25 rows are pinned one by one. EXECUTED.
- Decisions 23 to 27, paths and bodies: met. `test_the_roots_reserved_names_answer_as_the_verbs_do`, `test_a_path_vfs_refuses_answers_einval_or_enametoolong`, EXECUTED.
- Decision 28, four coroutines: met. `test_only_the_four_calls_that_ask_the_store_are_coroutines`, EXECUTED.

## Findings, most severe first

- **H1 (Adversarial and Contract: breach). The trash of a mount lists one name once for each file deleted below it, so a program that walks it reads the same files many times.** `src/vfs/programs/caller_files.py:329`. The names of a page are made a tree only where the folder is `/trash` itself. `ls` of the trash address of a mount, `/trash/data` for a mount at `/data`, also answers rows at every depth, so decision 14's sentence "`/trash` alone lists rows deeper than its children" is wrong. EXECUTED on a file system with a second storage mounted at `/data`:
  - 600 files deleted below `/data/logs/d`: the provider listed `/trash/data` as 256 names, all of them `logs`, and `node`'s `readdirSync` gave 256 entries with 1 distinct.
  - 20 files deleted below `/data/logs`: `rg -c needle /trash/data` printed 400 lines for 20 files with 401 `read` calls, and so did `rg` over `/trash`. `du -s /trash` answered 108 where 32 is right. The cost is up to 256 walks of one folder, so a walk that should end is ended by part 5's counts.
  - `/trash/data` with `/src`, `/src-old/a.py`, `/src.txt` and `/src/old.py` deleted gave `src` twice at 1, 2 and 256 names a page.
  - **The fix**, EXECUTED on a copy: at line 329, `if is_face_trash_path(folder):` in place of `if folder == TRASH_VIEW:`, with `is_face_trash_path` imported from `vfs.paths` (`src/vfs/paths.py:805`) in place of `TRASH_VIEW`. An ordinary folder in the trash has its children in order, so the rule changes nothing there. With it, the three cases above gave 1 name, 20 lines with 21 `read` calls and 32, and three names; the 91 tests of the file and the 300 random listings passed.
  - **The test**, seen failing at the commit and passing with the fix: mount `InMemoryStorage()` at `/data` with `add_mount(..., parents=True, authority=SYSTEM)`, store and delete `/data/src/old.py`, `/data/src/older.py`, `/data/src-old/a.py` and `/data/src.txt`, then delete `/data/src`. For 1, 2 and 256 names a page, the sorted names of `pages("/trash/data", most)` are `[("src", "dir"), ("src-old", "dir"), ("src.txt", "file")]`.
  - **The text**: decision 14's third point begins "**`/trash`, and the trash of a mount such as `/trash/data`, list rows deeper than their children, and each is given as a tree, each name once.**" The docstring of `readdir_page` says "`/trash`, and the trash of a mount beneath it, lists what was deleted at every depth". `## Built` states the departure.
- **M1 (Contract: breach). A file of a storage that names no version and no hash is read mixed from two bodies.** `src/vfs/programs/caller_files.py:418`. The pin compares `(None, None)` with `(None, None)` and always holds. The storage protocol lets a host mount a storage of its own with the read family alone (`src/vfs/storage/protocol.py:12`), and neither field is promised there. EXECUTED: a mounted storage whose 2 MiB file changed from `x` to `y` between two windows, with another `updated_at`, gave `xxx` and then `yyy` with no refusal and no evidence. The module's docstring says that no program reads a body mixed from two versions. It is Medium because the two engines vfs ships always give both fields.
  - **The fix**, EXECUTED on a copy, where the same run answered `ESTALE` and the 91 tests passed: line 418 becomes `if not _is_the_opened(opened, row):`, and this joins the internal helpers:

    ```python
    def _is_the_opened(opened: OpenHandle, row: EntryRow) -> bool:
        """Whether *row* is of the body *opened* saw, by its time and size where a storage names no version and no hash."""
        if row.version is None and row.content_hash is None and row.size_bytes is not None:
            return opened.version is opened.content_hash is None and (
                (row.size_bytes, mtime_ns(row.updated_at)) == (opened.size, opened.mtime_ns)
            )
        return (row.version, row.content_hash) == (opened.version, opened.content_hash)
    ```
  - A test goes with it, seen failing at the commit and passing with the fix: a provider with `alter=_changing("read", version=None, content_hash=None)` opens a file of two windows and reads the second; the file is then rewritten at one size, and once the first window has been read again the second answers `ESTALE`. Decision 12 gains one sentence. A storage that gives no version, no hash and no time cannot be told apart, and the sentence says so. An answer in the Disposition that states the limit in decision 12 and in the module's docstring, with no code, also closes this.
- **L1 (Tests: surviving mutants). Two clauses have no test.** `src/vfs/programs/caller_files.py:418` and `:491`. EXECUTED: with `version` left out of the pin, and with `vid` left out of the handle, every test of the file passed. Neither hands a program a wrong body today, since one hash is one body, but decision 12 names the version, and part 4's guard rests on both. The test, seen passing at the commit and failing with the first mutation: open a file of `WINDOW_BYTES + 9` bytes, check `made.files._handles[handle].vid == row.vid`, write `"y"` and then the first body again, and find `ESTALE` at `WINDOW_BYTES`.

## Lenses

### Contract

- The spec's decisions, the docstrings of the module and wasiverse's protocol were read beside the code. The errno table, the columns, the ranges, the cursor's form and the two departures under `## Built` agree with it. The two breaches are H1 and M1.
- Close-out ledger. Clean: `open`, `read_at` inside a window, `stat_path`, `stat_handle`, `close`, `sync`, `set_flags`, `readlink`, the write half, `errno_of`, `mtime_ns`, `evidence`, and the listing of `/`, `/bin`, `/dev`, `/mcp`, mounts and the folders above them, where every name listed answered `stat` with the kind listed. Checked from the spec's "Not checked": the write half's `EROFS`, by its test. Not checked: Postgres, and a file moved between two windows.

### Scale

- No statement is built here. Every verb call names one path. A listing of 10,000 names is 40 `ls` of 256. EXECUTED.
- Memory is four windows, whatever is open: 100 MiB read by windows held 1 MiB, and 20 opens held 4 MiB. EXECUTED. `evidence` stopped at 100 facts and one rollup after 500 refused opens. EXECUTED. The cursor of the trash holds only names that begin one another, at most 255 of them. INFERRED.
- 2,000 `stat` of absent paths took 10 s on SQLite with other work on the machine, kept nothing, and were charged one by one, so part 5's count bounds a stream of them. EXECUTED.
- No lock or transaction is held across a file call. READ.
- Close-out ledger. Clean: growth by batch, memory and query shape. The one cost that grows wrongly is H1's. Postgres was not reached.

### Tests

- 31 mutations of the module, each run against `tests/programs/test_caller_files.py`. Two that change what the spec says survived, and are L1. Killed: the authority dropped from the `stat`, the `ls` or the later window; the pin without the hash; a charge skipped; a charge made once for a loop of pages; the least recently used window not touched, not dropped, or not forgotten at `close`; a stat miss kept and a stat refusal lost; the listing cut short; the trash's key past a folder; the mount made writable; and the rest of the page, window and errno rules.
- The tests count verbs and charges and read no clock. The one wait bounds a hang.
- Close-out ledger. Clean: every rule of the module but H1, M1 and L1. The listing of the trash had no case with a mount, which is how H1 passed.

### Ownership

Layer map: `vfs.programs` on rung 6, `vfs.programs.caller_files` on rung 18; adds `vfs.paths`, `vfs.result_errors`, `vfs.shell.host_components` and `vfs.shell.invocation` to rung 18; ladder changed: `LAYERS` gains `vfs.programs.caller_files` on rung 18.

Size: `src/vfs/programs/__init__.py` 13 to 14, `src/vfs/programs/caller_files.py` 0 to 547; allowlist unchanged.

- The refusal log, the rule of a stat miss and the router's protocol are the shell's and are used, not copied. The errno table stands beside the shell's table of host errors (`src/vfs/shell/invocation.py:57`), which speaks another vocabulary and is coarser; the spec chose a table of its own.
- What is a trash address is `vfs.paths`' to say, and H1's fix asks it there.
- Close-out ledger. Clean: both touched modules of `src/vfs`.

### Adversarial

- Real programs over the provider, EXECUTED: `jq`, `rg`, `awk`, `sqlite3` on a database of 2.4 MB, `perl`, `node` with an import, `du`, and the suite's one Python script as three callers. Every answer was right outside H1, no run recorded a fault, and no handle was left open.
- Two worlds that differ only in files the caller holds nothing at, 26 paths each asked by three calls, with a listing where a folder opened, for a caller with grants, one with none and one with no name. The paths held `..`, a no-break space, a composed and a decomposed letter, names of 255 and 256 bytes, a name below a file, `/trash` and `/.vfs`. The answers and the kept facts were equal at every path hidden from the caller. EXECUTED.
- A run cancelled inside a `read` cancelled the verb and left no handle and no held window. EXECUTED. wasiverse's own `timeout_s` does not end a wait on a provider's call: a run with 1 s to live and a `read` that never answered ended only when its task was cancelled. EXECUTED. Part 5 already puts its deadline around the awaited call, so this is a note.
- Tried and refuted: a path with a lone surrogate raises `UnicodeEncodeError` from `errno_of` when a method is called directly, but wasiverse refuses such a name with `EILSEQ` before the provider is asked (READ, `crates/wasiverse-wasi-p1/src/path.rs`, `resolve_guest_path`).
- Close-out ledger. Clean: paths, page sizes, handles, cancellation, eviction and evidence. Not reached: two runs at once over one file system.

## Security

The method is `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder.

- The boundary: a program, untrusted code, supplies paths, offsets, cursors and handles; the controls are the caller's rights, postures and policies inside each verb; the sink is the storage. A second boundary is the errno and the listing, by which a program could learn what its caller may not.
- Blocks read: Access control, Resource and file handling, Business logic, Feature abuse and data leakage, Obvious things.
- `rejected`: a second path to storage. The module calls `read`, `stat` and `ls` and nothing else, each with the authority fixed at its making. READ, and each dropped authority was caught by a test.
- `rejected`: a climb or an odd spelling that reaches past a grant. `/work/..` followed by a no-break space does climb, as it does for the caller's own verb, and is judged at the path it names. EXECUTED.
- `rejected`: an existence oracle by errno, listing or evidence. EXECUTED in the two worlds above.
- `rejected`: a handle kept across a revoke. The held window still answers, as the spec says, and the next window is `ESTALE` and the next page `ENOENT`. EXECUTED.
- `rejected`: a refusal's text or a host path shown to a program. Only an `Errno` is returned. READ, and no program run printed one. EXECUTED.
- `confirmed`, low: H1 lets a small folder of deleted files cost up to 256 walks, bounded by the run's charge.

## Standards checks

- *Tests first*: the red of H1's and L1's tests was seen, the first at the commit and the second under its mutation. The commit's own red was not reproduced.
- *The constitution*: Articles 2 to 4 hold, and Article 5 but for M1, since a read is one view of one body and the module is a caller of the public verbs and adds no way to the storage; no primitive of Article 1 is added or changed.
- *The production posture*: holds. No engine is assumed, no statement grows, no cap is designed, and numpy is not used.
- *The patterns standard*: one record with slots, one table for the errnos, and refusals as values.
- *Tooling*: `ruff check`, `ruff format --check` and `ty` at zero over the touched files; no `assert`; imports at the top; no spec or part number in a comment or docstring.

## Disposition

2026-12-22, on the working tree above the commit.

- H1: fixed. `readdir_page` asks `is_face_trash_path`, so the trash of a mount is a tree. `test_a_listing_of_a_mounts_trash_is_a_tree` was seen failing at 1, 2 and 256 names a page before the change. Decision 14, the docstring and `## Built` say so.
- M1: fixed. `_is_the_opened` compares the size and the time where a storage names no version and no hash, also where the row gives no size. `test_a_file_with_no_version_and_no_hash_is_held_to_its_size_and_time` was seen failing before the change. Decision 12 states what is left: a storage that gives no time either.
- L1: fixed. `test_a_file_put_back_as_it_was_is_another_version` fails with `version` left out of the pin, and with `vid` left off the handle.

## Verdict

Does not land yet: H1, the trash of a mount is listed with one name many times over, closed by the one-line change and its test; and M1, the pin that holds for any body where a storage names no version, closed by the helper and its test or by a stated limit.

## Round 2

2026-12-22, round 2, the last. The three findings of round 1 were read again at `da58bd41`, in a detached worktree clean at that commit. The commit also holds part 4, the write half, which has a review of its own and was not read here beyond what the read half now calls. EXECUTED, READ and INFERRED mean what they mean above.

### The findings of round 1

- **H1 is closed.** `readdir_page` asks `is_face_trash_path` (`src/vfs/programs/caller_files.py:635`). EXECUTED, the scripts of round 1 again: 600 files deleted below one folder of a mount at `/data` make `/trash/data` one name in 2 `ls` calls, where it was 256; `rg` over 20 deleted files prints 20 lines with 21 `read` calls, where it was 400 with 401; and `du -s /trash` answers 32, where it was 108. The 300 random listings of `/trash` and the listings through two mounts gave each name once, and every name answered `stat`. `test_a_listing_of_a_mounts_trash_is_a_tree` fails at 1, 2 and 256 names a page with the old condition put back.
- **M1 is closed.** `_is_the_opened` (`:1374`) compares the size and the time where neither the row nor the handle names a version or a hash. EXECUTED: the mounted storage that gave `xxx` and then `yyy` now answers `ESTALE` and leaves the fact in `evidence`. `test_a_file_with_no_version_and_no_hash_is_held_to_its_size_and_time` fails with the fallback taken out and with the time taken out. Two halves of the helper have no test, which is L2.
- **L1 is closed.** `test_a_file_put_back_as_it_was_is_another_version` fails with `version` left out of the pin, and with `vid` left off the handle. EXECUTED, both mutations.

### New finding, from the fix of M1

- **L2 (Tests: surviving mutants). The size, and a row that gives no size, have no test in `_is_the_opened`.** `src/vfs/programs/caller_files.py:1379` and `:1380`. EXECUTED: with the size left out of the comparison, and with `row.size_bytes` used where it is `None`, every test of `tests/programs/test_caller_files.py` passed. The code is right in both cases. The second case of the M1 test is called `unsized` but keeps its size, so the Disposition's words "also where the row gives no size" are held by no test. The test below passes at the commit and fails with either mutation, EXECUTED; `HELD_WINDOWS`, `WINDOW_BYTES` and `_changing` are already in the file.

    ```python
    async def test_a_file_with_no_version_is_held_to_what_its_storage_gives(fs: AsyncVirtualFileSystem) -> None:
        """Guards a file with no size taken as changed, and one with no time read on at another size."""
        await put(fs, "/work/a.txt", "abc")
        unsized = Provider(fs, alter=_changing("read", version=None, content_hash=None, size_bytes=None))
        handle = await unsized.opened("/work/a.txt")
        for _ in range(HELD_WINDOWS):
            await unsized.opened("/work/a.txt")
        assert await unsized.files.read_at(handle, 0, 9) == b"abc"
        await put(fs, "/work/big.txt", "x" * (WINDOW_BYTES + 9))
        untimed = Provider(fs, alter=_changing("read", version=None, content_hash=None, updated_at=None))
        handle = await untimed.opened("/work/big.txt")
        await put(fs, "/work/big.txt", "y" * (WINDOW_BYTES + 10))
        assert await untimed.files.read_at(handle, WINDOW_BYTES, 9) is Errno.ESTALE
    ```

### The text, and the read half

- Decision 12 states the fallback and its limit, a storage that gives no time either. Decision 14 and the docstring of `readdir_page` name the trash of a mount. `## Built` states both and names the tests. Each agrees with the code. READ.
- The read half behaves as it did. EXECUTED: `jq`, `rg`, `awk`, `sqlite3`, `perl` and `node` gave the answers of round 1 with no fault and no handle left open, and the two worlds that differ only in hidden files gave equal answers and equal kept facts at every hidden path. `sqlite3` and `perl` each ask one or two `stat` more than before, since the mount can now be written, which is part 4's.
- EXECUTED at the commit: `tests/programs/test_caller_files.py`, `tests/programs/test_caller_files_runs.py` and `tests/lint`, 167 passed on three workers. The whole suite, the engine legs and Postgres were not run.

### Verdict of round 2

Lands: H1, M1 and L1 are closed, and L2 is a Low whose test is given.

## Disposition of round 2

2026-12-22. L2 is applied as given: `test_a_file_with_no_version_is_held_to_what_its_storage_gives` is in `tests/programs/test_caller_files.py`. No third round is run; the two rounds this review allows are spent.
