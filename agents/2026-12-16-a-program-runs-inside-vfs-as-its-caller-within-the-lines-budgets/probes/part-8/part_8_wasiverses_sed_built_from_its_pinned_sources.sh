#!/usr/bin/env bash
# Build wasiverse's sed.wasm outside wasiverse's checkout, from the FreeBSD 14.2.0 files its
# guests/SHA256SUMS pins, its one patch and its recipes, with the wasi-sdk 34.0 its build uses,
# and compare the digest with the one artifacts.toml pins. Nothing is written in wasiverse.
set -euo pipefail
S=/tmp/claude-0/s/996450330415/scratchpad
R=/home/user/wasi-python
SDK=$R/build/tools/wasi-sdk
RECIPES=$R/guests/sed/recipes
SRC=$S/sedsrc
W=$S/sedbuild
mkdir -p "$SRC"
grep "freebsd-sed-14.2.0" "$R/guests/SHA256SUMS" | while read -r sum name url; do
  [ -f "$SRC/$name" ] || curl -sS --max-time 20 -o "$SRC/$name" "$url"
done
echo "== the pinned sources"
(cd "$SRC" && grep "freebsd-sed-14.2.0" "$R/guests/SHA256SUMS" | awk '{print $1"  "$2}' | sha256sum -c | grep -v ": OK$" || echo "all $(grep -c freebsd-sed-14.2.0 "$R/guests/SHA256SUMS") files OK")
rm -rf "$W"; mkdir -p "$W"
for f in compile.c defs.h extern.h main.c misc.c process.c POSIX; do cp "$SRC/freebsd-sed-14.2.0-$f" "$W/$f"; done
cd "$W"
patch --batch --forward -p1 --fuzz=0 -i "$R/guests/sed/patches/0001-optional-inplace-and-e-refusal.patch"
export SOURCE_DATE_EPOCH=1767225600 LC_ALL=C TZ=UTC ZERO_AR_DATE=1
CF=(--target=wasm32-wasip1 "--sysroot=$SDK/share/wasi-sysroot" -O2 -D_WASI_EMULATED_GETPID -D_WASI_EMULATED_MMAN
    "-I$RECIPES/include" -include "$RECIPES/wasi_sed_compat.h"
    "-ffile-prefix-map=$W=/sed-src" "-ffile-prefix-map=$RECIPES=/sed-recipes"
    "-fmacro-prefix-map=$W=/sed-src" "-fmacro-prefix-map=$RECIPES=/sed-recipes")
for s in compile main misc process; do "$SDK/bin/clang" "${CF[@]}" -c $s.c -o $s.o; done
"$SDK/bin/clang" --target=wasm32-wasip1 "--sysroot=$SDK/share/wasi-sysroot" -O2 "-I$RECIPES/include" \
  "-ffile-prefix-map=$RECIPES=/sed-recipes" "-fmacro-prefix-map=$RECIPES=/sed-recipes" \
  -c "$RECIPES/wasi_err.c" -o wasi_err.o
"$SDK/bin/clang" --target=wasm32-wasip1 "--sysroot=$SDK/share/wasi-sysroot" --no-wasm-opt -Wl,--strip-all \
  -Wl,-z,stack-size=1048576 compile.o main.o misc.o process.o wasi_err.o \
  -lwasi-emulated-getpid -lwasi-emulated-mman -o sed.wasm
echo "== the module built"
sha256sum sed.wasm | awk '{print "built  ", $1}'
grep -A16 'name = "sed"' "$R/crates/wasiverse-manifest/artifacts.toml" | grep -m1 '^sha256' | awk -F'"' '{print "pinned ", $2}'
stat -c "size %s bytes" sed.wasm
mkdir -p "$S/sedart/sed" && cp sed.wasm "$S/sedart/sed/sed.wasm"
echo "== a store holding it alone: $S/sedart"
