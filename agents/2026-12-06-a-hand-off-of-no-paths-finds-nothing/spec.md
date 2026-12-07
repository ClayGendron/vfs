# A hand-off of no paths finds nothing

Written on 2026-12-06 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built, and built on 2026-12-07 in the same pull request, by choice 1. It records a fact the third landing of that work met and did not change, the choices it left, and what was built.

## The outcome wanted

One step hands the next its paths. When the first step found nothing, the second step looks at nothing and answers empty:

```python
found = await fs.glob("*.nothing")
lines = await fs.grep("30 days", paths=found.paths)
assert lines.rows == ()
```

## What the code did before

- **A batch verb answers empty.** `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `chmod` and `traverse` take `paths=` for a batch, and a batch of no path is answered with no row and no error (`_dispatch_grouped_paths`, `src/vfs/base.py`). The parameter's kind, `path_seq`, counts an empty list as supplied (`_present`, `src/vfs/params.py`). `delete(paths=found.paths)` after a step that found nothing deletes nothing.
- **A finding verb reached every mount.** `glob`, `grep` and `search` took `paths` as roots, with the default `()`, and an empty `paths` meant every entry (`_SCOPE_PATHS`, `src/vfs/params.py`: "scope paths; empty means every entry"). The call could not tell `paths=()` written by a caller from the default.
- **Measured on 2026-12-06**, on one in-memory storage holding `/docs/a.md` and `/other/b.md`, both with the text `30 days`: `found = glob("*.nothing")` has no path; `grep("30 days", paths=found.paths)` returned both files; `glob("*.md", paths=found.paths)` returned both files; `read(paths=found.paths)` and `delete(paths=found.paths)` returned no row.
- **The shell does not have the fault.** A finding program told to read a list of paths that is empty calls no verb, prints nothing and exits 1 (decision 4 of [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md), which names this same reading of an empty `paths` as its reason). The fault is in the Python verbs alone.

## The problem

A hand-off is written to narrow a step. With no path to hand on it widened the step to the whole namespace instead, and the answer looked like any other: rows, no error. The rows are ones the caller may see, since rights are judged on the second call as on any call, so nothing is disclosed. The answer is wrong all the same, and the reader is most often a model that sees only the rows. Before the keyword `observations=` was removed, a hand-off of no rows answered empty for every verb.

## Choices

1. **An explicit empty `paths` finds nothing; the default is `None`.** Taken. `glob`, `grep` and `search` take `paths: Sequence[str] | None = None`. `None` reaches every mount. An empty sequence is an empty answer, with no storage called. This is what the batch verbs do, and it is what the shell does. It changes what `paths=()` means for a caller that wrote it to mean everything, and every such call under `src/` and `tests/` is found and changed to pass nothing. Recommended.
2. **Leave it, and say so.** The docstrings of `glob`, `grep` and `search` say, since the third landing, that an empty `paths` names no root and reaches every mount. Nothing changes in the code, and a caller tests `len(found)` before it hands on. The fault stays for every caller that does not read the sentence.
3. **Refuse an explicit empty `paths`.** The call is `invalid`, and its message says to pass nothing for every mount. A pipeline whose first step found nothing then fails where it should end quietly.

## Scale

Choice 1 adds no statement: an empty hand-off returns before any storage is asked, so it removes the widest call a verb can make. The three shell programs that pass `paths=tuple(roots.named)` (`src/vfs/shell/programs.py`) pass `None` when no root is named.

## What was built

- **The three verbs take `paths: Sequence[str] | None = None`**, on the file system, the session and their synchronous twins. `_route_fanout` answers an empty sequence with an empty answer of the verb's type, after the check of the arguments and the check for a closed file system and before the hop budget, the plan and any storage. `None` reaches every mount.
- **The call is still checked as any call is.** A wrong argument, a pattern that cannot be parsed and a closed file system are refused as before, since those checks run first.
- **The table says so.** The parameter's documentation in `src/vfs/params.py` reads "None reaches every mount, and an empty sequence finds nothing", and its default is `None`.
- **The storage protocol is unchanged.** A storage takes its roots as `scope`, which the router builds, and no storage is asked by an empty hand-off.
- **The shell programs pass `None` when no root is named.** `glob` and `search` in `src/vfs/shell/programs.py` passed `tuple(roots.named)`, which is empty when the line names no root and means the whole tree.
- **The how-to page says it.** "When the Step Before Found Nothing" in `documentation/how-to/hand-one-search-to-the-next.md` shows the empty hand-off answering nothing, and `paths` left out reaching everything.

## The tests

- `tests/base/test_paths_in.py::test_a_hand_off_of_no_paths_finds_nothing`, for `glob`, `grep` and `search`, over a recording storage: no row, no error, no storage call.
- `tests/base/test_paths_in.py::test_no_paths_given_reaches_every_mount`, for the same three with `paths` left out.
- `tests/base/test_paths_in.py::test_the_roots_of_a_finding_verb_default_to_none`, over the four faces and the table of parameters.
- `tests/base/test_paths_in.py::test_an_empty_hand_off_is_still_checked_as_any_call_is`: a wrong argument, a pattern that cannot be parsed, a path that is no text, and a closed file system.

## One line

A step handed no paths looks at nothing, where a finding verb handed no paths looked at everything.
