"""The ``Edge`` model — one typed relation between two files.

An edge is entry-scoped metadata, not a namespace entry: its identity is
``(source, target, edge_type)`` — mirroring the ``edges`` table's
``(source_id, target_id, edge_type)`` key. It carries no ``path`` or ``name``
and is never placed in the namespace; traversal is a verb over rows, never a
directory listing.

Construction is the validation door: an endpoint is never the root, the
meta root ``/.vfs`` itself, or a path of the trash view beneath it. Any
other path beneath ``/.vfs`` is admitted, because the kernel alone builds
one: it hands a storage a connected server's tool's seam address,
``/.vfs/mcp/<server>/tools/<name>``, where the root storage keeps the
empty anchor row an edge at such a tool names, and no face reaches the
model with such a path. A tool of ``/bin`` is a stored file and needs none. ``edge_type`` must be a
lawful single segment, and ``weight`` and ``distance``, when given, must be
finite floats. Edges are caller-authored *except* the filesystem
hierarchy family: the reserved ``"fs"`` type is refused here because storage
mints those rows directly at the row layer, mirroring ``parent_id`` — no
caller, and no domain model, ever holds one.

``source`` and ``target`` are ``/``-rooted when the model is built. A relative
spelling of either end given as a plain string is also kept, privately, for
the tool context that receives the edge, which reads it from the tool's
working directory, each end on its own; it is in no dump and no JSON, and is
compared by ``==``.
"""

from __future__ import annotations

import math
from typing import Any, Final

from pydantic import BaseModel, ModelWrapValidatorHandler, PrivateAttr, ValidationInfo, field_validator, model_validator

from vfs.models.entry import relative_spelling
from vfs.paths import METADATA_ROOT, Path, is_trash_path, validate_segment

# The storage-minted hierarchy-mirror edge type. Refused at the model and at
# the verb gate; row-layer minting is the only writer.
RESERVED_EDGE_TYPE: Final = "fs"

# The provenance stamped on edges the rebuild extractors mint from content.
# Only the extractor deletes rows carrying it; a verb touch re-stamps them.
EXTRACTED_PROVENANCE: Final = "extracted"


class Edge(BaseModel):
    """One directed, typed edge between two stored entries; see the module docstring for the ends admitted."""

    source: Path
    target: Path
    edge_type: str
    weight: float | None = None
    distance: float | None = None

    # The caller's relative spelling of each end, kept for a tool's context; None when absolute.
    _relative_source: str | None = PrivateAttr(default=None)
    _relative_target: str | None = PrivateAttr(default=None)

    @model_validator(mode="wrap")
    @classmethod
    def _keep_relative_spelling(cls, data: Any, handler: ModelWrapValidatorHandler[Edge]) -> Edge:
        """Keep the caller's relative spelling of each end beside the ``/``-rooted end it built."""
        edge = handler(data)
        if isinstance(data, dict):
            if (source := relative_spelling(data.get("source"))) is not None:
                edge._relative_source = source
            if (target := relative_spelling(data.get("target"))) is not None:
                edge._relative_target = target
        return edge

    @field_validator("weight", "distance")
    @classmethod
    def _must_be_finite(cls, value: float | None, info: ValidationInfo) -> float | None:
        if value is not None and not math.isfinite(value):
            msg = f"{info.field_name} must be finite, got {value}"
            raise ValueError(msg)
        return value

    @model_validator(mode="after")
    def _validate_shape(self) -> Edge:
        for label, endpoint in (("source", self.source), ("target", self.target)):
            if endpoint == "/":
                msg = f"{label} must not be the root"
                raise ValueError(msg)
            if endpoint == METADATA_ROOT or is_trash_path(endpoint):
                msg = f"{label} must not be a reserved metadata path: {endpoint}"
                raise ValueError(msg)
        validate_segment(self.edge_type, "edge_type")
        if self.edge_type == RESERVED_EDGE_TYPE:
            msg = f"edge_type {RESERVED_EDGE_TYPE!r} is reserved for the storage-minted hierarchy mirror"
            raise ValueError(msg)
        return self
