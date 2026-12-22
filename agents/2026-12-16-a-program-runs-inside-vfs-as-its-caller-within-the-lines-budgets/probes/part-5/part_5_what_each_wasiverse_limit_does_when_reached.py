"""What each limit `run_async` takes does when it is reached, for the Python program and for Perl.

Run against the wasiverse wheel built from `wasiverse-build` at b79f2eb, in that repository's own environment:

    cd /home/user/wasi-python && timeout 600 uv run --no-sync python <this file>

It sets WASIVERSE_ARTIFACTS itself to a store of hard links under the scratch directory, holding the
Python set and Perl at their pinned bytes, as part 3's probes do. Each case prints the exit code,
`trapped`, `truncated`, the bytes of each stream and their last bytes, `fuel_used`, and the provider
calls wasiverse counted. Clock readings are research only; no test of vfs reads a clock.
"""

import asyncio
import os
import pathlib
import shutil
import time

BUILD = pathlib.Path("/home/user/wasi-python/build")
STORE = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad/p5store")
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
from wasiverse import Mount, Stat  # noqa: E402

MiB = 1 << 20


class Files:
    """An async path provider over a few files, counting each call it is sent."""

    def __init__(self) -> None:
        self.calls = 0
        self.files = {f"/f{i}.txt": b"x\n" for i in range(64)}

    async def stat(self, path: str) -> Stat:
        self.calls += 1
        if path == "/":
            return Stat("dir")
        if path in self.files:
            return Stat("file", len(self.files[path]))
        raise FileNotFoundError(2, "no", path)

    async def list(self, path: str) -> list[str]:
        self.calls += 1
        return sorted(p[1:] for p in self.files)

    async def read(self, path: str) -> bytes:
        self.calls += 1
        return self.files[path]


def tail(data: bytes, n: int = 120) -> bytes:
    return data[-n:]


async def case(label: str, program: str, argv: list[str], **limits: object) -> None:
    files = Files()
    t0 = time.perf_counter()
    try:
        done = await wasiverse.run_async(argv, program=program, mounts=[Mount(files, "/w")], **limits)
    except BaseException as exc:  # noqa: BLE001 - the probe reports whatever ended the run
        print(f"--- {label}\n  raised {type(exc).__name__}: {str(exc)[:200]}")
        return
    took = time.perf_counter() - t0
    shown = {k: v for k, v in limits.items() if k != "stdin"}
    print(f"--- {label}  limits={shown}")
    print(f"  exit_code={done.exit_code!r} trapped={done.trapped!r} truncated={done.truncated!r} fuel_used={done.fuel_used}")
    print(f"  stdout {len(done.stdout)} bytes, ends {tail(done.stdout)!r}")
    print(f"  stderr {len(done.stderr)} bytes, ends {tail(done.stderr)!r}")
    counted = None if done.files is None else done.files.calls
    print(f"  provider calls: sent {files.calls}, counted by wasiverse {counted}; wall {took:.2f}s (research only)")


PY = "python3"
PL = "perl"


async def main() -> None:
    print("defaults:", wasiverse.defaults())
    await case("py baseline print", PY, ["-c", "print('hi')"])
    await case("pl baseline print", PL, ["-e", "print qq(hi\\n)"])

    # fuel: a tight loop after one line of output
    await case("py fuel, tight loop", PY, ["-c", "print('before', flush=True)\nwhile True: pass"], fuel=3_000_000_000)
    await case("pl fuel, tight loop", PL, ["-e", "$|=1; print qq(before\\n); 1 while 1"], fuel=3_000_000_000)

    # deadline_s: the same loop, no fuel bound
    await case("py deadline, tight loop", PY, ["-c", "print('before', flush=True)\nwhile True: pass"], deadline_s=2.0)
    await case("pl deadline, tight loop", PL, ["-e", "$|=1; print qq(before\\n); 1 while 1"], deadline_s=2.0)

    # memory_bytes: one allocation past the bound, and growth in steps
    one_step = "print('before', flush=True)\nb = bytearray(400 * 2**20)\nprint('after', len(b))"
    await case("py memory, one step of 400 MiB", PY, ["-c", one_step], memory_bytes=256 * MiB)
    grow = "print('before', flush=True)\nl = []\nwhile True: l.append(bytearray(2**20))"
    await case("py memory, 1 MiB steps", PY, ["-c", grow], memory_bytes=256 * MiB, deadline_s=60.0)
    await case("pl memory, one step of 400 MiB", PL, ["-e", "$|=1; print qq(before\\n); my $x = 'x' x (400*2**20); print length($x)"], memory_bytes=256 * MiB)
    await case("pl memory, steps", PL, ["-e", "$|=1; print qq(before\\n); my @l; push @l, 'x' x 2**20 while 1"], memory_bytes=256 * MiB, deadline_s=60.0)

    # output_bytes: one stream past the bound, both streams together, and output written forever
    await case("py output, 4 MiB to stdout", PY, ["-c", "import sys\nsys.stdout.write('x' * (4 * 2**20))\nsys.stdout.flush()\nprint('after', file=sys.stderr)\nraise SystemExit(3)"], output_bytes=MiB)
    await case("py output, 600 KiB to each stream", PY, ["-c", "import sys\nsys.stdout.write('o' * 600 * 1024)\nsys.stdout.flush()\nsys.stderr.write('e' * 600 * 1024)"], output_bytes=MiB)
    await case("py output forever", PY, ["-c", "import sys\nwhile True: sys.stdout.write('x' * 65536)"], output_bytes=MiB, deadline_s=5.0)
    await case("pl output forever", PL, ["-e", "print 'x' x 65536 while 1"], output_bytes=MiB, deadline_s=5.0)

    # max_file_calls: a loop of stats past the bound
    await case("py file calls, 100 stats, max 20", PY, ["-c", "import os\nprint('before', flush=True)\nfor i in range(100): os.stat('/w/f1.txt')\nprint('after')"], max_file_calls=20)
    await case("pl file calls, 100 stats, max 20", PL, ["-e", "$|=1; print qq(before\\n); stat('/w/f1.txt') for 1..100; print qq(after\\n)"], max_file_calls=20)

    # max_open_files: hold more files open than the bound
    many = "fs = []\ntry:\n    for i in range(40): fs.append(open(f'/w/f{i}.txt'))\nexcept OSError as e:\n    print('refused at', len(fs), e.errno, e.strerror)\nprint('held', len(fs))"
    await case("py open files, 40 opens, max 8", PY, ["-c", many], max_open_files=8)
    await case("pl open files, 40 opens, max 8", PL, ["-e", "my @f; for my $i (0..39) { open(my $h, '<', qq(/w/f$i.txt)) or do { print qq(refused at ), scalar(@f), qq( $!\\n); last }; push @f, $h } print qq(held ), scalar(@f), qq(\\n)"], max_open_files=8)

    # stdin: 64 MiB of standard input; wasiverse sets no bound of its own
    big = b"y" * (64 * MiB)
    await case("py stdin of 64 MiB", PY, ["-c", "import sys\nprint(len(sys.stdin.buffer.read()))"], stdin=big)
    await case("pl stdin of 64 MiB", PL, ["-e", "local $/; my $s = <STDIN>; print length($s), qq(\\n)"], stdin=big)

    # None for every limit: what is unbounded
    await case("py every limit None, print", PY, ["-c", "print('ok')"], deadline_s=None, memory_bytes=None, output_bytes=None, max_file_calls=None, max_open_files=None)


asyncio.run(main())
