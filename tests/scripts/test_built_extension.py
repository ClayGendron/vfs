"""A job installs the library another job built only when that library was made from the job's own commit."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parents[2]
WORKFLOWS = REPO / ".github" / "workflows"
_SPEC = importlib.util.spec_from_file_location("built_extension", REPO / "scripts" / "built_extension.py")
assert _SPEC is not None and _SPEC.loader is not None
built_extension = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(built_extension)

# One file for each input of the build, as a checkout of this repository holds them.
INPUT_FILES = (
    "crates/vfs-core/src/lib.rs",
    "crates/vfs-shell/src/lib.rs",
    "crates/vfs-core/build.rs",
    "Cargo.toml",
    "Cargo.lock",
    "pyproject.toml",
    "README.md",
    "LICENSE",
    "scripts/built_extension.py",
    ".github/workflows/extension.yml",
)
WHEEL_NAME = "vfs_py-1.2.3-cp311-abi3-linux_x86_64.whl"
DIST_INFO = "vfs_py-1.2.3.dist-info"

# The jobs that import vfs, each of which takes the library the run built.
TAKERS = {"test.yml": {"test", "engines"}, "lint.yml": {"lint"}, "test-dialects.yml": {"conformance"}}


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    """A small repository that holds every input, committed, and one Python module that is no input."""
    repo = tmp_path / "checkout"
    for name in (*INPUT_FILES, "src/vfs/__init__.py"):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name}\n")
    (repo / "pyproject.toml").write_text('[project]\nversion = "1.2.3"\n')
    (repo / ".gitignore").write_text("*.so\ndist/\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    return repo


def _wheel(folder: Path, libraries: tuple[str, ...]) -> Path:
    path = folder / WHEEL_NAME
    with zipfile.ZipFile(path, "w") as wheel:
        for library in libraries:
            wheel.writestr(f"vfs/{library}", f"machine code of {library}")
        wheel.writestr("vfs/__init__.py", "")
        wheel.writestr("vfs/_native.pyi", "")
        wheel.writestr(f"{DIST_INFO}/METADATA", "Metadata-Version: 2.4\nName: vfs-py\nVersion: 1.2.3\n")
        wheel.writestr(f"{DIST_INFO}/WHEEL", "Wheel-Version: 1.0\nTag: cp311-abi3-linux_x86_64\n")
        wheel.writestr(f"{DIST_INFO}/entry_points.txt", "[console_scripts]\nvfs=vfs.cli:main\n")
        wheel.writestr(f"{DIST_INFO}/licenses/LICENSE", "a license")
        wheel.writestr(f"{DIST_INFO}/RECORD", "stale")
    return path


@pytest.fixture
def built(checkout: Path, tmp_path: Path) -> Path:
    """What the building job passes on, packed from the checkout as it stands."""
    folder = tmp_path / "built"
    built_extension.pack(
        checkout, _wheel(tmp_path, ("_native.abi3.so",)), folder, built_extension.inputs_digest(checkout), "quick"
    )
    return folder


# ---------------------------------------------------------------------------
# What the library is built from
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", INPUT_FILES)
def test_a_change_to_any_input_changes_the_digest(checkout: Path, name: str) -> None:
    """An input left out of the digest lets a library made from older code pass the tests of newer code."""
    before = built_extension.inputs_digest(checkout)
    (checkout / name).write_text("changed\n")
    assert built_extension.inputs_digest(checkout) != before


def test_a_new_a_renamed_and_a_deleted_source_each_change_the_digest(checkout: Path) -> None:
    """Guards a digest over the contents alone, and one that reads the last commit in place of the working tree."""
    seen = [built_extension.inputs_digest(checkout)]
    added = checkout / "crates/vfs-core/src/added.rs"
    added.write_text("pub fn added() {}\n")
    seen.append(built_extension.inputs_digest(checkout))
    added.rename(added.with_name("adder.rs"))  # its place in the order is kept, so the name alone differs
    seen.append(built_extension.inputs_digest(checkout))
    (checkout / "crates/vfs-core/src/lib.rs").unlink()
    seen.append(built_extension.inputs_digest(checkout))
    assert len(set(seen)) == 4


def test_a_python_module_is_no_input(checkout: Path) -> None:
    """The library is kept over a change that cannot reach it."""
    before = built_extension.inputs_digest(checkout)
    (checkout / "src/vfs/__init__.py").write_text("changed = True\n")
    assert built_extension.inputs_digest(checkout) == before


def test_a_folder_that_holds_no_input_has_no_digest(tmp_path: Path) -> None:
    """The digest of nothing is one value for every commit, so it is refused."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    with pytest.raises(SystemExit, match="no input of the extension"):
        built_extension.inputs_digest(tmp_path)


