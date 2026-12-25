#!/usr/bin/env bash
# build.sh CHECKOUT OUT: a copy of the crates under OUT with the worker added, and the extension it gives in OUT/lib.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
checkout=$1 out=$2
mkdir -p "$out/tree" "$out/lib"
cp -r "$checkout/crates" "$checkout/Cargo.toml" "$checkout/Cargo.lock" "$out/tree"
cd "$out/tree"
patch -p1 < "$here/crate.patch"
cp "$here/worker.rs" crates/vfs-core/src/worker.rs
mkdir -p crates/vfs-core/src/bin
cp "$here/grammar-worker.rs" crates/vfs-core/src/bin/grammar-worker.rs
timeout 1800 cargo rustc --release -p vfs-core --lib --features python,pyo3/extension-module --crate-type cdylib
timeout 1500 cargo build --release -p vfs-core --bin grammar-worker
cp target/release/libvfs_core.so "$out/lib/_native.abi3.so"
