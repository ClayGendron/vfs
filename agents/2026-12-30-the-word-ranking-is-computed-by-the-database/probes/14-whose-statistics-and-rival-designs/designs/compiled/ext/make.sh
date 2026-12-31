#!/bin/sh
# Compile for one server's headers and, with a container named, put the library and its files in.
set -e
cd "$(dirname "$0")"
INC=${INC:-${SCRATCH:?}/vb/pg18/include/postgresql/server}
OUT=${OUT:-vfs_words.so}
gcc -shared -fPIC -O3 -g -std=gnu11 -Wall -Wextra -Wno-unused-parameter -Wno-sign-compare -Wno-missing-field-initializers -Wdeclaration-after-statement -fno-strict-aliasing -fwrapv -ffp-contract=off -fexcess-precision=standard \
  -fstack-protector-strong $EXTRA -I"$INC" -I"$INC/../internal" -o "$OUT" module.c build.c search.c -lm
if [ -n "$1" ]; then
  docker cp -q "$OUT" "$1":/usr/lib/postgresql/18/lib/vfs_words.so.new
  docker exec "$1" mv /usr/lib/postgresql/18/lib/vfs_words.so.new /usr/lib/postgresql/18/lib/vfs_words.so
  docker cp -q vfs_words.control "$1":/usr/share/postgresql/18/extension/
  docker cp -q vfs_words--0.1.sql "$1":/usr/share/postgresql/18/extension/
fi