# ---------------------------------------------------------------------------
# What is passed on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("library", ["_native.abi3.so", "_native.pyd"])
def test_the_pack_takes_the_library_whatever_its_platform_names_it(
    checkout: Path, tmp_path: Path, library: str
) -> None:
    digest = built_extension.inputs_digest(checkout)
    built_extension.pack(checkout, _wheel(tmp_path, (library,)), tmp_path / "out", digest, "released")
    record = json.loads((tmp_path / "out" / "built.json").read_text())
    assert (record["inputs"], record["profile"], record["library"]) == (digest, "released", library)
    assert (tmp_path / "out" / library).read_text() == f"machine code of {library}"


@pytest.mark.parametrize("libraries", [(), ("_native.abi3.so", "_native.pyd")], ids=["none", "two"])
def test_a_wheel_without_exactly_one_library_is_not_packed(
    checkout: Path, tmp_path: Path, libraries: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit, match="one compiled library"):
        built_extension.pack(
            checkout,
            _wheel(tmp_path, libraries),
            tmp_path / "out",
            built_extension.inputs_digest(checkout),
            "quick",
        )


def test_a_build_that_changed_an_input_is_not_packed(checkout: Path, tmp_path: Path) -> None:
    """Cargo rewrites a lock that is out of date, and the library is then not the one the key names."""
    digest = built_extension.inputs_digest(checkout)
    (checkout / "Cargo.lock").write_text("rewritten by the build\n")
    with pytest.raises(SystemExit, match=r"changed while it was built.*Cargo\.lock"):
        built_extension.pack(checkout, _wheel(tmp_path, ("_native.abi3.so",)), tmp_path / "out", digest, "quick")


# ---------------------------------------------------------------------------
# What is installed
# ---------------------------------------------------------------------------


def _placed(checkout: Path) -> list[str]:
    return sorted(path.name for path in (checkout / "src/vfs").glob("_native*"))


