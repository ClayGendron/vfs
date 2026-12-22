"""The package face: what ``vfs`` exports, what importing it loads, and what the docs import."""

from __future__ import annotations

import ast
import inspect
import re
import subprocess
import sys
import tomllib
from pathlib import Path
from typing import Any, NamedTuple

import pytest
import yaml
from packaging.requirements import Requirement
from packaging.utils import parse_wheel_filename

import vfs
import vfs.models
import vfs.session
import vfs.session_records
import vfs.skills
import vfs.storage.backends
import vfs.sync_session
from vfs import (
    AsyncSession,
    AsyncVirtualFileSystem,
    DatabaseStorage,
    Entry,
    InMemoryStorage,
    Session,
    VirtualFileSystem,
)
from vfs.result_errors import KIND_CONTRACTS, ErrorKind

ROOT = Path(__file__).resolve().parents[1]
# A fence that reaches past the package face for a name the face carries.
SUBMODULE_IMPORT = re.compile(r"from vfs\.(?:storage|models)\S* import .*\b(?:DatabaseStorage|InMemoryStorage|Entry)\b")
# The methods of the one object that wasiverse also has as functions, which vfs never calls off the module.
ONE_OBJECTS_METHODS = frozenset(
    {
        "catalog",
        "make_snapshot",
        "manual",
        "open_session",
        "packages",
        "run",
        "run_async",
        "run_wasm",
        "run_wasm_async",
    }
)
PROGRAM_STORE = "programs/store.py"
# The wheel tag of each platform the publish workflow builds: a pattern, since a tag names a system's version.
PLATFORM_TAGS = {
    "linux-x86_64": r"manylinux_2_(\d+)_x86_64",
    "linux-aarch64": r"manylinux_2_(\d+)_aarch64",
    "macos-aarch64": r"macosx_\d+_\d+_arm64",
    "macos-x86_64": r"macosx_\d+_\d+_x86_64",
    "windows-x64": r"win_amd64",
}
LINUX_GLIBC_MINOR = 28
WRITE_FACES = (AsyncVirtualFileSystem, VirtualFileSystem, AsyncSession, Session)


def test_the_etl_names_are_exported_from_the_package() -> None:
    assert Entry is vfs.models.Entry
    assert DatabaseStorage is vfs.storage.backends.DatabaseStorage
    assert InMemoryStorage is vfs.storage.backends.InMemoryStorage
    assert {"Entry", "DatabaseStorage", "InMemoryStorage"} <= set(vfs.__all__)
    assert vfs.__all__ == sorted(vfs.__all__)


def test_importing_vfs_loads_no_numpy() -> None:
    """The package's own walk loads no numpy; where numpy is present, the optional Postgres extra is the importer."""
    blocked = "import sys; sys.modules['pgvector'] = None; import vfs; print('numpy' in sys.modules)"
    assert _fresh_interpreter_prints(blocked) == "False"
    installed = "import sys, vfs; print(('numpy' in sys.modules) == ('pgvector.bit' in sys.modules))"
    assert _fresh_interpreter_prints(installed) == "True"


def _fresh_interpreter_prints(probe: str) -> str:
    run = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


def test_write_takes_any_iterable_of_entries() -> None:
    for face in WRITE_FACES:
        assert inspect.signature(face.write).parameters["entries"].annotation == "Iterable[Entry] | None", face


def test_the_session_lifecycle_is_gone() -> None:
    """A session is asked for and never opened or closed, so nothing names the old lifecycle."""
    faces = (AsyncVirtualFileSystem, VirtualFileSystem)
    left: list[str] = [f"{face.__name__}.open_session" for face in faces if hasattr(face, "open_session")]
    left += [name for name in ("CLOSED_SESSION_DETAIL", "closed_refusal") if hasattr(vfs.session, name)]
    if "open a session" in KIND_CONTRACTS[ErrorKind.unauthenticated].hint:
        left.append("the unauthenticated hint")
    assert left == []


