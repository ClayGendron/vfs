"""The rendered line of each landed refusal a renderer led by ``retryable`` would change, before and after.

The change measured: where the kind's retry class is ``transient`` and the error's own ``retryable`` is false,
``_error_line`` ends the line with one fixed never-hint and ``(retry: never)`` instead of the kind's hint and class.
Each refusal is built as its producer builds it on this tree (kind, locus, severity, detail, data, flag), with a
runtime part of a detail written as <...>; ``before`` is this tree's renderer, ``after`` the changed one.
A ``refresh`` kind is left out: a non-retryable conflict is told to read first, which its class already says.
No server needed.

    uv run python agents/<work dir>/probes/p07_the_lines_a_retryable_led_renderer_would_change.py
"""

from __future__ import annotations

from vfs.paths import Path
from vfs.results import ErrorKind, ResultError, Severity, classified
from vfs.results.kinds import KIND_CONTRACTS, RetryClass, kind_family
from vfs.results.render import _error_line
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE

NEVER_HINT = "Retrying the same call will not help; the message says what to change."

assert POSTGRESQL.vector_function is not None and SQLITE.vector_function is not None
ROOT = Path("/")
LANDED: list[tuple[str, ResultError]] = [
    ("mounts.py:369", classified(ErrorKind.backend_unavailable, ROOT, detail="the transport failed: <exc>")),
    ("sync.py:726, :735", classified(ErrorKind.backend_unavailable, detail="the filesystem is closed")),
    (
        "base.py:1236",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="the trash is swept, and the kernel's expired records were not removed: <message>",
        ),
    ),
    (
        "base.py:2945",
        classified(ErrorKind.busy, Path("/m"), detail="a mount point, or contains one; unmount first"),
    ),
    ("base.py:3111", classified(ErrorKind.backend_unavailable, ROOT, detail="the transport failed: <exc>")),
    ("base.py:3203", classified(ErrorKind.backend_unavailable, detail="the filesystem is closed")),
    ("shell/host.py:293", classified(ErrorKind.cancelled)),
    ("shell/host.py:295", classified(ErrorKind.timeout, detail="the line's deadline passed")),
    (
        "storage/backends/database/maintenance.py:750",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="the embedding model changed since the last rebuild; run rebuild",
            retryable=False,
        ),
    ),
    (
        "storage/backends/database/maintenance.py:839 (entries given)",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="embedding stopped after <n> answered requests: <reason>; the chunks this pass left without a "
            "vector are embedded by the next rebuild",
            retryable=False,
            data={"provider": "<model>"},
        ),
    ),
    (
        "storage/backends/database/backend.py:653",
        classified(
            ErrorKind.unavailable,
            severity=Severity.info,
            detail="no embedding provider is configured; the lexical leg alone answered",
            data={"leg": "vector", "reason": "no_provider"},
        ),
    ),
    (
        "storage/backends/database/signals.py:232",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="signal 'boost' not applied: <reason>",
            data={"leg": "signal", "signal": "boost", "reason": "<reason>"},
        ),
    ),
    (
        "storage/backends/database/engine.py:332",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="the planner-statistics detection inside a write failed at <statement>: <origin>; the write is "
            "committed and the next write detects again",
        ),
    ),
    (
        "storage/backends/database/engine.py:499 (the missing vector function, Postgres)",
        classified(ErrorKind.unavailable, detail=POSTGRESQL.vector_function.missing),
    ),
    (
        "storage/backends/database/engine.py:499 (the missing vector function, SQLite)",
        classified(ErrorKind.unavailable, detail=SQLITE.vector_function.missing),
    ),
    (
        "storage/backends/database/engine.py:532",
        classified(
            ErrorKind.unavailable,
            detail="the database is inconsistently provisioned: existing rows conflict with first touch but no "
            "schema-version row is present; repair or re-provision the mount",
        ),
    ),
    (
        "storage/backends/database/engine.py:784",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="a background planner-statistics pass after an earlier write failed at <statement>: <origin>; "
            "that write is committed, this call is unaffected, and the next crossing write retries the pass",
        ),
    ),
    (
        "storage/backends/database/indexing.py:493",
        classified(ErrorKind.unavailable, retryable=False, detail="no index is published yet; run rebuild"),
    ),
    (
        "storage/backends/database/indexing.py:497",
        classified(ErrorKind.unavailable, retryable=False, detail="the published index holds no text yet; run rebuild"),
    ),
    (
        "storage/backends/database/indexing.py:502",
        classified(
            ErrorKind.unavailable,
            retryable=False,
            detail="the published index was built under other index options (a format, gram-option or "
            "chunk-generation change); run rebuild",
        ),
    ),
    (
        "kernel_store/store.py:257",
        classified(
            ErrorKind.unavailable,
            severity=Severity.warning,
            detail="the change is committed, and the kernel's record of it was not written: <message>",
        ),
    ),
    ("kernel_store/store.py:551, :615", classified(ErrorKind.backend_unavailable, detail="the filesystem is closed")),
    (
        "kernel_store/store.py:802",
        classified(
            ErrorKind.unavailable,
            detail="the role may not make or write the kernel's tables in <label>: make them once with a role that "
            "may, and grant this role SELECT, INSERT, UPDATE and DELETE on these tables: <names>",
        ),
    ),
]


def after(error: ResultError) -> str:
    """The changed renderer: a transient kind on a non-retryable error ends in the never-hint."""
    family = kind_family(error.kind)
    if family is None or error.retryable or KIND_CONTRACTS[family].retry_class is not RetryClass.transient:
        return _error_line(error)
    bare = error.model_copy(update={"kind": "x.probe.bare"})
    return _error_line(bare) + f" — {NEVER_HINT} (retry: never)"


def main() -> None:
    changed = 0
    for site, error in LANDED:
        before_line, after_line = _error_line(error), after(error)
        changed += before_line != after_line
        print(f"{site} [{error.kind}, retryable={error.retryable}]")
        print(f"  before: {before_line}")
        print(f"  after:  {after_line}")
    print(f"{changed} of {len(LANDED)} landed producer sites render a changed line")
    flagged = classified(ErrorKind.unavailable, retryable=True, detail="First touch failed: <origin>")
    print("unchanged where retryable is true:", _error_line(flagged) == after(flagged))
    stale = classified(ErrorKind.conflict, Path("/f"), detail="the vid required is not the vid of what is stored")
    print("unchanged for a non-retryable conflict (refresh):", _error_line(stale) == after(stale))


if __name__ == "__main__":
    main()
