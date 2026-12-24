#!/bin/sh
# Builds the modules the toolchain probe reads into the folder named. It wants rustc with wasm32-wasip1, go and clang.
set -e
here=$(cd "$(dirname "$0")" && pwd)
for name in hello cat words; do
  rustc --edition 2021 --target wasm32-wasip1 -O "$here/$name.rs" -o "$1/rust-$name.wasm"
  rustc --edition 2021 --target wasm32-wasip1 -C opt-level=s -C strip=symbols -C lto=fat -C panic=abort -C codegen-units=1 \
    "$here/$name.rs" -o "$1/rust-$name-small.wasm"
done
GOOS=wasip1 GOARCH=wasm go build -o "$1/go-cat.wasm" "$here/main.go"
GOOS=wasip1 GOARCH=wasm go build -o "$1/go-large.wasm" "$here/large.go"
clang --target=wasm32 -nostdlib -O2 -Wl,--no-entry -o "$1/c-hello.wasm" "$here/c.c"
