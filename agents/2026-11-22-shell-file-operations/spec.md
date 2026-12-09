# File commands validate operands and preserve occupied targets

Status on 2026-12-09. Already built before this date: `rm`'s refusal of an empty, `.` and `..` operand, `rm -i`, `-ri` and `-I` reading their answers from the line's standard input, every file program's options through the one `getopt`, `--update=WHEN` and no-clobber for `cp` and `mv`, `mkdir -m MODE` taking its value, and the refusal of `touch -r` and `touch -d` as invalid options before any operand is touched. Built on 2026-12-09 in `crates/vfs-shell/src/programs/files.rs`: `rm -r` refuses the root in GNU's preserve-root words; `rm` and `rm -f` report a failed lookup in place of reading it as absence, and `rm -ri` reports a child it could not look at and keeps its parents; `cp` and `mv` refuse an empty source or destination, a move of `.`, `..`, the root or a path ending in `/.` or `/..`, a directory into its own subtree, a directory over a file, a file over a directory and a moved directory over a non-empty one, in GNU's words and before any transfer; `cp -i` and `mv -i` ask before replacing and keep the target on a declined or missing answer, with GNU's precedence among `-f`, `-i` and `-n`; `-t` and `--target-directory` need a directory; `cp -ri` merges onto a directory that exists; a destination ending in `/` must be a directory; a failed lookup or listing of a target is refused, never read as absence. In `crates/vfs-shell/src/host/memory.rs`: a recursive copy refuses a file-over-directory or directory-over-file clash anywhere in the tree before it writes, and `mkdir -p` makes nothing beneath a file, whose name `mkdir` prints as GNU does. Tests: fifteen recorded cases under `tests/shell/cases/programs/cp-mv-rm-mkdir-touch/`, `crates/vfs-shell/tests/file_operands.rs` and `tests/shell/test_occupied_targets.py`. Left: `rmdir`, which the shell does not serve; GNU's wording inside a recursive copy that meets a clash (the memory host refuses the whole copy with `File exists`); `cp -u` and `mv -u` comparing times; `find` and `grep` reporting a failed listing, since the served `find` never lists; and the engine-leg acceptance checks on SQLite and PostgreSQL.

Decided 2026-12-09: an empty destination of `cp -r DIR ''` copies nothing and exits 1, where GNU copies the directory's entries into the working directory, because an empty operand must never widen to the working directory.

Decided 2026-12-09: `cp -r DIR DIR/sub` copies nothing and exits 1 with GNU's `cannot copy a directory ... into itself` line, where GNU copies until it meets its own copy, because a refusal before any effect leaves nothing half-made.

Decided 2026-12-09: a declined or unanswered `cp -i` or `mv -i` exits 1, as the pinned GNU coreutils 9.12 does; a line's standard input is empty unless the line gives one, so an interactive form declines as GNU does at end of input.

Decided 2026-12-09: the order of checks follows GNU: an occupant of the other kind is reported before a directory's own subtree; `-n` passes quietly over any occupant, a file onto a directory included, and `mv -n` over an empty name, while `cp -n` still reports a directory onto a file, as GNU 9.12 does.

Decided 2026-12-09: `cp -i` asks only about a file. Onto a directory that exists, `cp -ri` merges into it entry by entry and asks before each file that exists there; a declined or unanswered question keeps that file, the rest are copied, and the status is 1, as GNU 9.12 does. `mv -i` asks about a directory that exists, as GNU does.

Decided 2026-12-09: a lookup of the `cp` or `mv` destination, of the occupant of a target or of a `-t` directory that fails for any reason but absence is refused with `cannot stat` (`target directory` for `-t`) and the reason, before any transfer. A listing of an occupant directory that fails is refused with `cannot overwrite` and the reason. The typed lookup stays a private function of `programs/files.rs` beside `Prog::stat`: moving it into `Prog::stat` would change what every other program reads from a failed lookup, which is out of this change.