def test_the_docs_import_the_etl_names_from_the_package() -> None:
    pages = [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]
    offending = [
        f"{page.relative_to(ROOT)}:{number}: {line}"
        for page in pages
        for number, line in enumerate(page.read_text().splitlines(), 1)
        if SUBMODULE_IMPORT.search(line)
    ]
    assert offending == []
    how_to = (ROOT / "docs/how-to/bulk-load-as-the-system-actor.md").read_text()
    assert "await etl.write((Entry(" in how_to and "for i in range(3)), parents=True)" in how_to


def test_core_identity_imports_without_the_serving_extra() -> None:
    """The core install turns verified claims into an authority with no JWT library and no ``vfs.mcp`` present."""
    probe = (
        "import sys\n"
        "for name in ('jwt', 'mcp', 'joserfc', 'vfs.mcp', 'cryptography'):\n"
        "    sys.modules[name] = None\n"
        "import vfs\n"
        "good = vfs.authority_from_token({'sub': 'member-7'})\n"
        "bad = vfs.authority_from_token({'sub': 'system'})\n"
        "print(good.provenance, good.source_identity, bad.kind)\n"
        "print(sorted(n for n in ('jwt', 'mcp', 'joserfc', 'vfs.mcp') if sys.modules.get(n) is not None))\n"
    )
    assert _fresh_interpreter_prints(probe) == "edge member-7 vfs.invalid\n[]"


def test_the_serving_package_names_its_extra_when_the_library_is_missing() -> None:
    """Without the token library, importing ``vfs.mcp`` says which extra to install."""
    probe = (
        "import sys\n"
        "sys.modules['jwt'] = None\n"
        "try:\n"
        "    import vfs.mcp\n"
        "except ImportError as exc:\n"
        "    print(type(exc).__name__, exc, '|', type(exc.__cause__).__name__)\n"
    )
    printed = _fresh_interpreter_prints(probe)
    assert printed.startswith("ImportError ") and "install vfs-py[mcp]" in printed
    assert printed.endswith("| ModuleNotFoundError")


def test_importing_vfs_loads_no_mcp_types() -> None:
    """The wire's models load only with the module that projects a reply, never with the package."""
    assert _fresh_interpreter_prints("import sys, vfs; print('mcp_types' in sys.modules)") == "False"


def test_importing_vfs_loads_no_mcp_serve() -> None:
    probe = "import sys, vfs; print('vfs.mcp.serve' in sys.modules or 'mcp_types' in sys.modules)"
    assert _fresh_interpreter_prints(probe) == "False"


def test_the_policy_names_are_exported() -> None:
    expected = {
        "Step",
        "Mutation",
        "Line",
        "policy",
        "Policy",
        "Decision",
        "ReadStep",
        "WriteStep",
        "EditStep",
        "DeleteStep",
        "RestoreStep",
        "DestroyStep",
        "StatStep",
        "MkdirStep",
        "MkedgeStep",
        "RmedgeStep",
        "MoveStep",
        "CopyStep",
        "ChmodStep",
        "LsStep",
        "TreeStep",
        "GlobStep",
        "GrepStep",
        "SearchStep",
        "TraverseStep",
        "ExecStep",
        "GrantStep",
        "RevokeStep",
        "GrantsStep",
        "SetPostureStep",
        "AddMemberStep",
        "RemoveMemberStep",
    }
    assert len(expected) == 32
    assert expected <= set(vfs.__all__)
    for name in expected:
        assert hasattr(vfs, name), name


def test_core_import_does_not_load_the_mcp_stack() -> None:
    probe = (
        "import sys, vfs\n"
        "names = ('mcp', 'mcp_types', 'starlette', 'uvicorn', 'jwt', 'vfs.mcp')\n"
        "print(sorted(n for n in names if n in sys.modules))\n"
    )
    assert _fresh_interpreter_prints(probe) == "[]"


