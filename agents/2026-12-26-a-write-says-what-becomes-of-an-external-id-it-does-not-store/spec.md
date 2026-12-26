# A write says what becomes of an external_id it does not store

A draft, written on 2026-12-26 while [the cheaper tests](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/spec.md) were reviewed. It is not reviewed, it serves no roadmap story, and nothing is built.

## The outcome wanted

A caller who gives a write a field learns whether it was stored. No field of a public model is accepted and dropped in silence.

## The facts

- EXECUTED at `ae8ef557f`: `fs.write(entries=[Entry(path="/a.txt", content="x", external_id="ext-1")])` on a new `InMemoryStorage` succeeds and answers no error, and the row's `external_id` is null.
- EXECUTED: the same write drops a given `created_at` and `updated_at` and stores its own time. It stores a given `owner_id`.
- READ: `Entry.external_id` is a public field (`src/vfs/models/entry.py:151`), and the class's docstring says that it records what the caller meant. `write_rows` hands no `external_id` on (`src/vfs/storage/backends/database/writes.py`).
- READ: `EntryRow` has no such field, so no verb shows it. EXECUTED: `fs.stat` asked for the column `external_id` succeeds and answers no error.
- READ: the column has one user in the product. A session's folder keeps its session's life there (`session_folders.py`), so a value a caller could set would share the column with it.
- READ: the MCP adapter's write takes a path, a body and the executable bit alone (`RawWireEntry` in `src/vfs/mcp/schemas.py`), so the question is one of the Python API.
- EXECUTED: a test held that a copy across mounts leaves `external_id` behind by reading the destination's column, and could not fail. It now holds what the destination's write is given.

## The choices this leaves

1. **Remove the field from `Entry`.** Nothing public reads it. A caller who names it then gets pydantic's default, which drops an unknown field in silence too, unless `Entry` forbids extra fields.
2. **Refuse it.** A write of an entry that sets it is `invalid` and says why. The check is one look at each entry of a batch. A caller who sets it today is told.
3. **Store it and show it.** A sync could then find its source's row again. It needs a field on `EntryRow`, a rule for copies, moves and versions, an index if it is looked up, and another place for a session folder's life.
4. **Say in the docstring that a write does not store it.** The cheapest, and the field stays without a use.

The same answer has to be given for `created_at` and `updated_at`, which an import from another system may well want kept.

## What a build must be seen by

A test that writes an entry with each public field set, and holds for each one that it is stored or that the answer names it.