Decided 2026-12-09: a destination ending in `/` must be a directory before any transfer; a file there is `cannot stat 'b/': Not a directory`, and a missing one is `Not a directory` in each command's own words, as GNU 9.12 prints. An empty `-t` operand is not found.

Two orders differ from GNU 9.12 and are kept, since both keep the tree and exit 1: `cp -i a e` with `e/a` a directory reports the kind clash at once, where GNU first asks `overwrite 'e/a'?`; `mv d .` reports `cannot overwrite './d': Directory not empty`, where GNU reports that `'d' and './d' are the same file`.

Decided 2026-12-09: on the vfs host, `cp a b` and `mv a b` onto an existing file replace it, as bash does, because `cp template target` and `mv file.tmp file` are among the forms agents type most and a refusal with `File exists` makes the shell fail on them. The verbs keep their contract, `copy` and `move` never replace; the shell's `cp` and `mv` replace, built from verbs that do.

Decided 2026-12-09, reversing the decision that the replacement needed no change to what the machine sends: the machine marks a `copy` or `move` request with `replace: true` only where it looked, found a file at the target, the source is a file, and the replacement is accepted (no `-n`, `-i` answered yes). When the verb refuses a marked request with `exists`, `src/vfs/shell/host.py` reads the source's row as the caller and writes it over the target as the caller, as it was read (bytes as bytes, text as text), a plain replacing `write`, which is what `cp` does on a file system: the target keeps its identity and gains a version. An unmarked request the verb refuses with `exists` reports `File exists`. Reason for the reversal: `-n` is a promise to keep what is there, and GNU keeps it with `O_EXCL` and `RENAME_NOREPLACE` against a target that appears after its look; without the mark the host could not tell a replacement the machine accepted from a target it never saw, and a silent overwrite is worse than a refusal a caller can retry. The mark crosses the wasm wire as a `replace` field that a shorter request without it reads as unmarked, and the binding hands it to the host as `args["replace"]`. The reference host honours it: an unmarked copy or move onto a file answers `Exists`, a marked one replaces. A recursive copy merging into an existing directory sends its directory unmarked and keeps each host's behaviour: the reference host merges, the vfs host refuses it whole; under `cp -ri` each file the merge replaces after a yes is sent marked.

Decided 2026-12-09: `mv` onto an existing file is that write, then a `delete` of the source. A failure after the write leaves both files, never neither, and is reported in `mv`'s words with the verb's reason and status 1. The target is never deleted first. A `verb_calls` budget spent between the write and the delete ends the line first, with status 137 and the budget's words rather than `mv`'s; both files stand, the target already replaced.

Decided 2026-12-09: `cp` leaves the target's executable bit as it was, as GNU keeps an existing destination's mode; `mv` gives the target the source's bit, as a rename carries the mode. `write` takes the bit, so a replacement is one `read` and one `write` after the refused transfer, and a move adds one `delete`: three calls for `cp`, four for `mv`.

Decided 2026-12-09: only a file onto a file is replaced, since only such a request is marked. A refusal of the read, the write or the delete is reported in the program's words with that verb's reason. A directory onto an existing directory stays refused whole on the vfs host; merging it is left.

Decided 2026-12-09: each call of a replacement draws on the line's `verb_calls` budget and is judged against the caller's rights like any other; none is made with more authority than the caller's.

What the vfs host answers where the memory host differs, run on 2026-12-09 in `tests/shell/test_occupied_targets.py` on the in-memory storage and SQLite: `cp -r d e` onto an existing `e/d` is refused whole with `cannot create regular file 'e/d': File exists`, where the memory host and GNU merge. A file onto a file is replaced as on the memory host. No form lost data on either storage. The replacement holds the source's whole body in the host once, as a `cat` of the file holds it, uncounted against the reading bound; a replacing transfer in the storage would move none.

Draft implementation contract from the November 22, 2026 review of `cbda2721`.