def test_cli_core_commands_do_not_load_mcp_stack(tmp_path: Path) -> None:
    """Core CLI commands run with the MCP/JWT/ASGI stack poisoned; vfs serve exits 78 naming vfs-py[mcp]."""
    db_url = f"sqlite+aiosqlite:///{tmp_path / 'cli.db'}"
    probe = (
        "import io, sys\n"
        "poison = ('mcp', 'mcp_types', 'jwt', 'starlette', 'uvicorn', 'vfs.mcp')\n"
        "for name in poison:\n"
        "    sys.modules[name] = None\n"
        "from vfs.cli import _run\n"
        "out1, err1 = io.StringIO(), io.StringIO()\n"
        "rc_help = _run(['--help'], stdout=out1, stderr=err1)\n"
        "out2, err2 = io.StringIO(), io.StringIO()\n"
        f"rc_sh = _run(['sh', '--url', {db_url!r}, '-c', 'echo ok'], stdout=out2, stderr=err2)\n"
        "out3, err3 = io.StringIO(), io.StringIO()\n"
        f"rc_reb = _run(['rebuild', '--url', {db_url!r}], stdout=out3, stderr=err3)\n"
        "loaded = sorted(n for n in poison if sys.modules.get(n) is not None)\n"
        "out4, err4 = io.StringIO(), io.StringIO()\n"
        f"rc_srv = _run(['serve', '--url', {db_url!r}, '--as', 'alice'], stdout=out4, stderr=err4)\n"
        "print(rc_help, rc_sh, out2.getvalue().strip(), rc_reb, loaded, rc_srv, 'vfs-py[mcp]' in err4.getvalue())\n"
    )
    assert _fresh_interpreter_prints(probe) == "0 0 ok 0 [] 78 True"


def test_the_session_values_are_exported_from_the_package() -> None:
    names = {"AsyncSessionAudience", "AudienceChange", "SessionAudience", "SessionInfo", "SessionPage", "SessionRef"}
    assert names <= set(vfs.__all__)
    assert vfs.SessionInfo is vfs.session_records.SessionInfo
    assert vfs.SessionPage is vfs.session_records.SessionPage
    assert vfs.AudienceChange is vfs.session_records.AudienceChange
    assert vfs.AsyncSessionAudience is vfs.session_records.AsyncSessionAudience
    assert vfs.SessionAudience is vfs.sync_session.SessionAudience


def test_what_a_rewind_removed_is_exported_from_the_package() -> None:
    assert "Rewind" in vfs.__all__
    assert vfs.Rewind is vfs.session_records.Rewind


def test_where_a_fork_came_from_is_exported_from_the_package() -> None:
    assert "SessionParent" in vfs.__all__
    assert vfs.SessionParent is vfs.session_records.SessionParent


def test_a_turn_and_a_page_of_turns_are_exported_from_the_package() -> None:
    assert {"Turn", "TurnPage"} <= set(vfs.__all__)
    assert vfs.Turn is vfs.turns.Turn
    assert vfs.TurnPage is vfs.turns.TurnPage


def test_the_reading_of_a_skill_manifest_is_exported_from_the_package() -> None:
    names = ("ManifestFault", "ManifestHead", "manifest_faults", "manifest_head")
    assert set(names) <= set(vfs.__all__)
    assert all(getattr(vfs, name) is getattr(vfs.skills, name) for name in names)


# ---------------------------------------------------------------------------
# The library that runs programs
# ---------------------------------------------------------------------------


