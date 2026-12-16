# A read of a bytes file returns its body when no columns are named

A draft, written on 2026-12-13 against `dev` at `63e83d8d`. It is not reviewed, and nothing is built. It is work found while [part 4 of spec 4](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/part-4-a-stream-a-call-through-a-session-prints-past-its-reply-is-saved-whole-in-the-sessions-folder-and-the-reply-names-its-whole-path.md) was amended, and it is outside that spec's parts. Part 4 relies only on reads that name `columns={"data"}`, so it does not wait for this.

## The outcome wanted

`fs.read(path)` of a file stored as bytes returns its body in `data`, as the docstring says, with no `columns` argument.

How it is seen: a bytes file written with `data=b"\x80\x81"` and read with no `columns` answers a row whose `data` is `b"\x80\x81"`.

## What the code does today

Read at `63e83d8d`.

- The docstring of `read` says: "When omitted, all available metadata and the authoritative body column (``content`` for text, ``data`` for bytes) are returned" (`src/vfs/base.py:974-975`).
- Run on `dev` with an `InMemoryStorage` mount and the system authority: a file written with `data=b"\x80\x81"` and read with no `columns` answered `content` `None` and `data` `None`; read with `columns={"data"}` it answered `b'\x80\x81'`. A text file read with no `columns` answered its `content`.

## The problem

The docstring and the behaviour disagree, and a caller that reads a bytes file the documented way gets no body and no warning. A caller cannot tell an empty answer from a missing body without a second read that names the column.

## Decisions

1. **The behaviour follows the docstring.** A read with no `columns` returns `data` for a bytes file and `content` for a text file. Reason: the docstring is the published contract, and a default that silently omits the body of one kind of file is the surprising answer; `columns` remains the way to narrow a read.
2. **Where the default is chosen is found first.** The column set a read with no `columns` asks the storage for is traced from `read` to each backend, on the in-memory storage, SQLite and Postgres, and the fix is made where the default is decided, once.
3. **The cost is named before the fix.** A bytes body returned by default is carried in every such reply; the build states what a read of a large bytes file costs in memory and in a served reply, against the reference deployment's mean file size, and keeps any existing size bound.

## Tests

Written first, each seen failing on `dev`:

- `tests/base/test_read.py::test_a_read_with_no_columns_returns_the_body_of_a_bytes_file`, on the in-memory storage and on both engine legs.
- `tests/base/test_read.py::test_a_read_with_no_columns_returns_the_content_of_a_text_file_and_no_data`, which pins today's text behaviour.

## Scope

In: the default column set of `read` for a bytes file. Out: any change to `columns` itself, to ranged reads, or to `verify`.

## Not checked

- Whether other verbs that return entry rows (`stat`, `ls` with bodies, `search` results) share the same default; the build reads each before it changes one.
- The engine legs were not run; the probe used the in-memory storage.

## One line

A read of a bytes file with no `columns` returns no body today, though its docstring promises one; make it return `data`.
