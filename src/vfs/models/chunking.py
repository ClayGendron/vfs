"""Chunking — split file content into indexable pieces.

Two splitters cover every file type:

- **Recursive character splitter** (LangChain-style): split content into
  chunks no larger than *chunk_size* by trying separators in priority order —
  paragraph, line, word, then a fixed-size fallback for runs with no
  separator. The separator is kept attached to the piece preceding it,
  adjacent pieces are greedily merged up to the budget, and any single piece
  still over budget recurses into the next separator. With no overlap, the
  concatenation of the emitted chunks reconstructs the input exactly.
- **Structure-aware splitter** (tree-sitter, in a grammar worker): a
  worker process parses and walks every supported file type — code,
  markup, config, data, markdown — and answers with chunk spans on real
  syntax-tree boundaries; this module slices the text, drops
  whitespace-only chunks, and re-splits oversized indivisible leaves with
  the recursive splitter. The grammar for a file is resolved from its
  extension by :func:`grammar_for_extension`; the recursive splitter
  remains the fallback for extensions with no grammar, and for a body whose
  parse failed. ``split_notebook`` routes each Jupyter cell to the grammar
  its cell type and kernel imply.

A split has two halves, so one call of the pool can hold the parses of many
files. :func:`plan_code` and :func:`plan_notebook` each answer a
:class:`SplitPlan`: the request a body needs of a
:class:`~vfs.grammar.GrammarPool`, if it needs one, and the function that
turns the answer into chunks. ``split_code``, ``split_code_batch`` and
``split_notebook`` do both halves over the pool they are given.

Any content of at least ``GRAM_SIZE`` bytes (the smallest indexable unit)
yields at least one chunk — except on the structure path, where an
over-budget whitespace-only body yields none by design (every span is
strip-filtered); shorter content yields none. ``split_code`` and
``split_notebook`` route their fits-in-one-chunk and fallback cases through
``split_with_line_ranges`` so small files and cells chunk under the same rule.

Unit: ``chunk_size`` is measured in characters for ``recursive_text_split`` /
``split_with_line_ranges``; ``split_code`` measures UTF-8 bytes on the
structure path and delegates oversized leaves to the character splitter
(where a byte budget bounds a character budget for ASCII-dominant code,
which is the regime that matters).

Worker note: no body is parsed in this process. A body whose parse ended
its worker, or passed one of the pool's bounds, takes the recursive
character splitter for the whole of its text, and so does every body on a
host that can start no worker. A notebook is one body: a fault in one cell
splits every cell plainly, each still as its own cell.

Exception floor: no shape the write gate admits raises out of the
splitter — any body either splits by its route or degrades to a coarser
split. Deep-nested notebook JSON that overruns the parser's recursion
budget takes the recursive fallback like any other malformed body. Lone
surrogates and null bytes — which ``json.loads`` manufactures from
admitted pure-ASCII escapes and no chunk may carry (surrogates cannot
encode to UTF-8; NUL is invalid in SQL text) — are scrubbed to U+FFFD,
one character for one, before any chunk is cut, so line ranges and
chunk boundaries are unchanged by the scrub. The scrub runs before a body
is planned, so the worker and the plain splitter see the same body.
"""

from __future__ import annotations

import json
from bisect import bisect_left
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Any, Final, NamedTuple

from vfs.grammar import chunk_request
from vfs.models.code_grams import GRAM_SIZE, normalize_content
from vfs.native import structure_grammars

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from vfs.grammar import GrammarPool, Request, SpanRow

# Separator priority for the recursive character splitter.
DEFAULT_SEPARATORS: tuple[str, ...] = ("\n\n", "\n", " ", "")

