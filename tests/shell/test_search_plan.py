"""Tests for Rust-backed shell option/search parsing, prefix parity, and pure search planning."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority, Principal
from vfs.native import extension
from vfs.shell import served as served_module

if TYPE_CHECKING:
    import pytest

    from vfs.shell.served import HandBackPlan, IndexedFind, IndexedGrep, RefusedPlan, WalkPlan

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))


def test_native_exposes_rust_option_and_search_parsers() -> None:
    ext = extension()
    assert hasattr(ext, "SHELL_GREP_LONG_NAMES")
    assert hasattr(ext, "shell_parse_options")
    assert hasattr(ext, "shell_parse_grep")
    assert hasattr(ext, "shell_parse_find")
    assert "fixed-strings" in ext.SHELL_GREP_LONG_NAMES
    assert "files-from" in ext.SHELL_GREP_LONG_NAMES


def test_shell_parse_options_supports_unique_long_prefixes_and_help_version() -> None:
    ext = extension()
    longs = [("type", "t", True), ("max-count", "n", True), ("files-from", "files-from", True)]
    tag, payload = ext.shell_parse_options(["--max=5", "-t", "f", "*.py"], "", "tn", longs)
    assert tag == "ok"
    assert payload == ([("n", "5"), ("t", "f")], ["*.py"])
    assert ext.shell_parse_options(["--help"], "", "tn", longs) == ("help", None)
    assert ext.shell_parse_options(["--version"], "", "tn", longs) == ("version", None)
    bad_tag, bad_msg = ext.shell_parse_options(
        ["--m=5"], "", "tn", [("max-count", "n", True), ("min-count", "m", True)]
    )
    assert bad_tag == "misuse"
    assert "ambiguous" in bad_msg


async def test_verb_programs_accept_unique_long_option_prefixes() -> None:
    fs = AsyncVirtualFileSystem()
    assert (
        await fs.write(path="/d/a.txt", content="hello world\nhello again\n", parents=True, authority=SYSTEM)
    ).success
    assert (await fs.write(path="/d/b.txt", content="other text\n", parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success

    g = await fs.cli("glob --max=1 '*.txt' /d", authority=ADA)
    assert g.exit_code == 0
    assert len(g.stdout.splitlines()) == 1

    s = await fs.cli("search --lim=1 hello /d", authority=ADA)
    assert s.exit_code == 0
    assert len(s.stdout.splitlines()) == 1

    e = await fs.cli("edit --al /d/a.txt hello hi && cat /d/a.txt", authority=ADA)
    assert e.exit_code == 0
    assert e.stdout == "hi world\nhi again\n"

    t = await fs.cli("traverse --dep=1 outbound /d/a.txt", authority=ADA)
    assert t.exit_code == 0
    assert t.stdout == "/d/a.txt\n"
    await fs.close()


async def test_find_iwholename_is_served_from_index(monkeypatch: pytest.MonkeyPatch) -> None:
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/d/Alpha.txt", content="x\n", parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    calls: list[str] = []
    real_glob = fs.glob
    real_ls = fs.ls

    async def spy_glob(*args: Any, **kwargs: Any) -> Any:
        calls.append("glob")
        return await real_glob(*args, **kwargs)

    async def spy_ls(*args: Any, **kwargs: Any) -> Any:
        calls.append("ls")
        return await real_ls(*args, **kwargs)

    monkeypatch.setattr(fs, "glob", spy_glob)
    monkeypatch.setattr(fs, "ls", spy_ls)
    res = await fs.cli("find /d -iwholename '*alpha*'", authority=ADA)
    await fs.close()
    assert res.exit_code == 0
    assert res.stdout == "/d/Alpha.txt\n"
    assert calls == ["glob"]


def test_plan_grep_pure_sum_type_covers_every_route() -> None:
    indexed: IndexedGrep | WalkPlan | HandBackPlan | RefusedPlan = served_module.plan_grep(["-rn", "token", "/d"])
    assert isinstance(indexed, served_module.IndexedGrep)
    assert indexed.scan_only is False

    scan = served_module.plan_grep(["-rv", "token", "/d"])
    assert isinstance(scan, served_module.IndexedGrep)
    assert scan.scan_only is True

    walk = served_module.plan_grep(["-ro", "token", "/d"])
    assert isinstance(walk, served_module.WalkPlan)
    assert walk.what == "-o"

    hand_back = served_module.plan_grep(["token", "/d/a.txt"])
    assert isinstance(hand_back, served_module.HandBackPlan)

    refused = served_module.plan_grep(["--files-from=a", "--files-from=b", "token"])
    assert isinstance(refused, served_module.RefusedPlan)
    assert refused.ran.status == 2

    saturated = served_module.plan_grep(["-r99999999999", "m", "/d"])
    assert isinstance(saturated, served_module.IndexedGrep)
    overflow_ctx = served_module.plan_grep(["-rB", "4294967296", "m", "/d"])
    assert isinstance(overflow_ctx, served_module.WalkPlan)


async def test_a_count_the_verb_cannot_take_beside_a_host_option_is_handed_back_and_walks_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan = served_module.plan_grep(["-r", "-m", "0", "--include=*.py", "token", "/d"])
    assert plan == served_module.HandBackPlan("unserved_count_with_host_option")
    fs = AsyncVirtualFileSystem()
    assert (await fs.write(path="/d/a.py", content="token\n", parents=True, authority=SYSTEM)).success
    assert (await fs.grant("/", "ada", "read_write", authority=SYSTEM)).success
    calls: list[str] = []
    for verb in ("grep", "glob", "ls", "read"):
        monkeypatch.setattr(fs, verb, _counted(getattr(fs, verb), verb, calls))
    res = await fs.cli("grep -r -m 0 --include='*.py' token /d", authority=ADA)
    await fs.close()
    assert res.exit_code == 2
    assert res.stdout == ""
    assert calls == []


def _counted(real: Any, verb: str, calls: list[str]) -> Any:
    """``real`` wrapped to record ``verb`` in ``calls`` each time it is called."""

    async def spy(*args: Any, **kwargs: Any) -> Any:
        calls.append(verb)
        return await real(*args, **kwargs)

    return spy


def test_plan_find_pure_sum_type_covers_every_route() -> None:
    indexed: IndexedFind | WalkPlan | HandBackPlan = served_module.plan_find(["/d", "-iwholename", "*a*"])
    assert isinstance(indexed, served_module.IndexedFind)
    assert indexed.starts == ("/d",)
    assert len(indexed.tests) == 1
    assert indexed.tests[0].reads == "path"
    assert indexed.tests[0].nocase is True

    walk = served_module.plan_find(["/d", "-size", "+1"])
    assert isinstance(walk, served_module.WalkPlan)
    assert walk.what == "-size"

    hand_back = served_module.plan_find(["/d", "-nosuch"])
    assert isinstance(hand_back, served_module.HandBackPlan)


def test_every_unique_prefix_of_grep_long_names_parses_without_drift() -> None:
    ext = extension()
    names: list[str] = ext.SHELL_GREP_LONG_NAMES
    assert len(names) >= 40
    all_longs = [*names, "help", "version"]
    for name in names:
        full_no_eq = ext.shell_parse_grep(["-r", f"--{name}", "tok", "/d"])
        full_with_eq = ext.shell_parse_grep(["-r", f"--{name}=1", "tok", "/d"])
        for k in range(1, len(name) + 1):
            prefix = name[:k]
            matches = [cand for cand in all_longs if cand.startswith(prefix)]
            if len(matches) == 1:
                assert ext.shell_parse_grep(["-r", f"--{prefix}", "tok", "/d"]) == full_no_eq, (name, prefix)
                assert ext.shell_parse_grep(["-r", f"--{prefix}=1", "tok", "/d"]) == full_with_eq, (name, prefix)
    # Synonym groups resolve identically on shared prefixes too (--fixed -> fixed-strings, --col -> color)
    assert ext.shell_parse_grep(["-r", "--fix", "tok", "/d"]) == ext.shell_parse_grep(
        ["-r", "--fixed-strings", "tok", "/d"]
    )
    assert ext.shell_parse_grep(["-r", "--col=never", "tok", "/d"]) == ext.shell_parse_grep(
        ["-r", "--color=never", "tok", "/d"]
    )
