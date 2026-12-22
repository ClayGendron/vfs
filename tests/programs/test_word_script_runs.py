"""Stored scripts run by the word their first line names, on the real programs, by one caller in a closed world.

``ann`` holds ``read_write`` at ``/work`` and ``read`` at ``/bin``, and nothing anywhere else.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

import pytest

from tests.support.caller_files import ANN, SYSTEM, granted
from vfs import AsyncVirtualFileSystem, Decision, ReadStep, Step, policy
from vfs.result_errors import ErrorKind, Severity

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@pytest.fixture
async def fs() -> AsyncIterator[AsyncVirtualFileSystem]:
    kernel = AsyncVirtualFileSystem()
    await _closed(kernel)
    yield kernel
    await kernel.close()


async def _closed(fs: AsyncVirtualFileSystem) -> None:
    assert (await fs.mkdir("/work", authority=SYSTEM)).success
    await granted(fs, work="read_write", bin="read")


async def _script(fs: AsyncVirtualFileSystem, path: str, body: str) -> None:
    assert (await fs.write(path=path, content=body, executable=True, parents=True, authority=ANN)).success


async def _line(fs: AsyncVirtualFileSystem, line: str) -> tuple[str, str]:
    ran = await fs.cli(line, cwd="/work", authority=ANN)
    return ran.stdout, ran.stderr


PERL: Final = """#!/usr/bin/perl -w
print "$0|@ARGV|", <STDIN>, "\\n";
my $none; print "is $none\\n";
exit 3;
"""


@pytest.mark.programs("perl")
async def test_a_perl_script_runs_by_its_first_line(fs: AsyncVirtualFileSystem) -> None:
    await _script(fs, "/work/s.pl", PERL)
    ran = await fs.exec("/work/s.pl", ["a b", "-z"], stdin=b"in", authority=ANN)
    assert (ran.success, ran.exit_code, ran.stdout) == (True, 3, "/work/s.pl|a b -z|in\nis \n")
    assert "uninitialized value $none" in ran.stderr
    out, _ = await _line(fs, "printf x | ./s.pl a | head -1; ./s.pl > /dev/null 2>&1; echo $?")
    assert out == "/work/s.pl|a|x\n3\n"


@pytest.mark.programs("awk")
async def test_an_awk_script_runs_by_its_first_line(fs: AsyncVirtualFileSystem) -> None:
    await _script(fs, "/work/count.awk", "#!/usr/bin/awk -f\n{ n++ } END { print n; exit n }\n")
    assert (await fs.write(path="/work/three.txt", content="a\nb\nc\n", authority=ANN)).success
    assert await _line(fs, "./count.awk three.txt; echo $?") == ("3\n3\n", "")
    assert await _line(fs, "printf 'a\\nb\\n' | ./count.awk | cat") == ("2\n", "")


@pytest.mark.programs("jq")
async def test_a_jq_script_runs_by_its_first_line(fs: AsyncVirtualFileSystem) -> None:
    await _script(fs, "/work/more.jq", "#!/usr/bin/jq -f\n.a + 1\n")
    assert (await fs.write(path="/work/d.json", content='{"a": 41}\n', authority=ANN)).success
    assert await _line(fs, "./more.jq d.json; echo '{\"a\": 1}' | ./more.jq | cat") == ("42\n2\n", "")
    ran = await fs.exec("/work/more.jq", stdin=b"{", authority=ANN)
    assert (ran.success, ran.exit_code == 0) == (True, False)


@pytest.mark.slow
@pytest.mark.programs("python")
async def test_a_python_script_runs_by_its_first_line(python_image: str) -> None:
    """One ``read`` more than the 14 verb calls of the same script typed, which imports one file beside it."""
    fs = AsyncVirtualFileSystem(python_image=python_image)
    await _closed(fs)
    await _script(fs, "/work/s.py", "#!/usr/bin/env python3\nimport sys, helpers\nprint(sys.argv, helpers.X)\n")
    assert (await fs.write(path="/work/helpers.py", content="X = 42\n", authority=ANN)).success
    asked: list[str] = []

    @policy
    async def seen(step: Step) -> Decision:
        asked.append(step.verb)
        return Decision.allow()

    fs.add_policy(seen)
    ran = await fs.exec("/work/s.py", ["a b", "-z"], cwd="/bin", authority=ANN)
    assert (ran.stdout, ran.stderr, ran.exit_code, ran.errors) == ("['/work/s.py', 'a b', '-z'] 42\n", "", 0, [])
    assert asked[:3] == ["exec", "read", "exec"]
    assert len(asked) - asked.count("exec") == 14 + 1
    await fs.close()


@pytest.mark.programs("js")
async def test_a_node_script_runs_by_its_first_line(fs: AsyncVirtualFileSystem) -> None:
    shown = 'console.log(process.argv.slice(1).join("|"));\n'
    for name, body in {
        "s.mjs": shown,
        "s": shown,
        "imports.js": f'import path from "node:path";\n{shown}',
        "types.ts": f"const n: number = 1;\n{shown}",
    }.items():
        word = "bun" if name.endswith(".ts") else "node"
        await _script(fs, f"/work/{name}", f"#!/usr/bin/env {word}\n{body}")
        ran = await fs.exec(f"/work/{name}", ["a b", "--inspect"], authority=ANN)
        assert (ran.stdout, ran.stderr, ran.exit_code) == (f"/work/{name}|a b|--inspect\n", "", 0)
    await _script(fs, "/work/common.js", '#!/usr/bin/env node\nconst path = require("path");\nconsole.log(1);\n')
    ran = await fs.exec("/work/common.js", authority=ANN)
    assert (ran.success, ran.exit_code, ran.stdout, "SyntaxError" in ran.stderr) == (True, 1, "", True)


@pytest.mark.programs("perl")
async def test_a_script_its_program_may_not_read_shows_no_text(fs: AsyncVirtualFileSystem) -> None:
    await _script(fs, "/work/s.pl", "#!/usr/bin/perl\nprint 'of the script';\n")
    reads: list[ReadStep] = []

    @policy
    async def the_first_alone(step: ReadStep) -> Decision:
        reads.append(step)
        return Decision.allow() if len(reads) == 1 else Decision.deny("no more")

    fs.add_policy(the_first_alone)
    ran = await fs.exec("/work/s.pl", authority=ANN)
    assert (ran.success, ran.exit_code == 0, len(reads)) == (True, False, 2)
    assert "of the script" not in str(ran)
    assert [(error.kind, error.severity) for error in ran.errors] == [(ErrorKind.policy_denied, Severity.warning)]
