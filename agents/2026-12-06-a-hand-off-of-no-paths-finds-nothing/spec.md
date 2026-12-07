# A hand-off of no paths finds nothing

A draft, written on 2026-12-06 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built. It is not built and not reviewed. It records a fact the third landing of that work met and did not change, with the choices it leaves.

## The outcome wanted

One step hands the next its paths. When the first step found nothing, the second step looks at nothing and answers empty:

```python
found = await fs.glob("*.nothing")
lines = await fs.grep("30 days", paths=found.paths)
assert lines.rows == ()
```

## What the code does today

- **A batch verb answers empty.** `read`, `stat`, `ls`, `edit`, `delete`, `restore`, `chmod` and `traverse` take `paths=` for a batch, and a batch of no path is answered with no row and no error (`_dispatch_grouped_paths`, `src/vfs/base.py`). The parameter's kind, `path_seq`, counts an empty list as supplied (`_present`, `src/vfs/params.py`). `delete(paths=found.paths)` after a step that found nothing deletes nothing.
- **A finding verb reaches every mount.** `glob`, `grep` and `search` take `paths` as roots, with the default `()`, and an empty `paths` means every entry (`_SCOPE_PATHS`, `src/vfs/params.py`: "scope paths; empty means every entry"). The call cannot tell `paths=()` written by a caller from the default.
- **Measured on 2026-12-06**, on one in-memory storage holding `/docs/a.md` and `/other/b.md`, both with the text `30 days`: `found = glob("*.nothing")` has no path; `grep("30 days", paths=found.paths)` returned both files; `glob("*.md", paths=found.paths)` returned both files; `read(paths=found.paths)` and `delete(paths=found.paths)` returned no row.
- **The shell does not have the fault.** A finding program told to read a list of paths that is empty calls no verb, prints nothing and exits 1 (decision 4 of [the list of paths](../2026-12-06-a-finding-program-reads-a-list-of-paths-when-told-to/spec.md), which names this same reading of an empty `paths` as its reason). The fault is in the Python verbs alone.

## The problem

A hand-off is written to narrow a step. With no path to hand on it widens the step to the whole namespace instead, and the answer looks like any other: rows, no error. The rows are ones the caller may see, since rights are judged on the second call as on any call, so nothing is disclosed. The answer is wrong all the same, and the reader is most often a model that sees only the rows. Before the keyword `observations=` was removed, a hand-off of no rows answered empty for every verb.

## Choices

1. **An explicit empty `paths` finds nothing; the default is `None`.** `glob`, `grep` and `search` take `paths: Sequence[str] | None = None`. `None` reaches every mount. An empty sequence is an empty answer, with no storage called. This is what the batch verbs do, and it is what the shell does. It changes what `paths=()` means for a caller that wrote it to mean everything, and every such call under `src/` and `tests/` is found and changed to pass nothing. Recommended.
2. **Leave it, and say so.** The docstrings of `glob`, `grep` and `search` say, since the third landing, that an empty `paths` names no root and reaches every mount. Nothing changes in the code, and a caller tests `len(found)` before it hands on. The fault stays for every caller that does not read the sentence.
3. **Refuse an explicit empty `paths`.** The call is `invalid`, and its message says to pass nothing for every mount. A pipeline whose first step found nothing then fails where it should end quietly.

## Scale

Choice 1 adds no statement: an empty hand-off returns before any storage is asked, so it removes the widest call a verb can make. The three shell programs that pass `paths=tuple(roots.named)` (`src/vfs/shell/programs.py`) pass `None` when no root is named.

## Tests a build would write

- `tests/base/test_paths_in.py::test_a_hand_off_of_no_paths_finds_nothing`, for `glob`, `grep` and `search`, over a recording storage: no row, no error, no storage call.
- `tests/base/test_paths_in.py::test_no_paths_given_reaches_every_mount`, for the same three with `paths` left out.
- `tests/test_params.py`: the default of `paths` on the three verbs is `None`.

## One line

A step handed no paths looks at nothing; today a finding verb handed no paths looks at everything.
