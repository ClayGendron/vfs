#!/usr/bin/env bash
# What notify 9 costs an extension: what it compiles, what the lock file gains on every
# platform, and how many bytes it adds to a stripped library. It leaves watchprobe.abi3.so
# beside itself for 1_seam.py; the library is not kept in the repository. Run from the experiment
# folder; the probe crate is ./probe. Deadline: the caller's timeout (about four minutes).
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
vfs_lock="${VFS_LOCK:-$here/../../../../../../Cargo.lock}"
export PYO3_PYTHON="${PYO3_PYTHON:-$(command -v python3)}"
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-${TMPDIR:-/tmp}/watchprobe-target}"
cd "$here/probe"

echo "== toolchain"
rustc --version
cargo --version

echo "== notify as resolved"
cargo tree -e normal -p notify --depth 0 2>/dev/null
grep -n 'rust-version' "$HOME"/.cargo/registry/src/*/notify-9.0.0/Cargo.toml
grep -n '^license' "$HOME"/.cargo/registry/src/*/notify-9.0.0/Cargo.toml "$HOME"/.cargo/registry/src/*/notify-types-2.3.1/Cargo.toml

echo "== packages under notify, this platform (normal dependencies)"
cargo tree -e normal -p notify --prefix none 2>/dev/null | sed 's/ (\*)//' | sort -u

echo "== packages under notify, every platform"
cargo tree -e normal -p notify --prefix none --target all 2>/dev/null | sed 's/ (\*)//' | sort -u > /tmp/notify-all.$$
cat /tmp/notify-all.$$
total=$(grep -vc '^notify v' /tmp/notify-all.$$)
held=0
missing=""
while read -r name version _; do
    [ "$name" = "notify" ] && continue
    if grep -q "^name = \"$name\"$" "$vfs_lock"; then
        held=$((held + 1))
    else
        missing="$missing $name"
    fi
done < /tmp/notify-all.$$
rm -f /tmp/notify-all.$$
echo "== against vfs's lock file ($vfs_lock)"
echo "packages under notify on every platform: $total"
echo "of which vfs's lock file already holds a package of that name: $held"
echo "new names: $((total - held)):$missing"

echo "== the Rust floor of what the extension already links"
grep -n 'rust-version' "$HOME"/.cargo/registry/src/*/wasmtime-51.0.0/Cargo.toml "$HOME"/.cargo/registry/src/*/pyo3-0.29.2/Cargo.toml

size_of() {
    cp "$1" /tmp/probe-strip.$$ && strip /tmp/probe-strip.$$ && wc -c < /tmp/probe-strip.$$
    rm -f /tmp/probe-strip.$$
}

echo "== clean release build, with notify"
cargo clean -q 2>/dev/null
start=$(date +%s.%N)
cargo build --release 2>&1 | grep -c Compiling | sed 's/^/crates compiled: /'
end=$(date +%s.%N)
echo "seconds: $(echo "$end - $start" | bc)"
with=$(size_of "$CARGO_TARGET_DIR/release/libwatchprobe.so")
echo "stripped bytes: $with"

echo "== clean release build, without notify (the same extension, the watch feature off)"
cargo clean -q 2>/dev/null
start=$(date +%s.%N)
cargo build --release --no-default-features 2>&1 | grep -c Compiling | sed 's/^/crates compiled: /'
end=$(date +%s.%N)
echo "seconds: $(echo "$end - $start" | bc)"
without=$(size_of "$CARGO_TARGET_DIR/release/libwatchprobe.so")
echo "stripped bytes: $without"
echo "== notify and the watch class add $((with - without)) bytes to the stripped library"

echo "== rebuild with notify, for the probes that follow"
cargo build --release 2>&1 | tail -1
cp "$CARGO_TARGET_DIR/release/libwatchprobe.so" "$here/watchprobe.abi3.so"
