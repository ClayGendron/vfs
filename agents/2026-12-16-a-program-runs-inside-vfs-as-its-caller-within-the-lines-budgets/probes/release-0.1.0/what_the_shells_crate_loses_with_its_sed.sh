#!/bin/bash
# Take `sed` out of a copy of the shell's crate, build it, and name each test that then fails.
#
#     bash <this file> <a scratch folder, outside the repository>
#
# The copy holds the crates, the corpus and the two measured samples. Nothing in the repository is changed. The one
# assertion changed in the copy is the floor of the measured sample, set to 0 so that the new rate is printed.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../../../.." && pwd)
copy=$1/crate
samples=context/research/studies/2026-10-15-agent-shell/experiments
rm -rf "$copy/crates" "$copy/tests" "$copy/context"
mkdir -p "$copy/tests" "$copy/$samples"
cp "$repo/Cargo.toml" "$repo/Cargo.lock" "$copy/"
cp -r "$repo/crates" "$copy/"
cp -r "$repo/tests/shell" "$copy/tests/"
cp -r "$repo/$samples/s1" "$copy/$samples/"
cd "$copy/crates/vfs-shell"
python3 -I - <<'PY'
import shutil


def cut(path, *edits):
    text = open(path).read()
    for first, last in edits:
        start = text.index(first)
        end = text.index(last, start) + len(last) if last else start + len(first)
        text = text[:start] + text[end:]
    open(path, "w").write(text)


shutil.rmtree("src/programs/sed")
cut("src/programs/mod.rs", ("use std::collections::BTreeMap;\n", ""), ("pub mod sed;\n", ""),
    ('    preparsed_prog!("sed", specs::SED, run_sed),\n', ""), ("\nasync fn run_sed(", "\n}\n"),
    ("\n/// What `sed` printed", "\n}\n"), ("\n/// One file `sed` reads", "\n}\n"))
cut("src/specs/search.rs", ("pub const SED:", "\n};\n\n"), (" optional,", ""))
cut("src/specs/mod.rs", (" SED,", ""), ('    ("sed", &SED),\n', ""))
cut("src/manuals/search.rs", ('    Manual {\n        name: "sed"', "    },\n"))
PY
sed -i 's/>= WEIGHTED_RUN_FLOOR/>= 0/' tests/measured_corpus.rs
CARGO_TARGET_DIR="$copy/target" timeout 580 cargo test -p vfs-shell --offline -j3 --no-fail-fast -- --nocapture > "$1/crate.log" 2>&1 || true
echo "warnings of the library: $(grep -c '^warning: unused\|^warning: .* is never used' "$1/crate.log" || true)"
echo "tests that fail once the crate holds no sed, by file:"
awk '/^     Running/ {file = $2 == "unittests" ? $3 : $2} /^test .* FAILED$/ {print "   " file, $2}' "$1/crate.log"
echo "corpus cases that fail: $(grep -c '^FAILS, not listed' "$1/crate.log") named, $(grep '^\.\.\. and' "$1/crate.log" || true)"
grep '^weighted sample' "$1/crate.log"
