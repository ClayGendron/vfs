#!/usr/bin/env bash
# sdist.sh WORK: which wiring carries the vendored core into a source distribution that resolves. Needs prepare.sh first.
set -uo pipefail
here=$(cd "$(dirname "$0")" && pwd); repo=$(cd "$here/../../../.." && pwd); work=$(cd "$1" && pwd)
off=${OFFLINE:+--offline}
tree() { timeout 300 cargo tree $off --manifest-path crates/vfs-core/Cargo.toml -i tree-sitter 2>&1 | head -"$1"; }
for wiring in patch-alone path-and-patch path-alone; do
    dir="$work/sdist-$wiring"; rm -rf "$dir"; mkdir -p "$dir"; cd "$dir" || exit 1
    git -C "$repo" archive HEAD Cargo.toml Cargo.lock pyproject.toml README.md LICENSE src crates | tar x
    cp -r "$work/core" crates/tree-sitter; rm -f crates/tree-sitter/Cargo.toml.orig
    echo "the list of changes" > crates/tree-sitter/VFS_CHANGES.md
    sed -i 's|^    "/Cargo.toml",|&\n    "/VFS_CHANGES.md",|' crates/tree-sitter/Cargo.toml
    sed -i 's|^members = .*|&\nexclude = ["crates/tree-sitter"]|' Cargo.toml
    if [ "$wiring" != path-alone ]; then
        printf '\n[patch.crates-io]\ntree-sitter = { path = "crates/tree-sitter" }\n' >> Cargo.toml
    fi
    if [ "$wiring" != patch-alone ]; then
        sed -i 's|^tree-sitter = "0.26"|tree-sitter = { version = "0.26.13", path = "../tree-sitter" }|' crates/vfs-core/Cargo.toml
    fi
    echo "== $wiring"
    if [ "$wiring" = path-alone ]; then tree 7; continue; fi
    tree 1
    timeout 300 uvx $off maturin@1.17.0 sdist -o out 2>&1 | grep -iE "error|built"
    tar tzf out/*.tar.gz | grep -E "tree-sitter/(LICENSE|VFS_CHANGES.md|src/parser.c|src/unicode/LICENSE)"
    mkdir unpacked; tar xzf out/*.tar.gz -C unpacked; cd unpacked/*/ || exit 1
    echo "unpacked:"; tree 2
done