Verified against `dev` at `5a823ea` and amended on 2026-11-22 (`agents/2026-11-22-shell-review/reviews/verification.md`). Every problem reproduced; the empty, `.` and `..` operands are the most serious finding of the review. The local decisions stand. The draft's identity-guarded removal, `guarded_remove`, `guarded_rmdir`, `if_object` and the snapshot bound before a `-I` prompt are withdrawn: a removal through the line's session is guarded by its stamps (`agents/2026-11-22-the-session-remembers-what-it-read/`), and a prompt's answer is read from the line's own standard input, so the window between the prompt and the delete is the one plain `rm` has. No fallback for a host without guarded removal remains, since the module and its host ship together.

## The outcome wanted

A cleanup command may delete only the paths selected by its validated arguments and confirmations. An incomplete tree walk is visible in the command result.

## Builds on

Own option parsing and dispatch in programs/files.rs, the typed metadata lookup in programs/mod.rs, recursive traversal in programs/grep.rs, and MemoryHost’s copy, move and mkdir semantics. The production transfer policy already refuses occupied destinations. Use the storage access and stat outcome contract in “File reads and metadata” for backend tests. The program-layer cases can land first with a typed host double.

These contracts are implementation prerequisites. [File reads and metadata remain bounded and caller-authorized](../2026-11-22-shell-file-reads-and-metadata/spec.md).

## Design

```mermaid
flowchart TD
    A["argv and verb flags"]
    B["Operand validation"]
    C["Confirmation and identity"]
    D["Governed mutation"]
    E["Refusal or skip"]
    A --> B
    B --> C
    C --> D
    B --> E
    C --> E
```

## The problem

- The file program normalizes its operand before requesting deletion. An empty pathname becomes the working directory, and a final dot or double-dot selects its resolved directory. In a writable subtree the resulting request is a real cascading delete. This is a serious failure mode for an empty variable or a malformed cleanup path. The production database independently protects its root.
- Both interactive removal options are accepted without setting any state. The delete path never reads the answer. EOF or a negative answer therefore gives no protection. GNU requires per-file confirmation for the always-interactive option and one confirmation under the applicable recursive or operand-count conditions for the once-interactive option.
- The shared option parser accepts interactive and update switches without recording either choice. The reference host permits replacements that production storage refuses.

## Decisions

### 1. Validate removal operands before canonicalizing them.

After trimming trailing separators, reject an empty pathname and a last component of dot or double-dot. Refuse the VFS root after resolution, including alternative spellings. Status is 1 with a diagnostic for each protected spelling, including under force. Parse all options before the first effect, but apply operand-specific checks in original order and continue with subsequent operands. Preserve force’s suppression of an ordinary nonexistent pathname. This prevents a missing shell variable from selecting the working directory.

### 2. Interactive removal uses fd 2 for prompts and fd 0 for answers, one line per prompt.

In the corpus locale accept a response beginning with y or Y; GNU rm 9.4 declines one that begins with a blank, and this follows it. EOF and other answers decline with no mutation and are successful skips. Last of -f, -i or -I wins. With -I prompt once for recursion or more than three operands. With -i prompt per file and before descending into and removing a directory, following the pinned GNU traversal order. Interactive recursive deletion enumerates admitted children and issues noncascade deletes from the leaves up. A denial, unlisted hidden child, new arrival or unconfirmed entry must survive. A parent that is still nonempty cannot be cascade-deleted. Keep ordinary authorized cascade deletion for noninteractive recursive removal.

### 3. Retain the VFS occupied-destination refusal for copy and move.

On both VFS and the Rust reference host an accepted -i prompt still delegates to that refusal. A negative or EOF answer skips the transfer with the status the pinned GNU recorder gives; GNU coreutils 9.4 exits 1 for a declined `cp -i`, so the recorder decides. -n skips an occupied target. For -u skip an existing destination with equal or newer modification time, otherwise attempt the ordinary transfer. When time is unavailable refuse an occupied -u transfer with status 1 before mutation. Parse GNU option precedence from the pinned reference for combinations with -f/-n/-i. Check destination type for explicit -t or --target-directory even for one source. Preserve the public transfer primitive as the authority and atomicity check.

### 4. Reject unsupported mkdir mode and touch reference-time options with diagnostic and status 1 before operating on any operand.

