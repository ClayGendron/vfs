"""The two write paths over bodies already in memory: loose rows, or a compact segment built in the call."""

from __future__ import annotations

import time
from collections.abc import Iterable

from sqlalchemy import insert, select

from common import Store, explode, gram_blobs, term_rows
from exp1_refresh import load_loose
from vfs.models.lexical import BM25_B, BM25_K1, idf, lexical_builder
from vfs.models.postings import postings_builder
from vfs.models.rows import ENCODING_DELTA_VARINT
from vfs.storage.backends.database.bulk import bulk_insert_tuples
from vfs.storage.backends.database.dialects import chunked
from vfs.storage.backends.database.indexing import _POSTING_BATCH_BYTES, _POSTING_COLUMNS
from vfs.storage.backends.database.lexical import _BLOCK_COLUMNS, _DF_COLUMNS, _DOC_COLUMNS, _base_term_idfs_stmt

ROWS = 20_000
Docs = list[tuple[int, str]]
Pieces = list[tuple[int, str, str]]


def ulid(number: int) -> str:
    """A distinct valid ULID text for row *number*."""
    digits, out = "0123456789ABCDEFGHJKMNPQRSTVWXYZ", ""
    for _ in range(26):
        out = digits[number & 31] + out
        number >>= 5
    return out


async def loose_path(store: Store, session, docs: Docs, pieces: Pieces, cell: dict) -> None:  # noqa: ANN001
    mark = time.process_time()
    blobs = gram_blobs(docs)
    cell["kernel_cpu"] = round(time.process_time() - mark, 4)
    grams = list(zip(*explode(blobs), strict=True))
    terms, lengths = term_rows([(i, c) for i, c, _e in pieces])
    lens = [(i, e.encode(), dl) for (i, _c, e), dl in zip(pieces, lengths, strict=True)]
    cell["cpu_before_insert"] = round(time.process_time() - mark, 4)
    await load_loose(store, session, "fresh_grams", grams)
    await load_loose(store, session, "fresh_terms", terms)
    await load_loose(store, session, "fresh_docs", lens)
    cell["rows"] = len(grams) + len(terms) + len(lens)


async def segment_path(store: Store, session, epoch: int, base: int | None, docs: Docs, pieces: Pieces, cell: dict) -> None:  # noqa: ANN001
    await segment_of_parts(store, session, epoch, base, [(docs, pieces)], cell)


async def segment_of_parts(store: Store, session, epoch: int, base: int | None, parts: Iterable[tuple[Docs, Pieces]], cell: dict) -> None:  # noqa: ANN001
    """One segment from its files in ascending id order, a part at a time, so only the index is held whole."""
    t, mark, rows = store.tables, time.process_time(), 0
    grams, words, held = postings_builder(), lexical_builder(), []
    for docs, pieces in parts:
        grams.add_raw_docs(docs)
        lengths = words.add_docs([(i, c) for i, c, _e in pieces])
        held += [(epoch, i, e, dl) for (i, _c, e), dl in zip(pieces, lengths, strict=True)]
    first = True
    while (batch := grams.next_posting_rows(epoch, ENCODING_DELTA_VARINT, _POSTING_BATCH_BYTES)) is not None:
        if first:
            cell["kernel_cpu"] = round(time.process_time() - mark, 4)
            first = False
        await bulk_insert_tuples(session, t.posting_list, _POSTING_COLUMNS, batch)
        rows += len(batch)
    del grams
    for at in range(0, len(held), ROWS):
        await bulk_insert_tuples(session, t.lex_docs, _DOC_COLUMNS, held[at : at + ROWS])
    rows += len(held)
    if base is None:
        n_docs, avg_dl = words.finish()
    else:
        s = t.lex_stats
        corpus = (await session.execute(select(s.c.n_docs, s.c.avg_dl).where(s.c.epoch == base))).one()
        vocabulary = words.vocabulary()
        known: dict[str, float] = {}
        for probe in chunked([term for term, _n in vocabulary], store.host.membership_budget):
            known.update((r[0], r[1]) for r in await session.execute(_base_term_idfs_stmt(t.lex_df, base, probe, store.host.profile)))
        weights = [known[term] if term in known else idf(n, corpus.n_docs + len(held)) for term, n in vocabulary]
        n_docs, avg_dl = words.finish_under(corpus.avg_dl, weights)
    await session.execute(insert(t.lex_stats), [{"epoch": epoch, "n_docs": n_docs, "avg_dl": avg_dl, "k1": BM25_K1, "b": BM25_B}])
    while (summaries := words.next_df_rows(epoch, ROWS)) is not None:
        await bulk_insert_tuples(session, t.lex_df, _DF_COLUMNS, summaries)
        rows += len(summaries)
    while (blocks := words.next_block_rows(epoch, ROWS)) is not None:
        await bulk_insert_tuples(session, t.lex_postings, _BLOCK_COLUMNS, blocks)
        rows += len(blocks)
    cell["rows"] = rows + 1
