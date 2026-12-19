"""What ``search`` answers with: ranked hits, and how the ranking was made.

A :class:`Ranking` is an answer of :class:`~vfs.models.entry.SearchHit`
rows, best first, with two facts about the one search that made it:

    ranked = fs.search("refund policy")
    ranked.rows[0].score          # the best hit's relevance
    ranked.legs["lexical"]        # how many rows the lexical leg found
"""

from __future__ import annotations

from typing import Any, Self

from vfs.models import SearchHit
from vfs.results.envelope import Rows, sanitize_bytes

# ---------------------------------------------------------------------------
# The answer of a search
# ---------------------------------------------------------------------------


class Ranking(Rows[SearchHit]):
    """The answer of ``search``: its hits, best first, with how the ranking was made.

    ``legs`` says what each leg of the ranking did: the lexical leg, the
    vector leg, how the two were fused, and, after a merge of several
    mounts, what the merge did under ``merge`` and each mount's own legs
    under ``mounts``. The lexical leg's ``terms`` names the query terms
    the index holds; to a caller who may not read every row, only those
    a row of its answer holds. ``lexical_stats`` is the corpus statistics the
    lexical leg scored against (``n_docs``, ``avg_dl`` and each term's
    ``df`` and ``idf``) over the whole index, which a merge of several
    mounts sums so that every mount's rows are scored against one
    corpus. A storage sends them to the system caller and to a file
    system merging its mounts, and to no other caller, since a ``df``
    counts documents the caller may not read. Both are ``None`` on an
    answer no search made, such as a refusal; a file system's answer
    holds no ``legs`` when no mount found a row, and never holds
    ``lexical_stats``.

    The two describe one search, so nothing that joins answers carries
    them: ``&``, ``|`` and ``-`` answer a plain ``Rows[SearchHit]``, and a
    merge answers a ``Ranking`` that holds neither.
    """

    legs: dict[str, Any] | None = None
    lexical_stats: dict[str, Any] | None = None

    def _sanitized_for_payload(self, *, include_bytes: bool) -> Self:
        base = super()._sanitized_for_payload(include_bytes=include_bytes)
        updates: dict[str, Any] = {}
        if base.legs is not None:
            sanitized_legs = sanitize_bytes(base.legs, include_bytes=include_bytes)
            if sanitized_legs is not base.legs:
                updates["legs"] = sanitized_legs
        if base.lexical_stats is not None:
            sanitized_stats = sanitize_bytes(base.lexical_stats, include_bytes=include_bytes)
            if sanitized_stats is not base.lexical_stats:
                updates["lexical_stats"] = sanitized_stats
        return base.model_copy(update=updates) if updates else base