# Extension (no leading dot) → grammar name. The markdown grammar is heading-
# hierarchical, so markdown rides the same walker as code.
EXTENSION_TO_GRAMMAR: dict[str, str] = {
    # docs / literate
    "md": "markdown",
    "mdx": "markdown",
    "markdown": "markdown",
    "rmd": "markdown",
    "qmd": "markdown",
    # python
    "py": "python",
    "pyi": "python",
    # systems / compiled
    "rs": "rust",
    "go": "go",
    "c": "c",
    "h": "c",
    "cc": "cpp",
    "cpp": "cpp",
    "cxx": "cpp",
    "hpp": "cpp",
    "hh": "cpp",
    "hxx": "cpp",
    "cu": "cuda",
    "zig": "zig",
    "d": "d",
    "nim": "nim",
    "odin": "odin",
    # jvm / .net
    "java": "java",
    "kt": "kotlin",
    "kts": "kotlin",
    "scala": "scala",
    "groovy": "groovy",
    "cs": "csharp",
    "fs": "fsharp",
    "vb": "vb",
    # web / scripting
    "js": "javascript",
    "mjs": "javascript",
    "cjs": "javascript",
    "jsx": "javascript",
    "ts": "typescript",
    "mts": "typescript",
    "cts": "typescript",
    "tsx": "tsx",
    "vue": "vue",
    "svelte": "svelte",
    "astro": "astro",
    "php": "php",
    "rb": "ruby",
    "lua": "lua",
    "pl": "perl",
    "pm": "perl",
    "r": "r",
    "jl": "julia",
    "dart": "dart",
    "ex": "elixir",
    "exs": "elixir",
    "erl": "erlang",
    "clj": "clojure",
    "cljs": "clojure",
    "hs": "haskell",
    "ml": "ocaml",
    "swift": "swift",
    "elm": "elm",
    "gleam": "gleam",
    "sol": "solidity",
    "tcl": "tcl",
    # shell
    "sh": "bash",
    "bash": "bash",
    "zsh": "bash",
    "fish": "fish",
    "ps1": "powershell",
    "psm1": "powershell",
    # markup / config / data
    "html": "html",
    "htm": "html",
    "xml": "xml",
    "css": "css",
    "scss": "scss",
    "less": "less",
    "json": "json",
    "json5": "json5",
    "yaml": "yaml",
    "yml": "yaml",
    "toml": "toml",
    "ini": "ini",
    "rst": "rst",
    "tex": "latex",
    "sql": "sql",
    "graphql": "graphql",
    "gql": "graphql",
    "proto": "proto",
    "tf": "terraform",
    "hcl": "hcl",
    "cmake": "cmake",
    "mk": "make",
    "nix": "nix",
    "vim": "vim",
    "csv": "csv",
    "tsv": "tsv",
}

# Mapped grammar names with no usable crate in the native registry; their
# extensions take the character splitter, exactly like unmapped extensions.
# Pinned against the live registry by the coverage-contract test.
STRUCTURE_FALLBACK_GRAMMARS: Final = frozenset({"astro", "clojure", "csv", "json5", "latex", "tcl", "tsv", "vb", "vue"})

# Bumped deliberately when a grammar crate or walker change alters chunk
# shapes; the chunk fixtures regenerate in the same landing. Generation 3
# widens a cut over text the grammar left out of its tree.
CHUNK_GENERATION: Final = 3

NOTEBOOK_EXTENSION = "ipynb"

# The grammars a worker can parse, read once: it holds the same build of the extension as this process.
_KNOWN_GRAMMARS: Final = structure_grammars()


def chunk_generation() -> str:
    """The engine + grammar generation stamped onto stored chunk state.

    Stored chunks derived under any other value are stale by law: a
    declared generation bump re-dirties them, so shapes from different
    splitters never silently coexist. The ``rust:`` prefix is the stamp
    existing stores carry from when an engine could be selected; it stays
    a literal so no store is re-dirtied for nothing.
    """
    return f"rust:{CHUNK_GENERATION}"


def plain_chunk_generation() -> str:
    """The stamp of chunks cut by the plain splitter where the host could start no worker to parse for them.

    A host that can start one reads it as stale, and a host that cannot
    reads it as current. So the file is split again by the first rebuild
    that can parse it, and never undone by one that cannot.
    """
    return f"{chunk_generation()}:plain"


# ---------------------------------------------------------------------------
# Grammar resolution
# ---------------------------------------------------------------------------


def grammar_for_extension(ext: str | None) -> str | None:
    """Resolve a tree-sitter grammar name from a file extension (no leading dot).

    Returns ``None`` for the notebook extension (handled by
    :func:`split_notebook`) and for any extension with no mapped grammar.
    """
    if not ext or ext == NOTEBOOK_EXTENSION:
        return None
    return EXTENSION_TO_GRAMMAR.get(ext)


# ---------------------------------------------------------------------------
# Recursive character splitting
# ---------------------------------------------------------------------------


def recursive_text_split(
    content: str,
    *,
    chunk_size: int = 2048,
    separators: tuple[str, ...] = DEFAULT_SEPARATORS,
) -> list[str]:
    """Split *content* into pieces no larger than *chunk_size* characters.

    Returns ``[]`` for sub-trigram content, otherwise a non-empty list whose
    concatenation equals *content*.
    """
    if len(normalize_content(content)) < GRAM_SIZE:
        return []
    return _recursive_split(content, chunk_size, separators)


