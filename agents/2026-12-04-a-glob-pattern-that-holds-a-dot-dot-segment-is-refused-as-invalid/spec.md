# A `glob` pattern that holds a `..` segment is refused as `invalid`, rather than answering an empty success

A draft, written on 2026-12-04 against `dev` at `bd9bc4d1`, found while reviewing [the router-as-mount spec](../2026-11-25-a-router-is-refused-as-a-mount-and-a-dot-dot-path-meets-the-siblings-gate/spec.md). It is not reviewed, and nothing is built.

## The outcome wanted

A `glob` (and every pattern verb that takes the same pattern grammar) whose pattern holds a `..` segment answers one classified `invalid` error naming the pattern, rather than a success with no rows, so a caller learns its spelling cannot match.

## What the code does today

- EXECUTED by [the sibling spec's probe](../2026-11-25-a-router-is-refused-as-a-mount-and-a-dot-dot-path-meets-the-siblings-gate/probes/dot_dot_as_system.py): with `/course/secret.md` stored, `glob("/mine/../course/*.md")` as the system caller answers `success=True` with no paths, with and without `paths=("/",)`; `glob("*.md", paths=("/mine/../course",))` finds the file, because a scope is a path and is normalized by `resolve_path`.
- READ: `glob`'s docstring says a pattern with a `/` is matched from each root in `paths` (`src/vfs/base.py:1415`); nothing in it says what a `..` segment in a pattern means.
- No path spelling reaches a mount whose gate it did not pass: the empty answer refuses rather than permits, so this is a contract gap, not a leak.

## The problem

An empty success is indistinguishable from "nothing matches", so an agent that spells a pattern with `..` concludes the files do not exist. The constitution forbids a silent answer of this shape (`context/standards/constitution.md:110`).

## Choices to settle in review

1. Refuse a `..` segment as `invalid`, or normalize the literal prefix of the pattern before matching. Refusing is the simpler and the one that cannot widen what a pattern reaches; normalizing a pattern's prefix must not let `**/../x` escape a scope.
2. Which verbs share the rule: `glob`, `grep`'s `globs` and `globs_not`, and `search`'s path filters, if they take the same grammar.

## Cost

One scan of the pattern's segments per call, before any dispatch; no statement is added.
