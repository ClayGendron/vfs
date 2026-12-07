# A row or an answer built in code refuses a keyword it does not have

A draft, written on 2026-12-07 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built. It is not built and not reviewed. It records a hazard that work met in every one of its landings and worked around by hand, with the choices it leaves.

## The outcome wanted

A row or an answer that is built in code with a field its type does not have fails where it is built:

```python
Node(path=Path("/a.md"), depth=0, edge_type="ref")  # raises
Grants(ops=("grant",), grant=[written])             # raises
```

A payload from a peer is still read leniently: a key the reader does not know is no error, since a newer peer may send one.

## What the code does today

- **A row ignores a keyword it does not know.** The row types of `src/vfs/models/entry.py` are frozen pydantic models that drop an unknown field. Measured on 2026-12-07: `Node(path=Path("/a"), depth=0, edge_type="x")` builds a node, raises nothing, and holds no `edge_type` and no extra.
- **An answer keeps one as an untyped extra.** `Outcome` (`src/vfs/results/envelope.py`) is open, `extra="allow"`, so a subclass of a storage can add a field. Measured on the same day: `Grants(ops=("grant",), grant=[1])` builds an answer whose `grants` is `None` and whose `model_extra` is `{"grant": [1]}`.
- **One old name is refused by hand.** `Rows(observations=...)` raises, with the words `from_payload` refuses the old shape with, because the open model would otherwise keep the rows as an extra and answer empty.
- **A payload row of an older shape reads back with what it found dropped.** `Rows[GrepHit].from_payload` of a row that holds `matches` and a count as `score` answers one hit with `lines` and `count` of `None`, no error, and a mask that names fields the row lacks.

## The problem

Each landing of the work renamed or moved a field, and each time a stale keyword failed no test unless the test read the field back: `Observation(status="created")` after `status` moved to `Change`, `Observation(score=1.0)` after the score moved to `SearchHit`, `Rows[Observation](grants=[...])` after the grants moved to `Grants`. The sweeps found each one by reading every construction by text, and three code reviews scanned for the same thing. A fact dropped in silence is the worst kind of loss for a caller that sees only the answer, and the next rename meets the same hazard.

## Choices

1. **A row forbids an unknown keyword in code and ignores one from a payload.** The row types take `extra="forbid"`, and the payload reader strips the keys a row does not know before it validates, recording nothing for them. A stale keyword in `src/` or `tests/` then raises at the line that wrote it. The reader's strip is one loop over each row's keys, bounded by the row. Recommended for rows.
2. **An answer names its extras.** `Outcome` stays open for a storage's subclass, and each answer type under `src/` forbids extras of its own: `Rows`, `Ranking`, `Graph`, `Grants`, `Maintenance` and `Run` take `extra="forbid"`, and a storage that wants to add a field subclasses the answer and declares it. The replay codec's free-form path, which keeps an extra it has no rule for, then serves a subclass alone. Recommended for answers, and separable from choice 1.
3. **A lint in place of a model rule.** `tests/lint` parses every literal construction of a row or an answer under `src/` and `tests/` and fails on a keyword the type lacks. It catches the literal cases and misses a keyword passed through `**facts`. The fifth landing's review ran such a scan by hand over 224 constructions.
4. **Leave it.** The hazard is recorded in the spec of the work, and each rename is swept by text.

## Scale

Choice 1 adds, for a payload, one set difference per row before validation; an answer of 10,000 rows adds 10,000 of them, each over at most the row's own keys. Rows built by a storage are built from named fields and pay nothing. Choice 2 adds nothing at run time.

## Tests a build would write

- `tests/results/test_rows.py`: each row type raises for an unknown keyword, and `from_payload` of a row with an unknown key answers the row without it and without an error.
- `tests/results/test_answers.py`: each answer type in `ANSWERS` raises for an unknown keyword; a subclass that declares a field keeps it.
- `tests/storage/database/test_replays.py`: a stored answer of a subclass with a declared field reads back with it.

## One line

A stale keyword on a row is dropped and on an answer is kept as an extra, both without a word; in code each should raise, and a payload should stay lenient.