def split_with_line_ranges(
    content: str,
    *,
    chunk_size: int = 2048,
    separators: tuple[str, ...] = DEFAULT_SEPARATORS,
) -> list[tuple[str, int, int]]:
    """Return ``(chunk_text, line_start, line_end)`` for each emitted chunk.

    Lines are 1-indexed; ``line_end`` is the line containing the chunk's last
    character. A chunk that lives entirely inside a single oversized line has
    ``line_start == line_end``. Returns ``[]`` only for sub-trigram content.
    """
    pieces = recursive_text_split(content, chunk_size=chunk_size, separators=separators)
    if not pieces:
        return []
    newlines: list[int] = [i for i, c in enumerate(content) if c == "\n"]
    out: list[tuple[str, int, int]] = []
    pos = 0
    for piece in pieces:
        start = pos
        end = pos + len(piece)
        line_start = bisect_left(newlines, start) + 1
        line_end = bisect_left(newlines, end - 1) + 1 if end > start else line_start
        out.append((piece, line_start, line_end))
        pos = end
    return out


# ---------------------------------------------------------------------------
# Structure-aware splitting
# ---------------------------------------------------------------------------


class SplitPlan(NamedTuple):
    """How one body will be split: what it asks of the pool, and how the answer becomes chunks.

    ``request`` is ``None`` for a body that needs no parse. ``label`` names
    the body in a count of faults: its grammar, or ``notebook``.
    """

    label: str
    request: Request[list[list[SpanRow] | None]] | None
    cut: Callable[[list[list[SpanRow] | None] | None], list[tuple[str, int, int]]]

    def pieces(self, answer: Any) -> list[tuple[str, int, int]]:
        """Return the ``(text, line_start, line_end)`` chunks, split plainly where *answer* holds no rows."""
        return self.cut(answer if isinstance(answer, list) else None)


def plan_plain(content: str) -> SplitPlan:
    """Plan the split of a body with no grammar, by the recursive splitter."""
    return SplitPlan("plain", None, lambda _answer: split_with_line_ranges(content))


def plan_code(content: str, *, language: str, chunk_size: int = 2048) -> SplitPlan:
    """Plan the split of *content* by its tree-sitter *language*; see :func:`split_code`.

    Unstorable characters are scrubbed to U+FFFD at this door (module
    docstring), so every chunk is storable text.
    """
    return _plan_cells(language, [_cell(content, language, chunk_size, 0)], chunk_size)


def split_code(
    content: str,
    *,
    language: str,
    grammars: GrammarPool,
    chunk_size: int = 2048,
) -> list[tuple[str, int, int]]:
    """Structure-aware split of *content* using its tree-sitter *language*.

    Returns ``(chunk_text, line_start, line_end)`` tuples (1-indexed lines).
    Content that fits one chunk yields a single whole-content piece;
    sub-trigram content yields ``[]``. Boundaries fall on syntax-tree node
    edges, which a worker of *grammars* finds. A merged span that is itself
    an oversized indivisible leaf falls back to the recursive separator
    splitter per span; when no worker gives the spans — an unknown grammar,
    a parse that failed, a host that can start no worker — the recursive
    splitter takes the whole file. *chunk_size* is measured in UTF-8 bytes
    on the structure path.
    """
    return split_code_batch([(content, language)], grammars=grammars, chunk_size=chunk_size)[0]


def split_code_batch(
    items: Sequence[tuple[str, str]],
    *,
    grammars: GrammarPool,
    chunk_size: int = 2048,
) -> list[list[tuple[str, int, int]]]:
    """:func:`split_code` for many ``(content, language)`` pairs at once.

    The bodies over one chunk are parsed beside each other, one a worker;
    results are index-aligned with the input. A body that fits one chunk
    asks for no parse.
    """
    plans = [plan_code(content, language=language, chunk_size=chunk_size) for content, language in items]
    return split_planned(plans, grammars)


def split_planned(plans: Sequence[SplitPlan], grammars: GrammarPool) -> list[list[tuple[str, int, int]]]:
    """Return the chunks of each plan, in order, after one call of *grammars* for the bodies that need it."""
    asked = [plan.request for plan in plans if plan.request is not None]
    answers = iter(grammars.ask(asked))
    return [plan.pieces(None if plan.request is None else next(answers)) for plan in plans]


