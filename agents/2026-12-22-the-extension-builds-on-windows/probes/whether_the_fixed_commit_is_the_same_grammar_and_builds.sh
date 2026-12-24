#!/usr/bin/env bash
# Whether commit 9ab738d2 of tree-sitter-scss holds the C sources of the released 1.0.0, and builds and parses on Linux
# beside the tree-sitter vfs locks. It says nothing of Windows. Run it with a scratch directory outside the repository:
#     timeout 300 bash <this file> <scratch directory>
set -euo pipefail
rev=9ab738d22bb248771d42e8678d1a307d14990df1
url=https://github.com/tree-sitter-grammars/tree-sitter-scss
released=$(echo ~/.cargo/registry/src/*/tree-sitter-scss-1.0.0)
mkdir -p "$1/made/src" && cd "$1"
[ -d up ] || git clone -q "$url" up
git -C up show --stat --format='%h %cs %s' $rev
for file in src/parser.c src/scanner.c src/node-types.json bindings/rust/lib.rs bindings/rust/build.rs; do
  if git -C up show "$rev:$file" | cmp -s - "$released/$file"; then echo "same as 1.0.0: $file"; else echo "differs from 1.0.0: $file"; fi
done
cd made
cat > Cargo.toml <<T
[package]
name = "made"
version = "0.0.0"
edition = "2024"
[dependencies]
tree-sitter = "=0.26.13"
tree-sitter-scss = { git = "$url", rev = "$rev" }
[workspace]
T
cat > src/main.rs <<'R'
fn main() {
    let mut parser = tree_sitter::Parser::new();
    parser.set_language(&tree_sitter_scss::language()).unwrap();
    let tree = parser.parse("$b: #056ef0;\n.a { &:hover { color: $b; } }\n", None).unwrap();
    println!("a stylesheet parses with an error: {}", tree.root_node().has_error());
}
R
cargo run -q