def test_vfs_pins_one_wasiverse_release_from_the_package_index() -> None:
    """Guards a pin loosened to a floor, a source other than the index, and a lock left behind the pin."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    asked = [Requirement(line) for line in project["project"]["dependencies"]]
    (wasiverse,) = [requirement for requirement in asked if requirement.name == "wasiverse"]
    (pin,) = wasiverse.specifier
    assert pin.operator == "==" and "*" not in pin.version
    assert "wasiverse" not in project["tool"].get("uv", {}).get("sources", {})
    locked = _locked_wasiverse()
    assert locked["version"] == pin.version
    assert locked["source"] == {"registry": "https://pypi.org/simple"}


def test_the_locked_wasiverse_has_a_wheel_for_every_platform_vfs_publishes() -> None:
    """wasiverse has no source distribution, so a platform with no wheel of it could not install vfs."""
    workflow = yaml.safe_load((ROOT / ".github/workflows/publish.yml").read_text(encoding="utf-8"))
    published = [platform["name"] for platform in workflow["jobs"]["wheels"]["strategy"]["matrix"]["platform"]]
    assert set(published) == set(PLATFORM_TAGS)
    names = [wheel["url"].rpartition("/")[2] for wheel in _locked_wasiverse()["wheels"]]
    tags = {tag.platform for name in names for tag in parse_wheel_filename(name)[3]}
    for platform in published:
        held = [match for tag in tags if (match := re.fullmatch(PLATFORM_TAGS[platform], tag))]
        assert held, f"{platform}: {sorted(tags)}"
        if platform.startswith("linux-"):
            assert min(int(match[1]) for match in held) <= LINUX_GLIBC_MINOR, platform


def test_importing_vfs_starts_no_engine_of_wasiverses() -> None:
    """The library is imported with the package, and its native module waits for the first call."""
    probe = "import sys, vfs; print('wasiverse' in sys.modules, 'wasiverse._native' in sys.modules)"
    assert _fresh_interpreter_prints(probe) == "True False"


def test_no_module_of_vfs_downloads_or_reads_wasiverses_private_names() -> None:
    """Guards a download that vfs's own code could reach, and so one a verb call could reach."""
    uses = _uses_in_the_package()
    assert [use for use in uses if use.name == "download" or use.name.startswith("_")] == []
    # The reading above is made file by file, so no attribute of that name may stand anywhere.
    attributes = [
        (file.name, node.attr)
        for file in sorted((ROOT / "src/vfs").rglob("*.py"))
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8")))
        if isinstance(node, ast.Attribute)
    ]
    assert ("store.py", "catalog") in attributes
    assert [file for file, name in attributes if name == "download"] == []


def test_every_call_of_wasiverse_goes_through_the_one_object() -> None:
    """Guards a second object, and one of the object's methods called as wasiverse's own function."""
    uses = _uses_in_the_package()
    assert {use.file for use in uses if use.name == "Wasiverse" and use.called} == {PROGRAM_STORE}
    assert [use for use in uses if use.off == "module" and use.name in ONE_OBJECTS_METHODS] == []


@pytest.mark.parametrize(
    ("source", "found"),
    [
        ("import wasiverse\nwasiverse.download('jq')", ("module", "download", True)),
        ("import wasiverse as wv\nwv.catalog()", ("module", "catalog", True)),
        ("from wasiverse import download", ("module", "download", False)),
        ("from wasiverse import Wasiverse as W\nW()", ("module", "Wasiverse", True)),
        ("from wasiverse._run import front_door", ("module", "_run", False)),
        ("import wasiverse._run", ("module", "_run", False)),
        ("shared_wasiverse().download('jq')", ("object", "download", True)),
        ("held = shared_wasiverse()\nheld._place", ("object", "_place", False)),
        ("store.shared_wasiverse().catalog()", ("object", "catalog", True)),
        ("held: Wasiverse = shared_wasiverse()\nheld.download('jq')", ("object", "download", True)),
        ("self._held = shared_wasiverse()\nself._held.download('jq')", ("object", "download", True)),
        ("self._held = shared_wasiverse()\nfs._held.download('jq')", ("object", "download", True)),
        ("class Runner:\n    held: Wasiverse\nrunner.held.download('jq')", ("object", "download", True)),
        ("(held := shared_wasiverse()).catalog()\nheld.download('jq')", ("object", "download", True)),
        ("def fetch(held: Wasiverse | None):\n    held.download('jq')", ("object", "download", True)),
    ],
)
def test_the_reading_of_wasiverses_uses_finds_each_shape(source: str, found: tuple[str, str, bool]) -> None:
    """The two tests above read the source, so a shape the reading misses would pass them both."""
    assert found in {(use.off, use.name, use.called) for use in _wasiverse_uses("a.py", source)}


