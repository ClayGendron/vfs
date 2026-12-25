"""Which package the lock names has no wheel for a platform a release builds for, for each set of packages a job installs.

It walks uv.lock from vfs-py's own requirements, with the markers of one Python on one platform, and compares wheel names.
A wheel for a macOS later than 15, or a glibc later than 2.39, those of the runners, counts as none.

    uv run --no-sync python <this file>
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from packaging.markers import Marker, default_environment
from packaging.utils import parse_wheel_filename

REPO = Path(__file__).resolve().parents[4]
LOCK = tomllib.loads((REPO / "uv.lock").read_text())["package"]
TOOLS = ("pytest", "pytest-asyncio", "pytest-timeout", "pytest-xdist", "sybil")
PLATFORMS = {
    "linux-x86_64": ("linux", "Linux", "x86_64", r"(manylinux|linux).*_x86_64"),
    "linux-aarch64": ("linux", "Linux", "aarch64", r"(manylinux|linux).*_aarch64"),
    "macos-aarch64": ("darwin", "Darwin", "arm64", r"macosx_.*_(arm64|universal2)"),
    "macos-x86_64": ("darwin", "Darwin", "x86_64", r"macosx_.*_(x86_64|universal2|intel)"),
    "windows-x64": ("win32", "Windows", "AMD64", r"win_amd64"),
}


def runs(filename: str, platform: str, minor: int) -> bool:
    for tag in parse_wheel_filename(filename)[3]:
        own = f"cp3{minor}"
        python = tag.interpreter in ("py3", f"py3{minor}", own) or (
            tag.abi == "abi3" and tag.interpreter.startswith("cp3") and int(tag.interpreter[3:]) <= minor
        )
        system = tag.platform == "any" or re.fullmatch(platform, tag.platform)
        if python and tag.abi in ("none", "abi3", own) and system and not newer(tag.platform):
            return True
    return False


def newer(platform: str) -> bool:
    mac = re.match(r"macosx_(\d+)_", platform)
    glibc = re.match(r"manylinux_2_(\d+)_", platform)
    return bool((mac and int(mac[1]) > 15) or (glibc and int(glibc[1]) > 39))


def closure(environment: dict[str, str], extras: tuple[str, ...], tools: tuple[str, ...] | None) -> dict[str, dict]:
    def holds(marker: str | None) -> bool:
        return marker is None or Marker(marker).evaluate(environment)

    def package(name: str, version: str | None) -> dict:
        found = [
            p
            for p in LOCK
            if p["name"] == name
            and version in (None, p.get("version"))
            and (not p.get("resolution-markers") or any(map(holds, p["resolution-markers"])))
        ]
        (one,) = found
        return one

    root = package("vfs-py", None)
    dev = root["dev-dependencies"]["dev"]
    asked = list(root["dependencies"])
    for extra in extras:
        asked += root["optional-dependencies"][extra]
    asked += dev if tools is None else [d for d in dev if d["name"] in tools]
    seen: dict[str, dict] = {}
    done: set[tuple[str, str]] = set()
    while asked:
        want = asked.pop()
        if not holds(want.get("marker")):
            continue
        one = package(want["name"], want.get("version"))
        seen[one["name"]] = one
        for part in ("", *want.get("extra", ())):
            if (one["name"], part) not in done:
                done.add((one["name"], part))
                asked += one.get("optional-dependencies", {}).get(part, []) if part else one.get("dependencies", [])
    return seen


WHOLE, SHORT = (("postgres", "documents", "mcp"), None), (("postgres", "documents"), TOOLS)
for label, (extras, tools), minors in (
    ("the whole set: postgres, documents, mcp and the dev group", WHOLE, (11, 13)),
    ("the short set's: postgres, documents and five test tools", SHORT, (13,)),
):
    print(f"\n== {label}")
    for name, minor in [(name, minor) for name in PLATFORMS for minor in minors]:
        sys_platform, system, machine, pattern = PLATFORMS[name]
        environment = default_environment() | {
            "sys_platform": sys_platform,
            "platform_system": system,
            "platform_machine": machine,
            "os_name": "nt" if sys_platform == "win32" else "posix",
            "python_version": f"3.{minor}",
            "python_full_version": f"3.{minor}.0",
            "platform_python_implementation": "CPython",
            "implementation_name": "cpython",
            "extra": "",
        }
        found = closure(environment, extras, tools)
        lacks = [
            f"{key} {one['version']}"
            for key, one in sorted(found.items())
            if key != "vfs-py" and not any(runs(w["url"].rsplit("/", 1)[1], pattern, minor) for w in one.get("wheels", []))
        ]
        print(f"{name}, 3.{minor}: {len(found) - 1} packages, no wheel: {', '.join(lacks) or 'none'}")
