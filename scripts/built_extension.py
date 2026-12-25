"""Pass a built extension from the job that made it to the jobs that test with it, and prove it is the right one.

One CI job builds the wheel and packs its compiled library with a record of
what it was built from. Every other job installs that library over its own
checkout, and refuses it when the checkout's inputs are not the recorded ones:

    python scripts/built_extension.py inputs
    python scripts/built_extension.py pack dist/wheel dist/extension --inputs <digest> --profile quick
    python scripts/built_extension.py install dist/extension

``install`` puts the library in ``src/vfs`` and the package's metadata in the
environment of the interpreter that runs it, as an editable install that
points at this checkout. ``scripts/install_built.sh`` runs it after the
dependencies are synced. Only the standard library is used.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path
from typing import Any, NoReturn

REPO = Path(__file__).resolve().parents[1]

# Everything the wheel's library and metadata are made from. Two are not in the tree today, and count once they are.
INPUTS = (
    "crates",
    "Cargo.toml",
    "Cargo.lock",
    "pyproject.toml",
    "README.md",
    "LICENSE",
    ".cargo",
    "rust-toolchain.toml",
    "scripts/built_extension.py",
    ".github/workflows/extension.yml",
)
RECORD = "built.json"
METADATA = "dist-info"
LIBRARY_SUFFIXES = (".so", ".pyd", ".dylib")

# Run by a fresh interpreter outside the checkout, so what it imports is what the environment serves.
PROBE = """
import json, vfs, vfs.native
library = vfs.native.extension()
print(json.dumps({"version": vfs.__version__, "library": library.__file__, "protocol": library.PROTOCOL_VERSION,
                  "expected": vfs.native.EXPECTED_PROTOCOL}))
"""


# ---------------------------------------------------------------------------
# What the library is built from
# ---------------------------------------------------------------------------


def inputs_digest(repo: Path) -> str:
    """One digest over the name and the bytes of every input in *repo*'s working tree."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *INPUTS],
        cwd=repo,
        capture_output=True,
        check=True,
    ).stdout
    # A deleted file is still listed until the deletion is staged; it is no input.
    names = sorted(name for name in set(listed.split(b"\0")) if name and (repo / os.fsdecode(name)).is_file())
    if not names:
        _refuse(f"{repo} holds no input of the extension")
    digest = hashlib.sha256()
    for name in names:
        digest.update(name + b"\0" + hashlib.sha256((repo / os.fsdecode(name)).read_bytes()).digest())
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Packing, in the job that builds
# ---------------------------------------------------------------------------


def pack(repo: Path, wheel: Path, folder: Path, inputs: str, profile: str) -> None:
    """Write *wheel*'s library and metadata to *folder*, with a record of the *inputs* read before the build."""
    if inputs_digest(repo) != inputs:
        changed = subprocess.run(
            ["git", "status", "--porcelain", "--", *INPUTS], cwd=repo, capture_output=True, text=True, check=True
        ).stdout
        _refuse(f"an input of the extension changed while it was built: {' '.join(changed.split())}")
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        libraries = [name for name in names if name.startswith("vfs/_native.") and name.endswith(LIBRARY_SUFFIXES)]
        if len(libraries) != 1:
            _refuse(f"{wheel.name} holds {libraries}, and one compiled library is needed")
        library = libraries[0].removeprefix("vfs/")
        (folder / library).write_bytes(archive.read(libraries[0]))
        for name in names:
            top, _, inner = name.partition("/")
            if top.endswith(".dist-info") and inner and not name.endswith("/") and inner != "RECORD":
                target = folder / METADATA / inner
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(archive.read(name))
    files = {name: _sha256(folder / name) for name in _files(folder)}
    record = {"inputs": inputs, "profile": profile, "library": library, "files": files}
    (folder / RECORD).write_text(json.dumps(record, indent=2) + "\n")


# ---------------------------------------------------------------------------
# Installing, in each job that tests
# ---------------------------------------------------------------------------


def install(repo: Path, folder: Path) -> None:
    """Install *folder*'s library over *repo* in this interpreter's environment, and prove it is what is imported."""
    placed = place(repo, folder)
    with tempfile.TemporaryDirectory() as scratch:
        wheel = editable_wheel(repo, folder, Path(scratch))
        # The interpreter is named: `uv pip` would take UV_PYTHON, which a runner sets, over this environment.
        uv = ["uv", "pip", "install", "--python", sys.executable, "--no-deps", "--no-index", "--reinstall", str(wheel)]
        subprocess.run(uv, check=True)
        ran = subprocess.run(
            [sys.executable, "-I", "-c", PROBE], cwd=scratch, capture_output=True, text=True, check=False
        )
    if ran.returncode != 0:
        _refuse(f"the installed vfs does not import:\n{ran.stderr}")
    found = json.loads(ran.stdout)
    version = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    if found["version"] != version:
        _refuse(f"the installed vfs is {found['version']}, and pyproject.toml names {version}")
    if not Path(found["library"]).samefile(placed):
        _refuse(f"vfs imports {found['library']}, and not the library placed at {placed}")
    if found["protocol"] != found["expected"]:
        _refuse(f"the library speaks protocol {found['protocol']}, and vfs expects {found['expected']}")
    record = json.loads((folder / RECORD).read_text())
    print(
        f"installed vfs-py {version} with {placed.name}, protocol {found['protocol']}, "
        f"{record['profile']} profile, inputs {record['inputs'][:16]}"
    )