# Notebook kernel display language → grammar, when it differs from the grammar
# name. Unmapped kernels are used as-is and fall back if no such grammar exists.
_KERNEL_TO_GRAMMAR: dict[str, str] = {
    "python3": "python",
    "ipython": "python",
    "c++": "cpp",
    "c#": "csharp",
}


def split_notebook(
    content: str,
    *,
    grammars: GrammarPool,
    chunk_size: int = 2048,
) -> list[tuple[str, int, int]]:
    """Chunk a Jupyter notebook by cell *source* (outputs/metadata discarded).

    Markdown cells use the ``markdown`` grammar, code cells the notebook's kernel
    language (default ``python``). Line ranges are absolute over the concatenated
    cell sources. A body without a well-formed cell list — deep nesting
    that overruns the parser's recursion budget included — falls back to
    the recursive splitter; malformed cell or kernelspec fields degrade in
    place (empty source, default grammar) — no admitted shape raises.
    Every cell over one chunk is parsed in one request to *grammars*, so the
    pool's bounds hold for the notebook as a whole.
    """
    return split_planned([plan_notebook(content, chunk_size=chunk_size)], grammars)[0]


def plan_notebook(content: str, *, chunk_size: int = 2048) -> SplitPlan:
    """Plan the split of a Jupyter notebook as one body; see :func:`split_notebook`."""
    try:
        notebook = json.loads(content)
        cells = notebook["cells"]
        if not isinstance(cells, list):
            raise TypeError
    except (ValueError, KeyError, TypeError, RecursionError):
        return SplitPlan("notebook", None, lambda _answer: split_with_line_ranges(content, chunk_size=chunk_size))

    # The kernel fields are advisory grammar selection: junk shapes take
    # the default, they never crash the split or void well-formed cells.
    metadata = notebook.get("metadata")
    kernelspec = metadata.get("kernelspec") if isinstance(metadata, dict) else None
    language = kernelspec.get("language") if isinstance(kernelspec, dict) else None
    kernel = language.lower() if isinstance(language, str) and language else "python"
    code_grammar = _KERNEL_TO_GRAMMAR.get(kernel, kernel)

    planned: list[_Cell] = []
    line_base = 0
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        # nbformat sources are str or list of str; anything else is a malformed
        # cell and degrades to "" rather than crashing the split.
        source = cell.get("source", "")
        if isinstance(source, list):
            source = "".join(s for s in source if isinstance(s, str))
        elif not isinstance(source, str):
            source = ""
        cell_type = cell.get("cell_type")
        if cell_type == "markdown":
            grammar = "markdown"
        elif cell_type == "code":
            grammar = code_grammar
        else:
            grammar = None

        if grammar is not None and source.strip():
            planned.append(_cell(source, grammar, chunk_size, line_base))
        line_base += source.count("\n") + 1
    return _plan_cells("notebook", planned, chunk_size)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Cell:
    """One run of text with one grammar: a whole file, or a notebook's cell and the lines before it."""

    content: str
    data: bytes
    grammar: str
    line_base: int
    parsed: bool


def _cell(content: str, grammar: str, chunk_size: int, line_base: int) -> _Cell:
    """*content* scrubbed, with whether it is to be parsed: over one chunk, and of a grammar a worker knows."""
    content = _scrub_unstorable(content)
    data = content.encode("utf-8")
    return _Cell(content, data, grammar, line_base, len(data) > chunk_size and grammar in _KNOWN_GRAMMARS)


def _plan_cells(label: str, cells: list[_Cell], chunk_size: int) -> SplitPlan:
    """One request for every cell to be parsed, or none where no cell is."""
    parts = [(cell.data, cell.grammar) for cell in cells if cell.parsed]
    request = chunk_request(parts, chunk_size) if parts else None
    return SplitPlan(label, request, partial(_cut_cells, cells, chunk_size))


def _cut_cells(
    cells: list[_Cell], chunk_size: int, spans: list[list[SpanRow] | None] | None
) -> list[tuple[str, int, int]]:
    """Every cell's chunks in order, lines counted over all of them; a cell with no spans is split plainly."""
    held = iter(spans or ())
    out: list[tuple[str, int, int]] = []
    for cell in cells:
        rows = next(held, None) if cell.parsed else None
        if rows is None:
            pieces = split_with_line_ranges(cell.content, chunk_size=chunk_size)
        else:
            pieces = _assemble_spans(cell.data, rows, chunk_size)
        out.extend((text, cell.line_base + start, cell.line_base + end) for text, start, end in pieces)
    return out