Recognize attached and separate values, --mode and --reference, mixed flags and --. MemoryHost mkdir -p verifies every ancestor is a directory before installing a descendant. VFS has no modeled POSIX mode setter for these commands.

### 5. Keep a typed result for metadata lookup.

Forced rm suppresses NotFound including deliberately masked absence. On another error emit the program diagnostic and status 1. For a failed subtree listing/stat, find keeps admitted results, emits a diagnostic and exits 1. Grep keeps admissible matches, reports a traversal error with status 2 unless GNU -q has already found a match, and -s suppresses the diagnostic only. An unknown size cannot satisfy -empty. Store the classified warning under the host evidence rules. These outcomes preserve information about partial results without naming hidden rows.

## Interfaces and edge cases

Interactive removal deletes by path through the line's session, whose stamps guard each delete: a file or directory changed since the session last saw it is refused `conflict` and survives. A prompt is written to fd 2 after the program's own stat of the operand, which is a probe and leaves no stamp. For a recursive removal, the children are listed through the session, which stamps them, and removed from the leaves up with non-cascading deletes, so a directory that still holds a declined, unlisted or newly arrived child is refused `not_empty` and survives. GNU prompt spelling and order come from the pinned GNU image under LC_ALL=C.UTF-8.

Under the session's strict rule, removing an existing file or directory the session holds no stamp for is refused as unread, with or without `-i`, and the message says to list or read it first. A recursive removal is covered by the directory's own stamp, never by a stamp on each file beneath it.

For -i traversal, decline descent → preserve the subtree without enumerating it. Decline a child → retain that object, continue siblings and never delete its parent by cascade. Open each target under current authority. If its stat fails for any reason but absence, produce one operational failure and leave it untouched. For -u, both the initial source and occupied destination need known times; unknown time yields status 1. For combined -i/-n/-f prefer the pinned GNU utility’s per-command precedence, recording a fixture for each ordered pair. A move or copy that would overwrite is still refused by the VFS transfer verb. Exact fixture stdout/stderr/status describe GNU behavior; add a VFS-specific result with a rationale where the no-overwrite rule changes it.

A declined descent keeps that directory and every directory above it, and none of them is asked about again; a declined removal of a file or directory keeps it, and its parent is still asked about, its removal then failing `Directory not empty` with status 1. Both are GNU rm 9.4's behavior, run on 2026-11-22. -I prompts once, then removes the listed tree from the leaves up. Verify same-name replacement by another session between the listing and the deletion, as well as insertion of a differently named child: both survive, and the status is 1. Update the GNU comparison fixture with an explicit safety delta where this concurrent or declined-child behavior differs.

## Acceptance criteria

1. Assert the exact list of (operation, path, cascade) requests for a declined child in an otherwise accepted recursive run. Change directory membership between listing and removal and assert the new child survives. Confirm that a valid sibling can still be processed after an invalid operand. Use the existing Bash/GNU recorder for prompts and statuses with stable fixture paths.
2. Run a persistent fixture on SQLite and PostgreSQL plus the VFS reference host. Check source and destination bytes and directory membership after occupied transfer, declined interactive transfer, missing target directory and mkdir below a file. Keep the GNU overwrite records as upstream truth and record the intentional VFS policy with a justified delta wherever the corpus uses VFS semantics.

## Regression cases

