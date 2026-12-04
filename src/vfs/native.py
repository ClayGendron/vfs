"""Seam to the Rust engine (``vfs._native``) — required, protocol-gated.

vfs has one engine. The compiled extension is built into every wheel by
maturin, and importing this module without it — or with a build whose
``PROTOCOL_VERSION`` does not match — raises ``ImportError`` naming the
fix. There is no pure-Python runtime fallback; readable reference
implementations live in ``tests/support/oracles`` as parity referees.

    from vfs.native import extension

    extension().tokenize(text)

Per-surface dispatch lives with each surface's **owner**, never here —
this module imports nothing from the rest of vfs, so any module may
import it without ordering hazards. ``vfs.models.code_grams`` owns the gram fold and the
gram gate, ``vfs.models.postings`` the builder, ``vfs.models.lexical``
the tokenizer, lexical builder and scorer, ``vfs.models.vector`` the
cosine top-k, ``vfs.pattern_matching`` the match law. The one surface served directly here is structure-aware
chunking.
"""

from __future__ import annotations

from typing import Any, Final

try:
    from vfs import _native as _ext
except ImportError as error:  # pragma: no cover - pinned by a subprocess test
    message = (
        "vfs requires its compiled extension vfs._native; reinstall the wheel "
        "or run `uv sync --reinstall-package vfs-py`"
    )
    raise ImportError(message) from error

EXPECTED_PROTOCOL: Final = 17

if _ext.PROTOCOL_VERSION != EXPECTED_PROTOCOL:  # pragma: no cover - pinned by a subprocess test
    message = (
        f"vfs._native speaks protocol {_ext.PROTOCOL_VERSION} but this vfs expects "
        f"{EXPECTED_PROTOCOL}; run `uv sync --reinstall-package vfs-py`"
    )
    raise ImportError(message)


# ---------------------------------------------------------------------------
# The engine
# ---------------------------------------------------------------------------


def extension() -> Any:
    """The live extension module — the handle every surface owner dispatches through.

    Callers treat the module as opaque and feature-test nothing: protocol
    acceptance already happened at import.
    """
    return _ext


# ---------------------------------------------------------------------------
# Structure-aware chunk spans
# ---------------------------------------------------------------------------


def structure_grammars() -> frozenset[str]:
    """Grammar names the engine can split structurally."""
    return frozenset(_ext.supported_grammars())


def chunk_spans(
    bodies: list[tuple[bytes, str]], *, chunk_size: int
) -> list[list[tuple[int, int, int, int, bool]] | None]:
    """Structure-aware chunk spans per ``(utf-8 body, grammar)`` pair.

    Bodies parse in parallel off the GIL. Per body: ``None`` when the
    structure path cannot serve it — unknown grammar, language load
    failure, a body over 4 GiB — and the caller falls back to its
    character splitter; otherwise ``(start, end, line_start, line_end,
    oversized)`` rows of byte offsets and 1-based lines. The caller
    slices text, filters whitespace-only chunks, and re-splits oversized
    leaves.
    """
    return _ext.chunk_spans(bodies, chunk_size=chunk_size)


# ---------------------------------------------------------------------------
# Glob programs
# ---------------------------------------------------------------------------


def glob_program(atoms: list[tuple[str, list[tuple[str, str]]]], *, fold: bool = False) -> Any:
    """The engine's matcher for one glob pattern, built from its atoms.

    Each atom is ``(op, ranges)`` in pattern order: ``lit`` with its one
    character as the range ``(c, c)``, ``class`` and ``nclass`` with
    sorted, disjoint ranges, and ``one``, ``star``, ``dot``, ``never``,
    ``sep``, ``mid`` and ``tail`` with none. The returned program's
    ``is_match(subject)`` answers whether the whole subject matches. With
    *fold*, the program matches under Unicode simple case folding, the
    fold grep's verifier uses. A malformed program raises ``ValueError``.
    """
    return _ext.GlobProgram(atoms, fold=fold)


def glob_set(
    programs: list[tuple[list[tuple[str, list[tuple[str, str]]]], bool]],
    groups: list[list[int]],
    *,
    budget: float | None,
    fold: bool = False,
) -> Any:
    """The engine's matcher for one call's glob programs, in groups.

    Each program is ``(atoms, by_path)``: its atoms in the shape
    :func:`glob_program` takes, and whether it matches the row's path
    (otherwise its leaf name). Each group lists program indices, at most
    64 groups. The set is built off the GIL under *budget*, wall seconds
    from call start, and ``None`` answers a build that reached it. The
    set's ``judge(rows, *, budget)`` takes ``(path, name)`` pairs and
    answers one verdict word per row, bit ``g`` set when a program of
    group ``g`` matches, with whether every row was judged; rows judged
    in parallel off the GIL, a row the budget stopped answering ``None``.
    With *fold*, every program matches under Unicode simple case folding.
    A malformed program or group raises ``ValueError``.
    """
    return _ext.glob_set(programs, groups, budget=budget, fold=fold)


# ---------------------------------------------------------------------------
# Markdown references
# ---------------------------------------------------------------------------


def markdown_refs(bodies: list[bytes]) -> list[list[tuple[str, str]]]:
    """Markdown references per UTF-8 body, parsed in parallel off the GIL.

    Per body, ``(destination, referring line)`` rows in document order:
    link, image and reference-definition destinations as written, and
    code spans shaped like a path; the line is folded to one bounded
    line. The caller decides what is an in-mount reference and resolves
    it.
    """
    return _ext.markdown_refs(bodies)
