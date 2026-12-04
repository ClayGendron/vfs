"""A byte slice of a stored body, cut by the engine in one column of the caller's statement.

``data_slice`` cuts the raw bytes of ``vfs_blobs.data``; ``content_slice``
cuts the UTF-8 bytes of ``vfs_content.content``, the bytes ``size_bytes``
counts. Each returns the bytes ``[offset, offset + length)``, cut short at
the end of the body, as one column expression. The spelling is the
profile's ``body_slice``; a caller narrows it from ``None`` first, so the
generic floor is never sent a slice::

    form = profile.body_slice
    if form is not None:
        columns.append(
            content_slice(content.c.content, offset=0, length=4096, form=form)
        )

Every number is an anonymous ``Integer`` bind, so two slices of different
ranges compile to one statement text: a ``data`` slice adds 2 binds, a
``content`` slice 2 on SQLite and 3 on Postgres. A statement over a full
membership chunk has 32 binds to spend beside its keys, so it holds at most
ten ``content`` slices on Postgres.

The ``convert_to`` form assumes the database's encoding converts to UTF-8.
``SQL_ASCII`` does not: there ``substr`` counts bytes, so a window that
ends inside a multi-byte character makes ``convert_to`` raise.

What each engine reads inside, as measured. SQLite loads the whole value
in process and returns only the slice. Postgres reads only the TOAST
chunks a ``data`` slice covers, because the bytes column is stored
``EXTERNAL`` (13 blocks for 64 KiB of a 4 MiB body, against 535 for the
whole). For ``content`` it depends on the stored form: a value stored
uncompressed or under ``pglz`` (the default before Postgres 19) is read
as a prefix of at most four times the slice's end in bytes, so a slice
deep in a large body reads up to the whole value; a value under ``lz4``
(the default from Postgres 19) is fetched whole in its compressed form and
decompressed only to the prefix. On every engine only the slice leaves
the database. Storing text ``EXTERNAL`` too would make a deep text slice
read only its chunks, at the price of uncompressed text.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, NamedTuple, assert_never

from sqlalchemy import Integer, LargeBinary, bindparam, cast, func, literal_column

if TYPE_CHECKING:
    from sqlalchemy import ColumnElement

    from vfs.storage.backends.database.dialects import BodySlice

SQL_INT_MAX: Final = 2**31 - 1
"""The widest value Postgres's ``substr`` arguments hold: a 32-bit ``integer``."""


class _Window(NamedTuple):
    """One slice's binds: the 1-based ``start``, the byte ``count``, and the exclusive ``end`` in bytes."""

    start: int
    count: int
    end: int


# ---------------------------------------------------------------------------
# Slice builders
# ---------------------------------------------------------------------------


def data_slice(data: ColumnElement[bytes], *, offset: int, length: int, form: BodySlice) -> ColumnElement[bytes]:
    """The bytes ``[offset, offset + length)`` of a bytes body, cut by ``substr``.

    Both forms spell it alike, since ``substr`` counts bytes on a BLOB and
    on a ``bytea``; *form* is required so a caller narrows the profile
    before it can build any slice, and a form it does not know raises
    ``AssertionError`` at construction. The arithmetic is total: a negative
    *offset* or *length* reads as 0, and no number raises. An absent body
    (a ``NULL`` from an outer join) answers ``NULL``, and so does a present
    empty body on SQLite, where Postgres answers empty bytes: a caller
    that must tell the two apart reads the body table's key.
    """
    match form:
        case "blob_cast" | "convert_to":
            window = _window(offset, length)
            return func.substr(data, _bound(window.start), _bound(window.count), type_=LargeBinary)
        case _:
            assert_never(form)


def content_slice(content: ColumnElement[str], *, offset: int, length: int, form: BodySlice) -> ColumnElement[bytes]:
    """The UTF-8 bytes ``[offset, offset + length)`` of a text body, cut by the profile's *form*.

    ``blob_cast`` reinterprets the stored UTF-8 text as bytes and cuts
    them. ``convert_to`` takes a character prefix as long as the slice's
    end in bytes (a character is at least one byte, so it holds the
    slice), transcodes it to UTF-8 and cuts the bytes; it parses no
    escapes, where a cast to ``bytea`` would. It assumes the database's
    encoding converts to UTF-8: under ``SQL_ASCII`` the prefix counts bytes
    and a window ending inside a character raises. The bytes are not
    decoded: a slice may end inside a character. Absent and empty bodies
    and an unknown form answer as :func:`data_slice` says.
    """
    window = _window(offset, length)
    match form:
        case "blob_cast":
            encoded = cast(content, LargeBinary)
        case "convert_to":
            prefix = func.substr(content, literal_column("1"), _bound(window.end))
            encoded = func.convert_to(prefix, literal_column("'UTF8'"), type_=LargeBinary)
        case _:
            assert_never(form)
    return func.substr(encoded, _bound(window.start), _bound(window.count), type_=LargeBinary)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _window(offset: int, length: int) -> _Window:
    """The binds of one slice, every one inside ``[0, SQL_INT_MAX]``; an empty slice binds ``1, 0, 0``."""
    offset, length = max(offset, 0), max(length, 0)
    end = min(offset + length, SQL_INT_MAX)
    start = min(offset, end)
    if end == start:
        return _Window(1, 0, 0)
    return _Window(start + 1, end - start, end)


def _bound(value: int) -> ColumnElement[int]:
    """An anonymous integer bind, so the statement text never changes with the number."""
    return bindparam(None, value, type_=Integer)