| Behavior | Check through the normal entry point | Reviewed source |
|---|---|---|
| rm validates an operand before resolving its path | On a recording host, invalid operands leave every entry and the delete log untouched. A valid sibling operand still follows the documented per-operand behavior. | [programs/files.rs L679](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L679) |
| rm honors interactive confirmation | Compare yes, no and EOF on an in-memory fixture. Count prompts and delete requests for both interactive switches, including a recursive request. | [programs/files.rs L655](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L655) |
| Copy and move honor interactive and update options | Cover a declined transfer, EOF and an older source under the update option. Inspect the original destination and the transfer request log. | [programs/files.rs L505](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L505) |
| Copy and move expose the production occupied-target policy | Run occupied-file and nonempty-directory cases on MemoryHost, SQLite and PostgreSQL. Inspect both trees, command status and VFS refusal. Keep fresh-destination successes covered. | [host/memory.rs L378](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/host/memory.rs#L378) |
| Directory and touch options consume their arguments before mutation | Check missing and supplied option values and the ordinary no-option form. Inspect every path sent to the host as well as the resulting entries. | [programs/files.rs L736](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L736) |
| An explicit transfer target directory must be a directory | Cover a missing path, a file and a directory. The first two receive no transfer requests and the valid directory receives the expected basename. | [programs/files.rs L519](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L519) |
| Forced removal distinguishes absence from a failed lookup | Use a recording host that returns absence and then a backend error in separate cases. Assert status, diagnostic and zero deletes for both outcomes. | [programs/mod.rs L137](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/mod.rs#L137) |
| File traversal reports incomplete directory results | Return one readable child and one failed listing or stat. Verify surviving rows, error status and the treatment of the empty predicate and quiet options. | [programs/files.rs L431](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/programs/files.rs#L431) |
| The reference filesystem rejects descendants of a regular file | Compare a file ancestor, a directory ancestor and a missing directory chain. Assert the resulting tree and status against the VFS hosts. | [host/memory.rs L87](https://github.com/ClayGendron/vfs/blob/cbda27211fe165099c4843dad1464df6c8da0fe1/crates/vfs-shell/src/host/memory.rs#L87) |

## Verification

Use the pinned recorder and its environment in [the shell corpus](../../tests/shell/README.md) for observable Bash/GNU behavior. Run the affected crate laws and the release corpus with `cargo test --release -p vfs-shell -p vfs-shell-wasm`. Exercise public-host behavior with `uv run pytest tests/shell` and the PostgreSQL-marked engine cases when a storage contract changes. Record intentional VFS deviations alongside the corpus fixtures. A case moves out of the known-failure list only when its recorded assertions pass.

The operand and prompt rules are built in `crates/vfs-shell/tests/safety.rs` and `test_an_empty_or_dot_operand_removes_nothing_through_the_router` and `test_rm_ri_keeps_a_directory_a_child_arrived_in` in `tests/shell/test_host.py`. The regression `interactive_delete_preserves_replaced_entry` for a same-name replacement waits on the session's stamps and belongs in [tests/shell/test_engines.py](../../tests/shell/test_engines.py). Update [documentation/reference/shell.md](../../documentation/reference/shell.md) in the implementation change with the observable contract and intentional VFS differences. For a Python test use the standard test_ prefix.

## The program fix pass of 2026-12-09

`rmdir` is served as a library program beside `mkdir`, in `crates/vfs-shell/src/programs/files.rs`, with its `Forms` table and its manual.

It removes each operand that is an empty directory. `-p` and `--parents` then remove each ancestor the operand names, last name first. `--ignore-fail-on-non-empty` says nothing of a directory that is not empty. `-v` and `--verbose` print GNU's `rmdir: removing directory, 'X'` on standard output before each removal.

Decided 2026-12-09: emptiness is learned from one page of the directory's listing, as `mv` learns it of a directory it would replace, and the directory is then removed with `recursive` false. A child that arrives between the listing and the removal is therefore never removed with it: the host refuses the removal as not empty.

Decided 2026-12-09: the words and statuses are GNU's, recorded in `tests/shell/cases/programs/cp-mv-rm-mkdir-touch/rmdir-*`: `Directory not empty`, `Not a directory`, `No such file or directory`, `Invalid argument` for `.` and `..`, `Device or resource busy` for `/`, `failed to remove directory 'X'` for an ancestor under `-p`, and `missing operand` with the `Try` line, each with status 1.

Decided 2026-12-09: through the vfs host, the removal is the `delete` verb with `cascade` false, as the caller. `test_rmdir_removes_an_empty_directory_and_keeps_a_full_one_as_a_named_caller` in `tests/shell/test_host.py` holds it.
