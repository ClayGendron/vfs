# cp and mv onto an occupied target replace in one verb call and merge a directory as GNU does

A draft, written on 2026-12-09. It is not reviewed, and nothing is built. It was checked against the work branch at `1f18577f`. It was found while building the shell of 0.1.0 (landing 4b of [the scope spec](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/spec.md), [its operand review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-4b-file-commands-validate-operands-code-review.md) and [its replacement review](../2026-12-09-the-shell-of-0-1-0-runs-what-agents-type-and-refuses-the-rest-in-words/reviews/2026-12-09-landing-4b-cp-and-mv-replace-an-existing-file-through-the-vfs-host-code-review.md)) and is not needed for 0.1.0.

## The outcome wanted

`mv file.tmp file` on the vfs host is one verb call that either moves the file over the target or changes nothing. `cp -r a b` and `mv a b` onto a directory `b/a` that exists merge as GNU does, on the vfs host as on the memory host, and a clash inside the merge is reported per entry in GNU's words. A failed lookup of a source is reported with its reason.

## Builds on

- [Shell file operations](../2026-11-22-shell-file-operations/spec.md), built in part: its decisions of 2026-12-09 on replacing a file and the `replace` mark.
- `_Host._mutate` and `_Host._replace` in `src/vfs/shell/host.py:841-893`: built.
- The `move` verb, `src/vfs/base.py:1491-1520`: built; it never replaces.
- [A program that takes a long input reads it as it goes, and a file's time is shown](../2026-12-09-a-program-that-takes-a-long-input-reads-it-as-it-goes-and-a-files-time-is-shown/spec.md): specified. It holds `cp -u` and `mv -u` (its decision 4) and leaves GNU's per-entry words inside a recursive copy as its choice 1, which this spec takes (decision 4).

## What the code does today

| Fact | How it is known |
|---|---|
| A marked `move` onto a file is `move` refused with `exists`, then `read` of the source, `write` over the target, `delete` of the source: four verb calls, the last two not atomic. A refused or unreached delete leaves both files, the target already replaced. | READ, `src/vfs/shell/host.py:859-862`, `:877-893`; `documentation/reference/shell.md:277`; the replacement review's finding 4, EXECUTED there with `verb_calls` budgets 1 to 8. |
| `_replace` holds the source's whole body in the host once, uncounted against the reading bound. | READ, `src/vfs/shell/host.py:878-882`; the replacement review's finding 5, accepted. |
| `move` refuses any occupied destination: "a move never replaces what is there". | READ, `src/vfs/base.py:1514-1515`. |
| On the vfs host, `cp -r d e` onto an existing `e/d` is refused whole with `cannot create regular file 'e/d': File exists`; the memory host and GNU merge. | READ, `agents/2026-11-22-shell-file-operations/spec.md:23`, `:33`; EXECUTED there in `tests/shell/test_occupied_targets.py`. |
| `cp -r a b` with `b/a/x` and `a/x/f`: bash merges, `b/a/x/f` and `b/a/y/g` both stand. `mv c d` with `d/c` empty: bash moves. `mv e f` with `f/e/sub/z`: bash prints `mv: cannot overwrite 'f/e': Directory not empty`, 1. The memory host answers all three as bash. | EXECUTED, 2026-12-09, the memory host and bash 5.3.15. |
| `cp -r a b` where `a/f` is a file and `b/a/f` a directory: bash prints `cp: cannot overwrite directory 'b/a/f' with non-directory 'a/f'`, copies `a/s/g`, and exits 1. The shell prints `cp: cannot create regular file 'b/a': File exists`, copies nothing, and exits 1. | EXECUTED, 2026-12-09, the memory host. The refusal is the memory host's whole-tree check, `crates/vfs-shell/src/host/memory.rs`, named in the file-operations status line. |
| `cp s f/x` and `mv s f/x` with `f` a file: bash prints `cannot stat 'f/x': Not a directory`; the shell prints `cannot create regular file 'f/x': Not a directory` and `cannot move 's' to 'f/x': Not a directory`. | EXECUTED, 2026-12-09. The typed `lookup` reads a destination's `NotADirectory` as absence, `crates/vfs-shell/src/programs/files.rs:1095-1102`. |
| `Prog::stat` and `Prog::stat_entry` read every reply that is not `Reply::Stat`, a host error included, as absence. `cp` and `mv` look at each source through `Prog::stat`, so a source that cannot be looked at for any reason is reported `cannot stat 'S': No such file or directory`. | READ, `crates/vfs-shell/src/programs/mod.rs:202-244` (`_ => None`); `programs/files.rs:1139-1152`. The operand review's M2 kept the typed lookup private to `files.rs` for the destination and the occupant only. |

## The problem

`mv file.tmp file` is the commonest way a caller replaces a file whole, and the nightly batch's overwrite is the same shape. At the reference deployment's 1,000,000 single-file writes a day, one in four of them going through this path would be 250,000 replacements, each four verb calls and a body through the host's memory, and each a window in which both files stand. A directory merge refused whole makes `cp -r template/ project/` fail where bash succeeds. A source refused for rights is reported as missing, which sends a caller looking for a file that is there.

## Decisions

1. **`move` takes `overwrite: bool = False`.** With it, a file at the destination is replaced in the same transaction as the move: the target's row is deleted (kept as a deleted version, as any delete keeps one) and the source's row takes its path. A directory at either end is refused with `wrong_kind` as today. Reason: one call that either does it all or nothing, which is what `rename(2)` gives GNU's `mv`.
2. **An overwrite is judged as the caller for both rows.** The caller needs the rights a `move` of the source needs and the rights a `delete` of the target needs; a refusal of either changes nothing. Reason: the same rights `_replace`'s write and delete are judged by today, folded into one decision.
3. **The vfs host sends a marked `move` as `move(overwrite=True)` and drops `_replace` for `mv`.** `cp` keeps `_replace`'s read and write, since a copy leaves the source. Reason: the atomic step is the move's; a copy has no delete to pair.
4. **A recursive copy or move onto a directory that exists merges in the machine, entry by entry.** The machine lists the source, sends one transfer per entry that has no occupant, one marked transfer per file over a file, and reports each clash in GNU's words (`cannot overwrite directory 'T' with non-directory 'S'`, `cannot overwrite non-directory 'T' with directory 'S'`), copying the rest, status 1. Reason: GNU's answer; the walk is the one `cp -ri` already does (`crates/vfs-shell/src/programs/files.rs:1215-1230`).
5. **`Prog::stat` returns the host error to its callers, and `cp` and `mv` report a source that cannot be looked at with `cannot stat 'S': REASON`.** Every other caller of `Prog::stat` keeps reading an error as absence until it is checked one by one. Reason: the operand review's M2 settled the destination; the source is the same rule.
6. **A destination beneath a file is `cannot stat 'T': Not a directory`, before any transfer.** Reason: GNU's words, above.

## Cost

Decision 1 replaces four verb calls with one for each `mv` over a file: per file write, about a million a day at the centre, it removes three statements' round trips and the body's pass through the host. The transaction holds the target's row and the source's row for the length of its commit, as a `move` holds the source's today; no table lock is taken and no read waits on it. Decision 4 turns one `Copy` into one transfer per entry: a 10,000-entry tree is 10,000 verb calls, which the line's `verb_calls` budget bounds. Choice 1 names the batch form that would make it one call per 32,668 entries.

## Tests

- The `move` verb's tests under `tests/storage/`: `move(overwrite=True)` onto a file replaces it in one call on SQLite and Postgres; under a grant that refuses the target's delete it changes nothing; a directory at either end is `wrong_kind`. The Postgres leg runs it.
- `tests/shell/test_occupied_targets.py`: `mv a b` onto a file is one `move` call, counted; `cp -r d e` onto `e/d` merges on the vfs host as on the memory host.
- Recorded cases under `tests/shell/cases/programs/cp-mv-rm-mkdir-touch/`: `a-clash-inside-a-recursive-copy-is-reported-per-entry`, `a-destination-beneath-a-file-cannot-be-stated`.
- `crates/vfs-shell/tests/file_operands.rs`: `cp_refuses_a_source_it_could_not_look_at`, with an injected `Stat` error.

## Scope

In: `src/vfs/base.py` and the storages' move path, `src/vfs/shell/host.py`, `crates/vfs-shell/src/programs/{mod,files}.rs`, `crates/vfs-shell/src/host/memory.rs`, `documentation/reference/shell.md`. Out: `cp -u` and `mv -u`, in the long-input spec; `cp` of a file over a file in one call, which a `copy` with `overwrite` would give (choice 2).

## Not checked

- Every run of this spec used the memory host; the vfs host's answers are those the file-operations spec and the replacement review recorded.
- The storages' move path was not read for where an overwrite's delete would go; decision 1 is costed from the verb's contract.
- The Postgres leg was not run.

## Choices to confirm

1. **A directory merge as one verb call.** Side taken: one transfer per entry, bounded by the line's budget (decision 4). The other side is a `copy` and `move` that take `merge`, one call per chunk; it is the cheaper at scale and the larger change to the verbs.
2. **`copy` with `overwrite`.** Side taken: not here; `cp` keeps `_replace`. A copy over a file is two calls that leave nothing half-done, since a failed write leaves the target as it was.
3. **What `move(overwrite=True)` keeps of the replaced row.** Side taken: a deleted version, as a `delete` keeps. The other side is to drop it; the build waits for neither, since the side taken loses nothing.

## One line

`mv` over a file becomes one atomic `move` with `overwrite`, a directory onto a directory merges per entry in GNU's words on every host, and a source that cannot be looked at says why.
