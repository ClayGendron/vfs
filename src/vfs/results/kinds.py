"""Error vocabulary and contract tables — what went wrong, on the wire.

The kind vocabulary (:class:`ErrorKind`), the severity trust tiers
(:class:`Severity`), and the normative per-kind contract table
(:data:`KIND_CONTRACTS` — phrase, retry class, agent hint, ``path``
referent) are defined in ``vfs.result_errors``, beneath identity, and re-exported
here as the very same objects for the envelope and the renderer. The
table owns every word a ``vfs.*`` error carries: the envelope composes
``message`` from the phrase, the renderer appends the hint and retry
directive, and no producer writes prose. :func:`kind_family` is the
normative dispatch rule for the hierarchical vocabulary.
"""

from __future__ import annotations

from vfs.result_errors import (
    DELETED_AT_KEY,
    ENGINE_ERROR_KEY,
    KIND_CONTRACTS,
    TARGET_KEY,
    TRASH_PATH_KEY,
    TRASH_ROOT_KEY,
    TRASHED_KEY,
    ErrorKind,
    KindContract,
    RetryClass,
    Severity,
    kind_family,
)

__all__ = [
    "DELETED_AT_KEY",
    "ENGINE_ERROR_KEY",
    "KIND_CONTRACTS",
    "TARGET_KEY",
    "TRASHED_KEY",
    "TRASH_PATH_KEY",
    "TRASH_ROOT_KEY",
    "ErrorKind",
    "KindContract",
    "RetryClass",
    "Severity",
    "kind_family",
]
