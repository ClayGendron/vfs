"""The package face: what ``vfs`` exports, what importing it loads, and what the docs import."""

from __future__ import annotations

import inspect
import re
import subprocess
import sys
from pathlib import Path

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
