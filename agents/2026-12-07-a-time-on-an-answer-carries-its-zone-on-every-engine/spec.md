# A time on an answer carries its zone on every engine

A draft, written on 2026-12-07 while [each verb answers with a type of its own](../2026-12-06-each-verb-answers-with-a-type-of-its-own-on-one-envelope/spec.md) was built. It is not built and not reviewed. It records a fact the typed rows of that work made visible, with the choices it leaves.

## The outcome wanted

One grant has one time, whichever verb answers it and whichever engine holds it:

```python
written = (await fs.grant("/docs", "ann", "read")).grants[0]
listed = [
    grant
    for grant in (await fs.grants("/docs")).grants
    if grant.principal_id == "ann"
][0]
assert written.granted_at == listed.granted_at
assert listed.granted_at.tzinfo is not None
```

## What the code does today

- **Every time column is declared with a zone.** `_timestamp()` (`src/vfs/models/rows.py`) is `DateTime(timezone=True)`. Postgres stores and returns the zone. SQLite stores none, and SQLAlchemy returns a time without one.
- **A rights verb answers the value it wrote, not the value it stored.** `grant`, `set_posture` and `add_member` build their row from `datetime.now(UTC)` (`src/vfs/storage/backends/database/rights.py`) and answer it. `grants` answers what the engine returns.
- **Measured on 2026-12-07**, on one in-memory storage, which is SQLite: `grant` and `add_member` answer `granted_at` with the zone UTC; every row of a `grants` listing holds `granted_at` with no zone; the two values of one grant therefore compare unequal in Python, and ordering one against the other raises `TypeError`. An entry's `created_at` has no zone on the answer of `write` and none on the answer of `stat`.
- **The replay codec already normalizes.** A stored time with no zone is read as UTC (`src/vfs/storage/backends/database/replays.py`), so a replayed grant holds a zone.
- **The Postgres legs were not measured here.** By the column's type, every time there holds a zone.

## The problem

The same call answers a time with a zone on Postgres and without one on SQLite, and on SQLite the same grant has both forms depending on the verb. A caller that sorts, compares or subtracts times meets a `TypeError` on one engine and not the other, and a test written on SQLite passes for the wrong reason. The dictionaries a rights verb carried before had the same difference; a typed `Grant` with `granted_at: datetime` now states a field whose shape depends on the engine.

## Choices

1. **Every time on an answer holds the zone UTC, on every engine.** The read seam gives a time the engine returned without a zone the zone UTC, once, where a row is built from a database row; the rows of an entry, a grant and a membership all pass through it. Both engines then answer the same value, and the fields can be documented as times with a zone. It changes what `created_at`, `updated_at` and `deleted_at` hold on SQLite for a caller that compared them with times without a zone. Recommended.
2. **A rights verb answers what it stored.** `grant`, `set_posture` and `add_member` answer the time without a zone on SQLite, as the listing does. One grant then has one value on each engine, the engines still differ, and entries stay as they are.
3. **Leave it.** The difference is recorded, and a caller normalizes.

## Scale

Choice 1 is one attribute write per time per row returned, on SQLite alone. It adds no statement and reads no row. A listing of 10,000 entries with three times each adds 30,000 of them.

## Tests a build would write

- `tests/support/grants_contract.py`: on every engine leg, the time a rights verb answers equals the time a listing answers for the same grant, and both hold a zone.
- `tests/support/storage_contract.py`: the times of an entry row hold a zone on every engine leg, on the answer of a write and of a read.
- `tests/storage/database/test_replays.py`: a replayed answer's time equals the first answer's.

## One line

On SQLite a grant's time has a zone when it is written and none when it is listed; every time on an answer should hold UTC on every engine.