def _scrub_unstorable(content: str) -> str:
    """Degrade characters no chunk may carry to U+FFFD, one for one.

    ``json.loads`` manufactures lone surrogates (``\\uD800`` escapes) and
    null bytes from admitted pure-ASCII bodies; surrogates cannot encode
    to UTF-8 and NUL is invalid in SQL text, so both degrade before any
    chunk is cut. Well-formed content returns unchanged, checked at
    C speed; the character walk runs only on a pathological body.
    """
    try:
        if "\x00" not in content:
            content.encode("utf-8")
            return content
    except UnicodeEncodeError:
        pass
    return "".join("\ufffd" if ch == "\x00" or "\ud800" <= ch <= "\udfff" else ch for ch in content)


def _assemble_spans(
    data: bytes,
    rows: list[SpanRow],
    chunk_size: int,
) -> list[tuple[str, int, int]]:
    """Assemble engine span rows into chunks: slice, strip-filter, re-split.

    Whitespace-only spans are dropped; an oversized indivisible leaf is
    character-split in place with its line numbers rebased.
    """
    out: list[tuple[str, int, int]] = []
    for start, end, line_start, line_end, oversized in rows:
        text = data[start:end].decode("utf-8", "replace")
        if not text.strip():
            continue
        if oversized:
            base = line_start - 1
            for piece, rel_start, rel_end in split_with_line_ranges(text, chunk_size=chunk_size):
                out.append((piece, base + rel_start, base + rel_end))
        else:
            out.append((text, line_start, line_end))
    return out


def _recursive_split(content: str, chunk_size: int, separators: tuple[str, ...]) -> list[str]:
    """Recursive character splitter; returns pieces that concatenate to *content*.

    Splits on the highest-priority separator present in *content*, keeping the
    separator attached to the preceding piece, then greedily merges adjacent
    pieces up to *chunk_size*. Any merged piece still over budget recurses into
    the next separator; the empty-string separator is the fixed-size fallback.
    """
    if chunk_size <= 0:
        raise ValueError(f"chunk_size must be positive, got {chunk_size}")
    if not separators:
        raise ValueError("separators must not be empty")
    if not content:
        return []
    if len(content) <= chunk_size:
        return [content]

    # Pick the first separator that appears in the content; "" always matches.
    # When none does, go straight to the fixed-size fallback rather than
    # re-trying separators that already failed.
    sep, rest = "", ("",)
    for i, candidate in enumerate(separators):
        if candidate == "" or candidate in content:
            sep = candidate
            rest = separators[i + 1 :] or ("",)
            break

    pieces = _split_keep_separator(content, sep, chunk_size)

    out: list[str] = []
    buf = ""
    for piece in pieces:
        if len(piece) > chunk_size:
            if buf:
                out.append(buf)
                buf = ""
            out.extend(_recursive_split(piece, chunk_size, rest))
        elif len(buf) + len(piece) <= chunk_size:
            buf += piece
        else:
            if buf:
                out.append(buf)
            buf = piece
    if buf:
        out.append(buf)
    return out


def _split_keep_separator(content: str, sep: str, chunk_size: int) -> list[str]:
    """Split *content* on *sep*, keeping each separator attached to its piece.

    The empty separator falls back to fixed-size slicing of *chunk_size*.
    """
    if sep == "":
        return [content[i : i + chunk_size] for i in range(0, len(content), chunk_size)]
    pieces: list[str] = []
    start = 0
    sep_len = len(sep)
    find = content.find
    while True:
        hit = find(sep, start)
        if hit == -1:
            break
        pieces.append(content[start : hit + sep_len])
        start = hit + sep_len
    if start < len(content):
        pieces.append(content[start:])
    return pieces


__all__ = [
    "CHUNK_GENERATION",
    "DEFAULT_SEPARATORS",
    "EXTENSION_TO_GRAMMAR",
    "NOTEBOOK_EXTENSION",
    "STRUCTURE_FALLBACK_GRAMMARS",
    "SplitPlan",
    "chunk_generation",
    "grammar_for_extension",
    "plain_chunk_generation",
    "plan_code",
    "plan_notebook",
    "plan_plain",
    "recursive_text_split",
    "split_code",
    "split_code_batch",
    "split_notebook",
    "split_planned",
    "split_with_line_ranges",
]
