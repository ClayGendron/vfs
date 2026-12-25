#!/usr/bin/env bash
# prepare.sh WORK [saves-only | no-lexer-fix]: copy the probes to WORK, patch a copy of tree-sitter 0.26.13 there, build.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$here/../../../.." && pwd)
work=$1; variant=${2:-}
crate=$(ls -d "${CARGO_HOME:-$HOME/.cargo}"/registry/src/*/tree-sitter-0.26.13 | head -1)
mkdir -p "$work"; rm -rf "$work/core"; cp -r "$crate" "$work/core"
patch -s -d "$work/core" -p1 < "$here/core.patch"
CORE="$work/core" VARIANT="$variant" python3 - <<'P'
import os
from pathlib import Path
core, variant = Path(os.environ["CORE"]), os.environ["VARIANT"]
def drop(name, text, last=False):
    path = core / "src" / name; source = path.read_text()
    assert text in source
    at = source.rindex(text) if last else source.index(text)
    path.write_text(source[:at] + source[at + len(text):])
if variant == "saves-only":
    drop("parser.c", "  self->parse_state.scanner_byte_count += length;\n", last=True)
elif variant == "no-lexer-fix":
    drop("lexer.c", "    if (size == 0) {\n      self->lookahead_size = 1;\n      self->data.lookahead = '\\0';\n      return;\n    }\n")
elif variant:
    raise SystemExit(f"no variant {variant}")
P
export VFS_CHUNK_RS="$repo/crates/vfs-core/src/chunk.rs"
for name in probe links bounded; do
    mkdir -p "$work/$name"; cp -r "$here/$name/." "$work/$name/"
    (cd "$work/$name" && cargo build --release ${OFFLINE:+--offline} 2>&1 | tail -1)
done