def test_a_library_from_another_commits_inputs_is_refused(checkout: Path, built: Path) -> None:
    (checkout / "crates/vfs-core/src/lib.rs").write_text("pub fn newer() {}\n")
    with pytest.raises(SystemExit, match="built from other inputs"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


@pytest.mark.parametrize("missing", ["built.json", "_native.abi3.so", "dist-info"])
def test_a_missing_part_is_refused(checkout: Path, built: Path, missing: str) -> None:
    (built / missing).rename(built / "elsewhere")
    with pytest.raises(SystemExit, match=f"holds no {missing}"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


def test_a_library_that_is_not_the_one_recorded_is_refused(checkout: Path, built: Path) -> None:
    """Guards a cut transfer, and a library put beside another build's record."""
    (built / "_native.abi3.so").write_text("other machine code")
    with pytest.raises(SystemExit, match="is not the file its record names"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


@pytest.mark.parametrize("name", ["dist-info/entry_points.txt", "dist-info/METADATA", "dist-info/licenses/LICENSE"])
def test_a_changed_or_a_missing_file_of_the_metadata_is_refused(checkout: Path, built: Path, name: str) -> None:
    """Guards a record of the library alone, under which a changed script or a dropped requirement installs."""
    held = (built / name).read_text()
    (built / name).write_text(f"{held}Requires-Dist: another\n")
    with pytest.raises(SystemExit, match=f"{name} is not the file its record names"):
        built_extension.place(checkout, built)
    (built / name).unlink()
    with pytest.raises(SystemExit, match=f"holds no {name}"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


def test_a_file_the_record_does_not_name_is_refused(checkout: Path, built: Path) -> None:
    (built / "dist-info" / "top_level.txt").write_text("vfs\n")
    with pytest.raises(SystemExit, match=r"does not name dist-info/top_level\.txt"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


@pytest.mark.parametrize("cut", ['{"inputs": "ab', "[]", '{"inputs": "ab"}'], ids=["half", "no-object", "no-files"])
def test_a_cut_record_is_refused_in_words(checkout: Path, built: Path, cut: str) -> None:
    (built / "built.json").write_text(cut)
    with pytest.raises(SystemExit, match=r"built\.json is no whole record"):
        built_extension.place(checkout, built)
    assert _placed(checkout) == []


@pytest.mark.parametrize(("name", "field"), [("METADATA", "Version"), ("WHEEL", "Tag")])
def test_metadata_without_a_field_the_install_needs_is_refused_in_words(
    checkout: Path, tmp_path: Path, name: str, field: str
) -> None:
    whole = _wheel(tmp_path, ("_native.abi3.so",))
    (tmp_path / "cut").mkdir()
    cut = tmp_path / "cut" / WHEEL_NAME
    with zipfile.ZipFile(whole) as source, zipfile.ZipFile(cut, "w") as target:
        for held in source.namelist():
            lines = source.read(held).decode().splitlines(keepends=True)
            kept = [line for line in lines if not (held.endswith(f"/{name}") and line.startswith(f"{field}: "))]
            target.writestr(held, "".join(kept))
    built_extension.pack(checkout, cut, tmp_path / "out", built_extension.inputs_digest(checkout), "quick")
    with pytest.raises(SystemExit, match=f"{name} states no {field}"):
        built_extension.place(checkout, tmp_path / "out")
    assert _placed(checkout) == []


@pytest.mark.parametrize(
    ("wrong", "returncode", "refusal"),
    [
        ({}, 0, None),
        ({}, 1, "does not import:\nthe interpreter's own words"),
        ({"version": "1.2.2"}, 0, "the installed vfs is 1.2.2, and pyproject.toml names 1.2.3"),
        ({"library": __file__}, 0, "and not the library placed at"),
        ({"protocol": 27}, 0, "speaks protocol 27, and vfs expects 28"),
    ],
    ids=["right", "import", "version", "library", "protocol"],
)
def test_the_install_proves_what_the_environment_imports(
    monkeypatch: pytest.MonkeyPatch,
    checkout: Path,
    built: Path,
    wrong: dict[str, Any],
    returncode: int,
    refusal: str | None,
) -> None:
    """One wrong value of the probe at a time: each of the four proofs is alone in refusing its own."""
    library = str(checkout / "src/vfs/_native.abi3.so")
    answer = json.dumps({"version": "1.2.3", "library": library, "protocol": 28, "expected": 28, **wrong})
    run = subprocess.run
    installs: list[list[str]] = []

    def answered(command: list[str], **options: Any) -> subprocess.CompletedProcess[Any]:
        if command[0] == "git":
            return run(command, **options)
        if command[0] == "uv":
            installs.append(command)
            return subprocess.CompletedProcess(command, 0)
        return subprocess.CompletedProcess(command, returncode, answer, "the interpreter's own words")

    monkeypatch.setattr(built_extension.subprocess, "run", answered)
    if refusal is None:
        built_extension.install(checkout, built)
    else:
        with pytest.raises(SystemExit, match=refusal):
            built_extension.install(checkout, built)
    assert len(installs) == 1


def test_the_placed_library_is_the_only_one_beside_the_package(checkout: Path, built: Path) -> None:
    """Python prefers one suffix over another, so an older library of another name would be imported in its place."""
    (checkout / "src/vfs/_native.cpython-313-x86_64-linux-gnu.so").write_text("an older build")
    (checkout / "src/vfs/_native.pyi").write_text("the stub stays")
    placed = built_extension.place(checkout, built)
    assert placed.read_text() == "machine code of _native.abi3.so"
    assert _placed(checkout) == ["_native.abi3.so", "_native.pyi"]


def test_the_editable_wheel_points_at_this_checkout_and_holds_no_module(
    checkout: Path, built: Path, tmp_path: Path
) -> None:
    """A wheel that held the package would test the Python of the build's commit and not of this one."""
    path = built_extension.editable_wheel(checkout, built, tmp_path)
    assert path.name == WHEEL_NAME
    with zipfile.ZipFile(path) as wheel:
        names = set(wheel.namelist())
        assert wheel.read("vfs_py.pth").decode() == f"{checkout / 'src'}\n"
        record = wheel.read(f"{DIST_INFO}/RECORD").decode()
    kept = {f"{DIST_INFO}/{name}" for name in ("METADATA", "WHEEL", "entry_points.txt", "licenses/LICENSE", "RECORD")}
    assert names == {"vfs_py.pth", *kept}
    assert {line.partition(",")[0] for line in record.splitlines()} == names


# ---------------------------------------------------------------------------
# The workflows that use it
# ---------------------------------------------------------------------------


def _workflow(name: str) -> dict[Any, Any]:
    loaded: dict[Any, Any] = yaml.safe_load((WORKFLOWS / name).read_text())
    return loaded


def test_the_extension_is_kept_under_every_input_and_no_other_key() -> None:
    """A key without the profile or the digest, or a fallback to a near key, serves a library made from other code."""
    (job,) = _workflow("extension.yml")["jobs"].values()
    steps = {step.get("id", step["name"]): step for step in job["steps"] if "name" in step}
    run = steps["key"]["run"]
    assert "compiler=$(rustc -vV " in run and "inputs=$(uv run --no-project python scripts/built_extension.py i" in run
    (machine,) = [line for line in run.splitlines() if line.startswith("machine=")]
    for part in ("$RUNNER_OS", "$RUNNER_ARCH", "${ImageOS", "${compiler", "$PROFILE"):
        assert part in machine, f"the key does not name {part}"
    assert "library=extension-$machine-$inputs" in run and "cargo=cargo-$machine" in run
    assert "restore-keys" not in (WORKFLOWS / "extension.yml").read_text()
    caches = [step for step in job["steps"] if "actions/cache" in str(step.get("uses"))]
    keys = {step["with"]["path"]: step["with"]["key"] for step in caches}
    assert keys["dist/extension"] == "${{ steps.key.outputs.library }}"
    assert len(caches) == 4 and len(keys) == 2, "a cache is restored under one path or key and saved under another"


def test_a_pull_request_takes_the_quick_build_and_every_other_run_the_released_one() -> None:
    """Guards the released form tested nowhere before a release, and a quick profile that is one in name alone."""
    (job,) = _workflow("extension.yml")["jobs"].values()
    quick = "(inputs.keep-only || github.event_name == 'pull_request') && 'quick' || 'released'"
    assert job["env"]["PROFILE"] == "${{ " + quick + " }}"
    (setting,) = [step for step in job["steps"] if "CARGO_PROFILE" in str(step.get("run"))]
    assert setting["if"] == "env.PROFILE == 'quick'"
    assert setting["run"].splitlines() == [
        'echo "CARGO_PROFILE_RELEASE_LTO=off" >> "$GITHUB_ENV"',
        'echo "CARGO_PROFILE_RELEASE_CODEGEN_UNITS=16" >> "$GITHUB_ENV"',
    ]
    kept = _workflow("test.yml")["jobs"]["extension-kept"]
    assert kept["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/dev'"
    assert kept["with"]["keep-only"] is True


def test_the_build_starts_from_this_commits_crates_and_the_digest_the_key_holds() -> None:
    """Guards a crate served from cargo's cache, and a digest read after the build, which would hide a changed input."""
    (job,) = _workflow("extension.yml")["jobs"].values()
    (build,) = [step for step in job["steps"] if "uv build" in str(step.get("run"))]
    clean, made = (build["run"].index(words) for words in ("cargo clean --release", "uv build --wheel"))
    assert clean < made
    line = build["run"][clean:].partition("\n")[0]
    assert line.split()[3:] == ["-p", "vfs-core", "-p", "vfs-shell", "-p", "vfs-shell-wasm"]
    assert '--inputs "${{ steps.key.outputs.inputs }}"' in build["run"]


def test_a_push_that_changes_any_input_runs_the_tests_workflow() -> None:
    """A merge that changed an input and ran nothing would leave dev with no library for later pull requests."""
    watched = set(_workflow("test.yml")[True]["push"]["paths"])
    assert {"crates/**", "Cargo.toml", "Cargo.lock", "pyproject.toml", "README.md", "LICENSE"} <= watched


def test_cargos_cache_is_saved_on_dev_alone() -> None:
    (job,) = _workflow("extension.yml")["jobs"].values()
    (save,) = [
        step
        for step in job["steps"]
        if "cache/save" in str(step.get("uses")) and "~/.cargo" in str(step["with"]["path"])
    ]
    assert "github.event_name == 'push' && github.ref == 'refs/heads/dev'" in save["if"]


@pytest.mark.parametrize("name", sorted(TAKERS))
def test_each_job_that_imports_vfs_takes_the_library_this_run_built(name: str) -> None:
    """A job that syncs the project builds it again, or runs on whatever its cache held."""
    jobs = _workflow(name)["jobs"]
    for taker in TAKERS[name]:
        job = jobs[taker]
        assert jobs[job["needs"]]["uses"] == "./.github/workflows/extension.yml"
        assert job["env"]["UV_NO_SYNC"] == "1", f"{taker}: `uv run` would sync, and so build, the project"
        (taken,) = [step for step in job["steps"] if "download-artifact" in str(step.get("uses"))]
        assert set(taken["with"]) == {"name", "path"}, f"{taker}: the artifact may come from another run"
        assert taken["with"]["name"] == "extension-${{ runner.os }}"
        installs = [step for step in job["steps"] if "scripts/install_built.sh" in str(step.get("run"))]
        assert len(installs) == 1, taker
        assert not any("uv sync" in str(step.get("run")) for step in job["steps"]), taker


@pytest.mark.parametrize("name", ["docs-site.yml", "extension.yml", "lint.yml", "test-dialects.yml", "test.yml"])
def test_a_check_workflow_holds_no_right_to_write(name: str) -> None:
    """A pull request's code runs in these jobs, so none has a token that writes or the base branch's secrets."""
    workflow = _workflow(name)
    assert workflow["permissions"] == {"contents": "read"}
    assert "pull_request_target" not in workflow[True]  # PyYAML reads the key `on` as the boolean true
    assert not any("permissions" in job or "secrets" in job for job in workflow["jobs"].values())


@pytest.mark.parametrize("name", ["docs-site.yml", "lint.yml", "test-dialects.yml", "test.yml"])
def test_a_newer_push_to_a_pull_request_cancels_the_older_run(name: str) -> None:
    """One group for each pull request and one for dev; a push to main or a run by hand has a group of its own."""
    concurrency = _workflow(name)["concurrency"]
    assert concurrency["cancel-in-progress"] is True
    dev = "github.event_name == 'push' && github.ref == 'refs/heads/dev' && 'dev'"
    group = f"github.event.pull_request.number || {dev} || github.run_id"
    assert concurrency["group"] == "${{ github.workflow }}-${{ " + group + " }}"
