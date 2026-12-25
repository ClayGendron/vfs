"""The markdown reference extractor — link text to candidate in-mount paths.

:func:`extract_links` hands a batch of document bodies to a pool of
grammar workers, which walk the tree-sitter-markdown block and inline
trees and answer with every destination they hold — inline links, images,
reference definitions, and code spans shaped like a path — with the
line that holds it. :func:`plan_links` is one body's half of that, for a
caller that parses other things in the same call. This module then keeps the in-mount-shaped ones (a
URL, a protocol-relative ``//`` and an anchor-only destination are not
references; fragments and queries come off) and :func:`link_candidates`
turns one reference into the in-mount paths it may denote, in
resolution order. Storage probes those against the live tree and mints
the ``links`` edges; nothing here touches a session.

Example::

    >>> [refs] = extract_links(["See [the spec](../specs/138/spec.md) and `base.py`."], grammars=pool)
    >>> [ref.dest for ref in refs]
    ['../specs/138/spec.md', 'base.py']
    >>> link_candidates(Path("/context/research/memo.md"), "../specs/138/spec.md")
    ('/context/specs/138/spec.md', '/specs/138/spec.md')
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.grammar import reference_request
from vfs.paths import Path

if TYPE_CHECKING:
    from collections.abc import Sequence

    from vfs.grammar import GrammarPool, ReferenceRow, Request

# The extractor version stamped beside the body hash on every entry; a bump
# re-extracts every document once, the chunker's generation law.
LINK_GENERATION: Final = 2

# The edge type the markdown extractor mints — one segment, never ``fs``.
LINK_EDGE_TYPE: Final = "links"

# Extensions the markdown extractor reads, as ``Path.ext`` spells them.
MARKDOWN_EXTENSIONS: Final = frozenset({"md", "markdown"})

# The referring line is stored folded to one line of at most this many chars.
MAX_LINK_CONTEXT_LENGTH: Final = 256

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


class LinkRef(NamedTuple):
    """One reference found in a document: its destination text and the referring line."""

    dest: str
    context: str


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def link_generation() -> str:
    """The extractor generation stamped onto stored link state."""
    return f"md:{LINK_GENERATION}"


def plain_link_generation() -> str:
    """The stamp of a file whose references were not read, since the host could start no worker to parse for them."""
    return f"{link_generation()}:plain"


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


class ReferencePlan(NamedTuple):
    """What one body asks of the pool for its references; ``request`` is ``None`` for a body that can hold none."""

    request: Request[list[ReferenceRow]] | None

    def refs(self, answer: Any) -> list[LinkRef]:
        """Return the in-mount-shaped references of *answer*, none where it holds no rows.

        A parse that failed gives no reference: a list that ends where the
        fault fell would look complete.
        """
        rows = answer if isinstance(answer, list) else []
        cleaned = ((clean_dest(raw), context) for raw, context in rows)
        return [LinkRef(dest, context) for dest, context in cleaned if dest is not None]


def plan_links(body: str) -> ReferencePlan:
    """Plan the extraction of one Markdown body's references."""
    return ReferencePlan(reference_request(body.encode()) if body.strip() else None)


def extract_links(bodies: Sequence[str], *, grammars: GrammarPool) -> list[list[LinkRef]]:
    """Return every in-mount-shaped reference of each body, in document order.

    The bodies are parsed beside each other by the workers of *grammars*;
    each body's rows are filtered to in-mount shapes and their fragments and
    queries dropped. A body whose parse failed gives no reference.
    """
    plans = [plan_links(body) for body in bodies]
    answers = iter(grammars.ask([plan.request for plan in plans if plan.request is not None]))
    return [plan.refs(None if plan.request is None else next(answers)) for plan in plans]


def clean_dest(raw: str) -> str | None:
    """The path part of a destination, or ``None`` when it is not an in-mount reference."""
    dest = raw.split("#", 1)[0].split("?", 1)[0].strip()
    if not dest or dest.startswith("//") or _SCHEME.match(dest):
        return None
    return dest


# ---------------------------------------------------------------------------
# Resolution candidates
# ---------------------------------------------------------------------------


def link_candidates(document: Path, dest: str) -> tuple[Path, ...]:
    """The in-mount paths *dest* may denote from *document*, in resolution order.

    A destination starting with ``/`` is root-anchored and yields one
    candidate; any other yields the document-directory join first and
    the root join second. ``..`` clamps at the root, as every vfs path
    does. A candidate that is structurally invalid, the root itself, or
    inside the reserved metadata scope is dropped; a trailing ``/`` is
    insignificant, so a directory reference resolves like a file's.
    """
    dest = dest.rstrip("/") or dest
    joins = (dest,) if dest.startswith("/") else (f"{document.parent_dir}/{dest}", f"/{dest}")
    candidates: list[Path] = []
    for joined in joins:
        try:
            candidate = Path(joined)
        except ValueError:
            continue
        if candidate == "/" or candidate.is_meta or candidate in candidates:
            continue
        candidates.append(candidate)
    return tuple(candidates)
