"""The result envelope: what comes back from every VFS operation.

``envelope`` defines ``Result``/``ResultError``; ``kinds`` is the error
vocabulary; ``render`` and ``projection`` shape results for output;
``execution`` defines ``ExecResult``, what ``exec`` returns.
"""

from vfs.results.envelope import (
    Result,
    ResultError,
    already_exists,
    classified,
    stale_vid,
    validation_message,
    wrong_kind,
)
from vfs.results.execution import ExecResult
from vfs.results.kinds import (
    KIND_CONTRACTS,
    ErrorKind,
    KindContract,
    RetryClass,
    Severity,
    kind_family,
)

__all__ = [
    "KIND_CONTRACTS",
    "ErrorKind",
    "ExecResult",
    "KindContract",
    "Result",
    "ResultError",
    "RetryClass",
    "Severity",
    "already_exists",
    "classified",
    "kind_family",
    "stale_vid",
    "validation_message",
    "wrong_kind",
]
