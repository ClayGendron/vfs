"""What ``rebuild`` and ``refresh`` answer with: what the index pass rendered, embedded, and reclaimed.

A storage's two index passes answer a :class:`Maintenance`. It holds no
rows; what the pass did is in three reports, each ``None`` when the pass
did not run or touch that step:

    done = await storage.rebuild()
    done.rendering      # the binaries the pass rendered to text, by outcome
    done.embedding      # the chunks the pass embedded, and with which model
    done.retention      # the expired trash and orphans a rebuild reclaimed
"""

from __future__ import annotations

from datetime import datetime  # noqa: TC003 — Pydantic needs datetime at runtime for RetentionReport
from typing import TYPE_CHECKING, Any, Final, NoReturn

from pydantic import BaseModel, ConfigDict

from vfs.results.envelope import Outcome, _validated_each

if TYPE_CHECKING:
    from collections.abc import Iterable

    from vfs.results.envelope import ResultError

_NO_MERGE: Final = "a Maintenance is not merged: an index pass runs on one storage, and its reports are not joined"

# ---------------------------------------------------------------------------
# The reports of an index pass
# ---------------------------------------------------------------------------


class RenderingReport(BaseModel):
    """What the rendering step of an index pass did, one count for each outcome of a binary.

    ``rendered`` binaries were rendered to text, ``empty`` rendered to
    nothing, ``unsupported`` have no renderer or none available,
    ``failed`` were refused by theirs, ``cached`` took a rendering an
    earlier pass made, and ``unrendered`` are still waiting for a pass.
    """

    model_config = ConfigDict(frozen=True)

    rendered: int = 0
    empty: int = 0
    unsupported: int = 0
    failed: int = 0
    cached: int = 0
    unrendered: int = 0


class EmbeddingReport(BaseModel):
    """What the embedding step of an index pass did, and the model it embedded with.

    ``embedded`` chunks got a vector from the provider and ``cached``
    took one already stored; ``tokens`` and ``requests`` are what the
    provider was sent; ``truncated`` inputs were cut to the model's
    limit, ``refused`` were rejected by the provider, and ``unembedded``
    chunks are still without a vector.
    """

    model_config = ConfigDict(frozen=True)

    model: str
    embedded: int = 0
    cached: int = 0
    tokens: int = 0
    requests: int = 0
    truncated: int = 0
    unembedded: int = 0
    refused: int = 0


class RetentionReport(BaseModel):
    """What the sliced trash retention pass of a ``rebuild`` removed, and when it ran.

    ``destroyed`` counts expired deleted roots removed with their sets,
    ``orphans_reclaimed`` counts orphaned body and version entry keys
    reclaimed past the age fence, ``history_removed`` counts expired
    trash-history file rows removed past the history lifetime, and
    ``ran_at`` is the UTC instant the pass read once for its cutoffs and
    fence.
    """

    model_config = ConfigDict(frozen=True)

    destroyed: int = 0
    orphans_reclaimed: int = 0
    history_removed: int = 0
    ran_at: datetime


# ---------------------------------------------------------------------------
# The answer of an index pass
# ---------------------------------------------------------------------------


class Maintenance(Outcome):
    """The answer of ``rebuild`` and ``refresh``: what the pass rendered, embedded, and reclaimed.

    ``rendering`` is ``None`` when the pass rendered nothing and nothing
    is waiting, ``embedding`` is ``None`` when no embedder is configured
    or the pass did not reach the step, and ``retention`` is populated by
    a completed ``rebuild`` (``None`` on ``refresh`` or when ``rebuild``
    did not complete retention). The pass's warnings, and its failure if
    it had one, are the envelope's ``errors``. The answer has no rows and
    no length.
    """

    rendering: RenderingReport | None = None
    embedding: EmbeddingReport | None = None
    retention: RetentionReport | None = None

    @classmethod
    def merge(cls, results: Iterable[Outcome], *, op: str | None = None) -> NoReturn:
        """Raise ``TypeError``: a ``Maintenance`` has no merge, and so no fan-out merge either.

        An index pass runs on one storage, so no two answers are joined,
        and a join that dropped the reports would read as a pass that
        touched nothing. :meth:`Outcome.merge` still joins the envelopes.
        """
        raise TypeError(_NO_MERGE)

    @classmethod
    def _validated_items(cls, data: dict[str, Any]) -> tuple[dict[str, Any], list[ResultError]]:
        """The three reports of *data*, each validated alone and a bad one quarantined, then the errors."""
        kept: dict[str, Any] = {}
        bad: list[ResultError] = []
        for name, model in (
            ("rendering", RenderingReport),
            ("embedding", EmbeddingReport),
            ("retention", RetentionReport),
        ):
            raw = data.pop(name, None)
            if raw is not None:
                reports, quarantined = _validated_each([raw], model, f"{name} report")
                kept[name] = reports[0] if reports else None
                bad += quarantined
        _, errors = super()._validated_items(data)
        return kept, bad + errors
