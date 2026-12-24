"""What the built wasiverse offers a manual from, and what `--help` handed to a program prints.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 300 uv run --no-sync python <this file>

It makes a store of hard links under the scratch directory, as part 6's run probe does, holding Python's and
Perl's files at their pinned bytes. It prints names, counts and sizes; it times nothing.
"""

import asyncio
import os
import pathlib
import shutil
import tomllib

BUILD = pathlib.Path("/home/user/wasi-python/build")
REPO = pathlib.Path("/home/user/wasi-python")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p7store")
shutil.rmtree(STORE, ignore_errors=True)
STORE.mkdir(parents=True)
for name in ("MANIFEST", "SHA256SUMS", "python-snapshot.wasm", "python.wasm", "python-stdlib.zip"):
    os.link(BUILD / "artifacts" / name, STORE / name)
(STORE / "perl").mkdir()
for name in ("perl.wasm", "perl-reactor.wasm", "perl-lib.zip"):
    os.link(BUILD / "guests" / name, STORE / "perl" / name)
os.environ["WASIVERSE_ARTIFACTS"] = str(STORE)
os.environ["WASIVERSE_CACHE"] = str(BUILD / "wasiverse-test-cache")

import wasiverse  # noqa: E402

print("A. public names about a catalogue or a manual:",
      [n for n in ("catalog", "manual", "Program") if hasattr(wasiverse, n)] or "none")
print("   manuals folder in the manifest crate:", (REPO / "crates/wasiverse-manifest/manuals").exists())
manifest = tomllib.loads((REPO / "crates/wasiverse-manifest/artifacts.toml").read_text())
programs = manifest["programs"]
names = [p["name"] for p in programs]
aliases = [a for p in programs for a in p.get("aliases", [])]
print("   programs", len(names), "aliases", len(aliases), "words", len(names) + len(aliases))
print("   keys of a program entry:", sorted(programs[0].keys()))
print("   longest description, bytes:", max(len(p.get("description", "").encode()) for p in programs))


async def help_of(word: str) -> None:
    done = await wasiverse.run_async(["--help"], program=word, root=False)
    out = done.stdout.decode("utf-8", "replace")
    err = done.stderr.decode("utf-8", "replace")
    first = (out or err).strip().splitlines()[0] if (out or err).strip() else ""
    print(f"B. {word} --help: exit {done.exit_code}, stdout {len(done.stdout)} bytes, stderr {len(done.stderr)} bytes;"
          f" first line {first[:70]!r}")


async def main() -> None:
    for word in ("perl", "python3"):
        await help_of(word)


asyncio.run(main())
