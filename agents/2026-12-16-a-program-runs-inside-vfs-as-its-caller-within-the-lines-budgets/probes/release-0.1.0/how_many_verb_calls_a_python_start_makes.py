"""How many verb calls each way of starting python makes from the image, through the sketch of part 3's read provider.

    cd /home/user/vfs && WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<image file> \
      timeout 200 uv run --no-sync --with wasiverse==0.1.0 python <this file>

The provider is the `Sketch` of `a_read_provider_over_vfs_verbs_run_by_real_programs.py`, whose text is executed here
but for its last line. The environment is the one a line of a named caller starts with. It asserts nothing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

BESIDE = Path(__file__).with_name("a_read_provider_over_vfs_verbs_run_by_real_programs.py")
sketched: dict = {"__name__": "sketched"}
exec(compile(BESIDE.read_text().replace("\nasyncio.run(main())", ""), str(BESIDE), "exec"), sketched)
ANN, IMAGE, SYSTEM, Sketch = (sketched[name] for name in ("ANN", "IMAGE", "SYSTEM", "Sketch"))


class Named(Sketch):
    """The sketch, keeping each verb call with its path."""

    async def verb(self, name, *args, **given):
        self.told = [*getattr(self, "told", []), f"{name} {args[0]}"]
        return await super().verb(name, *args, **given)


async def main() -> None:
    fs = sketched["AsyncVirtualFileSystem"]()
    files = {
        "/s.py": "print(1)", "/work/s.py": "print(1)", "/work/one.py": "import helpers", "/work/helpers.py": "X = 1",
        "/work/two.py": "import helpers\nimport other", "/work/other.py": "Y = 1",
        "/work/pkgs.py": "import pkg.a", "/work/pkg/__init__.py": "", "/work/pkg/a.py": "Z = 1",
        "/work/none.py": "try: import nope\nexcept ImportError: pass", "/work/below/s.py": "print(1)",
        "/work/pd.py": "import pandas", "/work/proj/__main__.py": "print(1)", "/work/hidden.py": "print(1)",
    }
    for path, body in files.items():
        assert (await fs.write(path=path, content=body, parents=True, authority=SYSTEM)).success
    env = {"HOME": "/home/ann", "PATH": "/bin", "TMPDIR": "/tmp"}
    cases = (
        ("-c at /", ["-c", "print(1)"], "/"), ("-c in /work", ["-c", "print(1)"], "/work"),
        ("standard input in /work", [], "/work"),
        ("a script at /", ["/s.py"], "/"), ("a script in /work", ["s.py"], "/work"),
        ("a script in a folder below", ["below/s.py"], "/work"), ("a folder as the script", ["proj"], "/work"),
        ("-m helpers", ["-m", "helpers"], "/work"),
        ("-c 'import pandas'", ["-c", "import pandas"], "/work"), ("a script that imports pandas", ["pd.py"], "/work"),
        ("a script and one sibling", ["one.py"], "/work"), ("a script and two siblings", ["two.py"], "/work"),
        ("a script and a module of a package", ["pkgs.py"], "/work"),
        ("a script and a name nobody has", ["none.py"], "/work"), ("a script that is absent", ["absent.py"], "/work"),
    )
    for label, words, cwd in cases:
        provider = Named(fs, SYSTEM)
        done = await sketched["wasiverse"].run_async(
            "python3", words, mounts=[sketched["Mount"](provider, "/")], snapshot=IMAGE, local_imports=True,
            cwd=cwd, env=env, stdin=b"print(1)", max_memory_bytes=512 << 20,
        )
        told = getattr(provider, "told", [])
        print(f"{label}: exit {done.exit_code}, {len(told)} verb calls, {sum(done.files.calls.values())} file calls\n    {told}")
    await fs.close()


asyncio.run(main())
