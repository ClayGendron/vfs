"""Probe 2: what a watcher package weighs: its wheels on PyPI, and what installing it adds.

    curl -sS -o watchfiles.json https://pypi.org/pypi/watchfiles/json
    curl -sS -o watchdog.json https://pypi.org/pypi/watchdog/json
    uv run --no-project --with watchfiles --with watchdog python 2_weight.py watchfiles.json watchdog.json

The first half reads the two saved PyPI documents: the newest release, its floor on Python, its
requirements, and its wheels by interpreter tag and platform. The second half measures the
distributions `uv` put in this scratch environment, and what `import watchfiles` loads.
"""

from __future__ import annotations

import importlib.metadata
import json
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

# The five platforms vfs builds a wheel for, as substrings of a wheel's platform tag.
VFS_PLATFORMS = {
    "linux x86_64 (manylinux_2_28)": ("manylinux", "x86_64"),
    "linux aarch64 (manylinux_2_28)": ("manylinux", "aarch64"),
    "macOS arm64": ("macosx", "arm64"),
    "macOS x86_64": ("macosx", "x86_64"),
    "windows x64": ("win_amd64", ""),
}
VFS_PYTHONS = ("3.11", "3.12", "3.13", "3.14")


def manylinux_floor(platform: str) -> str:
    """The lowest glibc a platform tag admits, as its tag spells it."""
    if "manylinux2014" in platform or "manylinux_2_17" in platform:
        return "glibc 2.17"
    for piece in platform.split("."):
        if piece.startswith("manylinux_"):
            return "glibc " + piece.split("_", 1)[1].rsplit("_", 1)[0].replace("_", ".").replace(".x86", "")
    return ""


def read_release(path: str) -> None:
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    info = doc["info"]
    wheels = [f for f in doc["urls"] if f["filename"].endswith(".whl")]
    sdist = [f for f in doc["urls"] if f["filename"].endswith(".tar.gz")]
    print(f"\n## {info['name']} {info['version']} on PyPI (uploaded {min(f['upload_time'] for f in doc['urls'])[:10]})")
    print(f"  requires_python: {info['requires_python']}; requires: {info['requires_dist']}")
    print(f"  licence: {info.get('license_expression') or info.get('license')}")
    print(f"  wheels: {len(wheels)}; sdist: {sdist[0]['size']:,} bytes")
    by_tag: dict[str, list[dict]] = defaultdict(list)
    for wheel in wheels:
        python, abi, _ = wheel["filename"][:-4].split("-")[-3:]
        by_tag[f"{python}-{abi}"].append(wheel)
    for tag, group in sorted(by_tag.items()):
        sizes = [w["size"] for w in group]
        print(f"  {tag}: {len(group)} platforms, {min(sizes):,} to {max(sizes):,} bytes")
    print("  against the five platforms vfs builds for:")
    for name, (first, second) in VFS_PLATFORMS.items():
        matches = [w for w in wheels if first in w["filename"] and second in w["filename"]]
        generic = [w for w in matches if "-abi3-" in w["filename"] or "-py3-none-" in w["filename"]]
        chosen = generic or matches
        if not chosen:
            print(f"    {name}: no wheel")
            continue
        wheel = chosen[0]
        platform = wheel["filename"][:-4].split("-")[-1]
        floor = manylinux_floor(platform)
        covers = "one wheel for every CPython it supports" if generic else f"{len(matches)} per-version wheels"
        print(f"    {name}: {wheel['filename']} ({wheel['size']:,} bytes; {covers}{'; ' + floor if floor else ''})")
    musl = [w["filename"] for w in wheels if "musllinux" in w["filename"]]
    print(f"  musllinux wheels: {len(musl)}")


def measure_installed() -> None:
    print("\n## What the scratch environment holds")
    for name in ("watchfiles", "anyio", "idna", "watchdog"):
        try:
            distribution = importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            print(f"  {name}: not installed")
            continue
        files = distribution.files or []
        total = sum(Path(distribution.locate_file(f)).stat().st_size for f in files if Path(distribution.locate_file(f)).is_file())
        compiled = [f for f in files if str(f).endswith((".so", ".pyd"))]
        extra = "".join(f"; {f.name} {Path(distribution.locate_file(f)).stat().st_size:,} bytes" for f in compiled)
        print(f"  {name} {distribution.version}: {len(files)} files, {total:,} bytes{extra}; requires {distribution.requires or []}")
    for module in ("watchfiles", "watchdog.observers"):
        script = f"import sys, time; a = set(sys.modules); t = time.perf_counter(); import {module}; print(len(set(sys.modules) - a), round((time.perf_counter() - t) * 1000))"
        loaded, millis = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60).stdout.split()
        print(f"  import {module}: {loaded} modules loaded, {millis} ms on this machine")


def main() -> None:
    print(f"Python {sys.version.split()[0]}; vfs supports CPython {', '.join(VFS_PYTHONS)}")
    for path in sys.argv[1:]:
        read_release(path)
    measure_installed()


if __name__ == "__main__":
    main()
