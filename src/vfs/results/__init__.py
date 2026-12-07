"""The answers: what comes back from every VFS operation.

``envelope`` defines ``Outcome``, the envelope every answer shares, with
``Result``, an answer of rows, and ``ResultError``; ``kinds`` is the error
vocabulary; ``render`` and ``projection`` shape answers for output;
``execution`` defines ``Run``, what ``cli`` and ``exec`` return.
"""

from vfs.results.envelope import (
    Outcome,
    Result,
    ResultError,
    already_exists,
    classified,
    stale_vid,
    validation_message,
    wrong_kind,
)
from vfs.results.execution import Run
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
    "KindContract",
    "Outcome",
    "Result",
    "ResultError",
    "RetryClass",
    "Run",
    "Severity",
    "already_exists",
    "classified",
    "kind_family",
    "stale_vid",
    "validation_message",
    "wrong_kind",
]
