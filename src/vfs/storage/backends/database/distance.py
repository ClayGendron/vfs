"""The cosine distance expression per dialect, and the order a nearest read takes on each engine.

Both supported engines have cosine in the engine; only its spelling
differs. The query binds through the column's own ``VectorType``, so
the type does the per-dialect conversion (a float list for pgvector,
packed float32 bytes for SQLite) and this module names the function:

    order = cosine_distance("sqlite", chunks.c.embedding, query)
    select(chunks.c.id).order_by(order).limit(k)

The vector leg's statement varies in one more way: its order and cut
(:func:`nearest`). A read the engine sorts orders by distance and chunk
id; a read an approximate index serves takes its window by the distance
alone, the one key the index answers, and orders that set outside.

A dialect with no distance function (the generic floor) has no
expression here; the capability gate withholds ``search`` from it
before a statement is ever built.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import Float, bindparam, func, select

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import Column, ColumnElement, Label, Select


def cosine_distance(dialect_name: str, column: Column[object], query: Sequence[float]) -> ColumnElement[float]:
    """Cosine *distance* (0 is identical) between *column* and *query* on *dialect_name*."""
    bound = bindparam("query_vector", list(query), type_=column.type, unique=True)
    if dialect_name == "postgresql":
        return column.op("<=>", return_type=Float)(bound)
    if dialect_name == "sqlite":
        return func.vec_distance_cosine(column, bound, type_=Float)
    msg = f"{dialect_name!r} has no cosine distance function; the capability gate withholds search from it"
    raise ValueError(msg)


def has_cosine_distance(dialect_name: str) -> bool:
    """Whether :func:`cosine_distance` can spell the function for *dialect_name*."""
    return dialect_name in ("postgresql", "sqlite")


def nearest(
    statement: Select[Any], distance: Label[float], chunk_id: Column[int], window: int, *, approximate: bool
) -> Select[Any]:
    """*statement*'s *window* rows nearest by *distance*, a tie broken by *chunk_id*.

    *statement* selects *distance* and *chunk_id* and is not yet
    ordered. By default it is ordered by both and limited, which a sort
    the index does not serve answers with a bounded top-N heap. Where
    *approximate* (the caller knows an index that orders by the distance
    alone serves the read), it is read by the distance with ``FETCH FIRST
    window ROWS WITH TIES``, so the index can serve it, and an outer
    statement orders those rows by distance and chunk id and cuts them at
    *window*. Through the index that read costs about *window* rows, the
    rows a filter in *statement* removes, and the edge's ties, up to the
    index's own scan cap (pgvector's ``hnsw.max_scan_tuples``). Off the
    index the shape is the wrong one: a cut with ties passes no bound to
    the sort beneath it, so every candidate is sorted in full. Every row
    at the edge's distance is read and sorted: through the index up to
    its scan cap, and off it every such row the statement admits, so a
    body duplicated across many files widens the read but never the rows
    returned.
    """
    if not approximate:
        return statement.order_by(distance.nulls_last(), chunk_id).limit(window)
    inner = statement.order_by(distance).fetch(window, with_ties=True).subquery("nearest")
    tiebreak = inner.corresponding_column(chunk_id)
    assert tiebreak is not None  # *statement* selects *chunk_id*, so the subquery carries it
    return select(inner).order_by(inner.c[distance.name], tiebreak).limit(window)
