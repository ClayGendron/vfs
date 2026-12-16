"""What vfs depends on today, and what the built wasiverse wheel asks of the machine it is installed on.

Run in the vfs project environment on this branch:

    cd /home/user/vfs && timeout 120 uv run --no-sync python <this file>

It reads files and one wheel; it installs nothing, opens no network connection and times nothing.
"""

import importlib.util
import re
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

VFS = Path("/home/user/vfs")
WHEEL = Path("/home/user/wasi-python/build/wheels/wasiverse-0.1.0-cp311-abi3-manylinux_2_38_x86_64.whl")
WASIVERSE_PYPROJECT = Path("/home/user/wasi-python/python/pyproject.toml")

print("== A. vfs today")
project = tomllib.loads((VFS / "pyproject.toml").read_text(encoding="utf-8"))
print("python running this probe:", sys.version.split()[0])
print("core dependencies:", project["project"]["dependencies"])
print("any core dependency named wasiverse:", any(d.startswith("wasiverse") for d in project["project"]["dependencies"]))
print("tool.uv.sources present:", "sources" in project.get("tool", {}).get("uv", {}))
lock = tomllib.loads((VFS / "uv.lock").read_text(encoding="utf-8"))
print("packages in uv.lock:", len(lock["package"]), "; wasiverse among them:", any(p["name"] == "wasiverse" for p in lock["package"]))
print("wasiverse importable in this environment:", importlib.util.find_spec("wasiverse") is not None)
print("vfs.programs importable:", importlib.util.find_spec("vfs.programs") is not None)
publish = (VFS / ".github/workflows/publish.yml").read_text(encoding="utf-8")
print("vfs's published wheel platforms:", re.findall(r"name: ([a-z0-9_-]+), runner: [^,]+, target: [^,]+, manylinux: \"([^\"]*)\"", publish))
ci = (VFS / "scripts/ci.sh").read_text(encoding="utf-8")
print("wheel budget line:", next(line for line in ci.splitlines() if line.startswith("WHEEL_BUDGET_MB")))

print("\n== B. The built wasiverse wheel")
pyproject = tomllib.loads(WASIVERSE_PYPROJECT.read_text(encoding="utf-8"))
print("wasiverse version, requires-python, dependencies:", pyproject["project"]["version"], pyproject["project"]["requires-python"], pyproject["project"]["dependencies"])
print("wheel bytes:", f"{WHEEL.stat().st_size:,}")
with zipfile.ZipFile(WHEEL) as z:
    tag = next(line for line in z.read("wasiverse-0.1.0.dist-info/WHEEL").decode().splitlines() if line.startswith("Tag:"))
    names = z.namelist()
    native = next(n for n in names if n.startswith("wasiverse/_native"))
    print("wheel", tag)
    print("files in the wheel:", len(names), "; any program file (.wasm, .cwasm, stdlib zip):", any(n.endswith((".wasm", ".cwasm", "-stdlib.zip", "-lib.zip")) for n in names))
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/tmp/claude-0/s/996450330415/scratchpad/p2wheel")
    out.mkdir(parents=True, exist_ok=True)
    so = out / Path(native).name
    so.write_bytes(z.read(native))
syms = subprocess.run(["readelf", "--dyn-syms", "-W", str(so)], capture_output=True, text=True, check=True).stdout
versions = sorted({int(m) for m in re.findall(r"GLIBC_2\.(\d+)", syms)})
print("highest glibc symbol versions the native module needs:", [f"2.{v}" for v in versions[-3:]])
print("symbols needing glibc 2.38:", sorted(set(re.findall(r"(\w+)@GLIBC_2\.38", syms))))