def place(repo: Path, folder: Path) -> Path:
    """Put *folder*'s library alone in *repo*'s package, once its record names *repo*'s inputs and each file."""
    record = _read_record(folder)
    library = _held(folder, record["library"])
    _held(folder, METADATA)
    inputs = inputs_digest(repo)
    if record["inputs"] != inputs:
        _refuse(f"{library} was built from other inputs: {record['inputs']}, and this checkout holds {inputs}")
    for name, sha256 in record["files"].items():
        if _sha256(_held(folder, name)) != sha256:
            _refuse(f"{folder / name} is not the file its record names")
    if unnamed := sorted(set(_files(folder)) - set(record["files"])):
        _refuse(f"the record of {folder} does not name {', '.join(unnamed)}")
    # Read before anything is placed, so a refusal leaves the older library as it was.
    _field(folder / METADATA / "METADATA", "Version")
    _field(folder / METADATA / "WHEEL", "Tag")
    package = repo / "src" / "vfs"
    target = package / library.name
    # Moved into place whole: a process that runs on the older library keeps its own copy.
    arriving = package / f"{library.name}.arriving"
    shutil.copyfile(library, arriving)
    for older in package.glob("_native.*"):
        if older.name.endswith(LIBRARY_SUFFIXES) and older != target:
            older.unlink()
    arriving.replace(target)
    return target


def editable_wheel(repo: Path, folder: Path, out: Path) -> Path:
    """Write a wheel of *folder*'s metadata and one path file that names *repo*'s ``src``; it holds no module."""
    metadata = folder / METADATA
    version = _field(metadata / "METADATA", "Version")
    info = f"vfs_py-{version}.dist-info"
    files = {"vfs_py.pth": f"{repo / 'src'}\n".encode()}
    for path in sorted(metadata.rglob("*")):
        if path.is_file():
            files[f"{info}/{path.relative_to(metadata).as_posix()}"] = path.read_bytes()
    rows = [f"{name},sha256={_urlsafe(data)},{len(data)}" for name, data in files.items()]
    files[f"{info}/RECORD"] = "\n".join([*rows, f"{info}/RECORD,,", ""]).encode()
    wheel = out / f"vfs_py-{version}-{_field(metadata / 'WHEEL', 'Tag')}.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return wheel


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _refuse(message: str) -> NoReturn:
    raise SystemExit(f"error: {message}")


def _held(folder: Path, name: str) -> Path:
    path = folder / name
    if not path.exists():
        _refuse(f"{folder} holds no {name}")
    return path


def _files(folder: Path) -> list[str]:
    """The packed files under *folder* but the record itself, each by its path with forward slashes."""
    names = (path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
    return sorted(name for name in names if name != RECORD)


def _read_record(folder: Path) -> dict[str, Any]:
    path = _held(folder, RECORD)
    try:
        record = json.loads(path.read_text())
    except ValueError:
        record = None
    if not isinstance(record, dict) or not {"inputs", "profile", "library", "files"} <= set(record):
        _refuse(f"{path} is no whole record of a built extension")
    return record


def _field(path: Path, name: str) -> str:
    """The value of the header *name* in a metadata file of the wheel."""
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith(f"{name}: "):
            return line.removeprefix(f"{name}: ")
    _refuse(f"{path} states no {name}")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _urlsafe(data: bytes) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("inputs", help="print the digest of what the library is built from")
    packing = commands.add_parser("pack", help="take the library out of the one wheel in a folder")
    packing.add_argument("wheels", type=Path)
    packing.add_argument("folder", type=Path)
    packing.add_argument("--inputs", required=True)
    packing.add_argument("--profile", required=True)
    installing = commands.add_parser("install", help="install a packed library over this checkout")
    installing.add_argument("folder", type=Path)
    args = parser.parse_args(argv)
    if args.command == "inputs":
        print(inputs_digest(REPO))
    elif args.command == "pack":
        wheels = sorted(args.wheels.glob("*.whl"))
        if len(wheels) != 1:
            _refuse(f"{args.wheels} holds {len(wheels)} wheels, and one is needed")
        pack(REPO, wheels[0], args.folder, args.inputs, args.profile)
    else:
        install(REPO, args.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