class _Use(NamedTuple):
    """One name read off wasiverse's module or off the one object, and whether it is called there."""

    file: str
    off: str
    name: str
    called: bool


def _locked_wasiverse() -> dict[str, Any]:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    (locked,) = [package for package in lock["package"] if package["name"] == "wasiverse"]
    return locked


def _uses_in_the_package() -> list[_Use]:
    source = ROOT / "src/vfs"
    return [
        use
        for file in sorted(source.rglob("*.py"))
        for use in _wasiverse_uses(file.relative_to(source).as_posix(), file.read_text(encoding="utf-8"))
    ]


def _wasiverse_uses(file: str, source: str) -> list[_Use]:
    """Every name *source* imports from wasiverse, or reads off its module or the one object."""
    nodes = list(ast.walk(ast.parse(source)))
    modules: set[str] = set()
    imported: dict[str, str] = {}
    objects: set[str] = set()
    uses: list[_Use] = []
    for node in nodes:
        if isinstance(node, ast.Import):
            for alias in node.names:
                head, _, rest = alias.name.partition(".")
                if head == "wasiverse":
                    modules.add(alias.asname or head)
                    uses += [_Use(file, "module", part, called=False) for part in rest.split(".") if part]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").partition(".")[0] == "wasiverse":
            uses += [_Use(file, "module", part, called=False) for part in (node.module or "").split(".")[1:]]
            uses += [_Use(file, "module", alias.name, called=False) for alias in node.names]
            imported |= {alias.asname or alias.name: alias.name for alias in node.names}
        elif isinstance(node, ast.Assign) and _is_the_one_object(node.value, frozenset()):
            objects |= {_last_name(target) for target in node.targets}
        elif isinstance(node, ast.NamedExpr) and _is_the_one_object(node.value, frozenset()):
            objects.add(node.target.id)
        elif isinstance(node, ast.AnnAssign) and (
            _names_the_class(node.annotation) or (node.value and _is_the_one_object(node.value, frozenset()))
        ):
            objects.add(_last_name(node.target))
        elif isinstance(node, ast.arg) and node.annotation and _names_the_class(node.annotation):
            objects.add(node.arg)
    called = {id(node.func) for node in nodes if isinstance(node, ast.Call)}
    for node in nodes:
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in modules:
                uses.append(_Use(file, "module", node.attr, id(node) in called))
            elif _is_the_one_object(node.value, objects):
                uses.append(_Use(file, "object", node.attr, id(node) in called))
        elif isinstance(node, ast.Name) and node.id in imported and id(node) in called:
            uses.append(_Use(file, "module", imported[node.id], called=True))
    return uses


def _is_the_one_object(node: ast.expr, objects: frozenset[str] | set[str]) -> bool:
    """Whether *node* is a call of ``shared_wasiverse`` or a name or an attribute in *objects*, which hold one."""
    if isinstance(node, ast.Call):
        name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", None)
        return name == "shared_wasiverse"
    if isinstance(node, ast.NamedExpr):
        return _is_the_one_object(node.value, objects)
    return bool(name := _last_name(node)) and name in objects


def _last_name(node: ast.expr) -> str:
    """The name *node* is read by, an attribute by its own whatever it hangs off, or nothing for any other shape."""
    return node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else ""


def _names_the_class(annotation: ast.expr) -> bool:
    return re.search(r"\bWasiverse\b", ast.unparse(annotation)) is not None
