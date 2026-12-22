"""What a `Wasiverse()` of vfs's own shares with wasiverse's functions, what a second engine costs, and two waits.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 240 <python with wasiverse 0.1.0> -I <this file> <empty scratch folder>

Each part runs in a fresh interpreter. The compile runs on an empty cache made in the scratch folder, never the one the
variable names. The clock readings are research and bind no test. It asserts nothing. Linux only.
"""

from __future__ import annotations

import os
import subprocess
import sys

HEAD = """
import asyncio, os, sys, time, warnings
import wasiverse
from wasiverse import Wasiverse
from wasiverse._process import process

def held():
    rows = dict(line.split(":", 1) for line in open("/proc/self/status") if ":" in line)
    return f"{int(rows['RssAnon'].split()[0]) / 1024:.0f} MiB of its own memory, {rows['Threads'].strip()} threads"

def ms(work):
    start = time.perf_counter()
    answer = work()
    return answer, (time.perf_counter() - start) * 1000

def jq(place):
    return place.run("jq", ["-n", "1"]).stdout
"""

PARTS = {
    "the timings of catalog()": """
one = Wasiverse()
_, first = ms(one.catalog)
later = sorted(ms(one.catalog)[1] for _ in range(50))
print(f"the first call {first:.1f} ms, later calls {later[25]:.2f} ms (the middle of 50)")
""",
    "one object and the functions": """
one = Wasiverse()
print("making it loaded the native module:", "wasiverse._native" in sys.modules)
print("the same catalogue:", one.catalog() == wasiverse.catalog())
print("programs downloaded:", sum(p.downloaded for p in one.catalog()), "of", len(one.catalog()))
print("the same manual:", one.manual("jq") == wasiverse.manual("jq"))
print("a run by run_async:", asyncio.run(one.run_async("jq", ["-n", "1"])).stdout, "a run by the function:", jq(wasiverse))
print("engines in the process, the object and the functions both used:", len(process()._front_doors))
""",
    "the object follows the variable": """
one = Wasiverse()
before = sum(p.downloaded for p in one.catalog())
os.environ["WASIVERSE_STORE"] = "/nowhere"
print("programs downloaded, before and after WASIVERSE_STORE was changed:", before, sum(p.downloaded for p in one.catalog()))
""",
    "an object made before a fork": """
warnings.simplefilter("ignore")
one = Wasiverse()
if (pid := os.fork()) == 0:
    print("the child, by the parent's object:", jq(one), flush=True)
    os._exit(0)
os.waitpid(pid, 0)
""",
    "a second engine": """
trusting = Wasiverse(trust_copied_cache=True)
jq(trusting)
trusting.run("python3", ["-c", "1"])
print("the trusting object alone, jq and python3 run:", held())
_, first = ms(wasiverse.catalog)
print(f"the functions' first catalog() beside it {first:.1f} ms; engines {len(process()._front_doors)}; {held()}")
jq(wasiverse)
_, py = ms(lambda: wasiverse.run("python3", ["-c", "1"]))
print(f"jq and python3 run by the functions too: {held()}")
print("both still run:", jq(trusting), jq(wasiverse))
""",
    "the trusting object after the functions": """
jq(wasiverse)
trusting = Wasiverse(trust_copied_cache=True)
print("engines, then a run by each:", jq(trusting), jq(wasiverse), len(process()._front_doors))
""",
    "snapshots by the object": """
one = Wasiverse(trust_copied_cache=True)
image = one.make_snapshot("python", "x = 41")
print("a fork of it:", one.run("python3", ["-c", "print(x + 1)"], snapshot=image).stdout)
print("engines before Snapshot.check():", len(process()._front_doors))
image.check()
print("engines after it, since check() takes the functions' own:", len(process()._front_doors))
""",
    "a copied cache, without the trust and with it": """
import shutil
copy = os.path.join(SCRATCH, "copied")
shutil.copytree(os.environ["WASIVERSE_CACHE"], copy, ignore=lambda folder, names: [n for n in names if not n.startswith(JQ)])
print(f"the copy: mode {os.stat(copy).st_mode & 0o777:o}, files {sorted({oct(e.stat().st_mode & 0o777)[2:] for e in os.scandir(copy)})}")
os.environ["WASIVERSE_CACHE"] = copy
for trust in (True, False):
    # the copy is made read again as a copy: a trusted start writes its record anew
    shutil.rmtree(copy)
    shutil.copytree(CACHE, copy, ignore=lambda folder, names: [n for n in names if not n.startswith(JQ)])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        _, took = ms(lambda: jq(Wasiverse(trust_copied_cache=trust)))
    print(f"trust {trust}: the first jq {took:.0f} ms, warnings {[str(w.message).replace(SCRATCH, '<scratch>')[:110] for w in caught]}")
""",
    "the loop while JavaScript compiles with an empty cache": """
cold = os.path.join(SCRATCH, "cold")
os.mkdir(cold, 0o700)
os.environ["WASIVERSE_CACHE"] = cold
one = Wasiverse()

async def main():
    gaps, last, over = [0.0], time.perf_counter(), False
    async def beat():
        nonlocal last
        while not over:
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now
    beating = asyncio.create_task(beat())
    await asyncio.sleep(0.05)
    for label in ("the first run, which compiles", "the second run"):
        gaps.clear()
        start = time.perf_counter()
        done = await one.run_async("js", ["-e", "console.log(1)"], timeout_s=None)
        print(f"{label}: exit {done.exit_code}, {time.perf_counter() - start:.2f} s, longest gap of the loop {max(gaps) * 1000:.0f} ms")
    over = True
    await beating

asyncio.run(main())
""",
}


def first_cache_name() -> str:
    """The start of the file name jq's compiled program has in the cache: the first digits of its digest."""
    code = "import tomllib; from wasiverse._process import process; raw = tomllib.loads(process().load_native()"
    code += ".native_catalog_manifest_toml()); print([f['sha256'] for p in raw['programs'] if p['name'] == 'jq' "
    code += "for f in p['files'] if f['local_path'].endswith('.wasm')][0][:32])"
    return subprocess.run([sys.executable, "-Ic", code], capture_output=True, text=True, check=True).stdout.strip()


SCRATCH = os.path.abspath(sys.argv[1])
names = f"SCRATCH, CACHE, JQ = {SCRATCH!r}, {os.environ['WASIVERSE_CACHE']!r}, {first_cache_name()!r}\n"
for label, body in PARTS.items():
    done = subprocess.run([sys.executable, "-Ic", HEAD + names + body], capture_output=True, text=True, env=os.environ)
    print(f"{label}:")
    for line in (done.stdout + done.stderr[-600:]).splitlines():
        print("  ", line)
