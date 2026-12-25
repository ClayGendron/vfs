"""Apply the two spike edits to a scratch copy of the tree-sitter crate. ``patch_core.py CRATE_COPY``.

One: a scanner's length past the buffer is a scanner error, as the wasm path already treats it, not an assertion.
Two: a pop that walks every path of the stack stops copying paths once it has copied a fixed count of subtrees.
"""

from __future__ import annotations

import sys
from pathlib import Path

COPY_LIMIT = 1 << 20


def swap(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise SystemExit(f"{path}: expected one match, found {text.count(old)}")
    path.write_text(text.replace(old, new), encoding="utf-8")


if __name__ == "__main__":
    source = Path(sys.argv[1], "src")
    swap(
        source / "parser.c",
        "  ts_assert(length <= TREE_SITTER_SERIALIZATION_BUFFER_SIZE);\n",
        "  if (length > TREE_SITTER_SERIALIZATION_BUFFER_SIZE) {\n    self->has_scanner_error = true;\n    length = 0;\n  }\n",
    )
    # The serialize call is read back at once: the lex must return before it uses an empty state.
    swap(
        source / "parser.c",
        "        external_scanner_state_len = ts_parser__external_scanner_serialize(self);\n",
        "        external_scanner_state_len = ts_parser__external_scanner_serialize(self);\n"
        "        if (self->has_scanner_error) return NULL_SUBTREE;\n",
    )
    # A scanner may write past the length it may use before it reports it: room for that, inside the lexer.
    swap(
        source / "lexer.h",
        "  char debug_buffer[TREE_SITTER_SERIALIZATION_BUFFER_SIZE];",
        "  char debug_buffer[4 * TREE_SITTER_SERIALIZATION_BUFFER_SIZE];",
    )
    swap(
        source / "stack.c",
        "  bool include_subtrees = false;\n",
        "  bool include_subtrees = false;\n  uint64_t copied = 0;\n",
    )
    swap(
        source / "stack.c",
        "          if (self->iterators.size >= MAX_ITERATOR_COUNT) continue;\n",
        "          if (self->iterators.size >= MAX_ITERATOR_COUNT) continue;\n"
        "          copied += array_get(&self->iterators, i)->subtrees.size;\n"
        f"          if (copied > {COPY_LIMIT}) continue;\n",
    )
