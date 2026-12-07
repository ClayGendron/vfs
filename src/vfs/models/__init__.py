"""Domain models: what the VFS stores and observes.

``entry`` holds the namespace ``Entry`` plus the rows an answer holds
(``EntryRow``, ``Change``, ``GrepHit`` with its ``GrepLine``, ``SearchHit``
with its ``SearchRegion``, ``Observation``, ``EdgeChange``);
``chunk``, ``version``, and ``edge`` are the entry-scoped metadata models,
one per table; ``rows``, ``vector``, ``versioning``, ``chunking``, and
``code_grams`` carry the supporting column, embedding, and content machinery.
"""

from vfs.models.chunk import Chunk
from vfs.models.edge import Edge
from vfs.models.entry import (
    CONTENT_KINDS,
    ENTRY_OWNED_MIRRORS,
    MEASURED_BODY,
    OBSERVATION_MIRROR_FIELDS,
    OBSERVATION_MIRROR_OWNERS,
    OBSERVATION_QUERY_FIELDS,
    Change,
    ChangeStatus,
    ContentHash,
    EdgeChange,
    Entry,
    EntryRow,
    GrepHit,
    GrepLine,
    Observation,
    Row,
    SearchHit,
    SearchRegion,
    encoded_at_creation,
)
from vfs.models.media import RENDER_STATUSES, RENDERED_STATUSES, SOURCES, RenderStatus, Source, sniff_mime
from vfs.models.version import (
    MEASURE_OFFLOAD_BYTES,
    BodyMetrics,
    Version,
    content_digest,
    line_count,
    measure_bytes,
    measure_text,
)

__all__ = [
    "CONTENT_KINDS",
    "ENTRY_OWNED_MIRRORS",
    "MEASURED_BODY",
    "MEASURE_OFFLOAD_BYTES",
    "OBSERVATION_MIRROR_FIELDS",
    "OBSERVATION_MIRROR_OWNERS",
    "OBSERVATION_QUERY_FIELDS",
    "RENDERED_STATUSES",
    "RENDER_STATUSES",
    "SOURCES",
    "BodyMetrics",
    "Change",
    "ChangeStatus",
    "Chunk",
    "ContentHash",
    "Edge",
    "EdgeChange",
    "Entry",
    "EntryRow",
    "GrepHit",
    "GrepLine",
    "Observation",
    "RenderStatus",
    "Row",
    "SearchHit",
    "SearchRegion",
    "Source",
    "Version",
    "content_digest",
    "encoded_at_creation",
    "line_count",
    "measure_bytes",
    "measure_text",
    "sniff_mime",
]
