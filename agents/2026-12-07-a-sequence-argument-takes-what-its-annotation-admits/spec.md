# A sequence argument takes what its annotation admits

A draft, written on 2026-12-07 after the review of [the hand-off and the typed router](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/reviews/2026-12-07-code-review-the-hand-off-and-the-typed-router.md). It is not built and not reviewed. It records a fact that review found and that work did not change, with the choices it leaves.

## The outcome wanted

A call the type checker passes is not refused for its type when it runs. An argument annotated `Sequence[str]` takes every sequence of strings, or the annotation names only what the check takes:

```python
found = await fs.glob("*.md", paths=UserList(["/docs"]))
assert found.success
```

## What the code does today

- **The annotation is `Sequence[str]`.** Every `paths` of a batch verb and of a finding verb is annotated `Sequence[str] | None` on the four faces (`src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`) and on the shell's `Router` (`src/vfs/shell/invocation.py`). The finding verbs' `paths` was `tuple[str, ...]` until the hand-off of no paths was built, and took the batch verbs' annotation then.
- **The check takes a tuple or a list.** `src/vfs/params.py` judges the kinds `str_seq` and `path_seq` with `isinstance(value, (tuple, list))`, and refuses anything else with "must be a tuple of strings". The message names a tuple alone, and a list is taken.
- **Measured on 2026-12-07**, on one in-memory storage: `glob("*.md", paths=UserList(["/docs"]))` answers `invalid: glob paths must be a tuple of strings, got UserList`, `read(paths=UserList(["/docs/a.md"]))` answers the same for `read`, and `grep("x", ext=UserList(["md"]))` the same for `ext`. A `collections.deque` is refused the same way. A tuple and a list pass the check in all three calls. `ty check` passes the two calls that hand `paths` a `UserList`, and refuses the `ext` call.
- **The filters are annotated the other way.** `ext`, `ext_not`, `globs` and `globs_not` are annotated `tuple[str, ...]`, which is narrower than the check: `grep("x", ext=["md"])` is taken when it runs and refused by `ty check`.
- **Code beneath the check assumes the two types.** `_present`, the overlap rule, the check of a word for a NUL and the check of a path segment in `src/vfs/params.py` each test for a tuple or a list again, and `exec` in `src/vfs/base.py` makes a tuple of `args` only when it is one of the two. The filters and the storage calls receive the value as it was handed in.

## The problem

For `paths` the annotation promises more than the check takes, so the checker cannot warn a caller of a refusal that is certain. For the filters it promises less, so the checker refuses a list that the call takes. The refusal is classified and names the parameter, so nothing is lost or wrong; the cost is a call that reads as correct and fails at run time. The message is also wrong about a list.

## Choices

1. **The check takes every `Sequence` that is not `str` or `bytes`, the gate hands on a tuple, and every argument of the two kinds is annotated `Sequence[str]`,** the filters included. Each annotation is then true as written. The verbs normalize each sequence argument to a tuple once, at the gate, so the code beneath it keeps one type and the five later tests for a tuple or a list go away. The message says "a sequence of strings". Recommended.
2. **The annotation names what the check takes,** on `paths` and on the filters alike: `tuple[str, ...] | list[str]`, with `None` where the argument has it. No behaviour changes. A caller holding a `list[Path]` is then refused by the checker, since a list is invariant in its item, where the call works at run time.
3. **Leave it, and correct the message** to "a tuple or a list of strings".

## Scale

The check is per call and reads each item once, as it does now. Choice 1 adds one copy of the sequence into a tuple per argument: 10,000 references for a batch of 10,000 paths, beside a batch that already builds one row for each.

## Tests a build would write

- `tests/test_params.py`: each parameter of kind `str_seq` or `path_seq` takes a tuple, a list, a `UserList` and a `deque` of strings, and refuses a string, bytes, a generator and a sequence holding an item that is no string.
- `tests/base/test_paths_in.py`: a finding verb and a batch verb handed a `UserList` of paths answer what they answer for the tuple of the same paths, with the same storage calls.
- `tests/base/test_dispatch.py`: the pinned message of the generator case reads "a sequence of strings".

## One line

A `paths` annotated as any sequence is refused unless it is a tuple or a list, and a filter annotated as a tuple takes a list; the check and the annotation should name the same types.
