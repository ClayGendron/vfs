"""How each program of wasiverse 0.1.0 takes a script started as Linux starts one from its `#!` line.

Run with the release alone, over a program store already filled:

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> PYTHON_IMAGE=<saved snapshot> \
      timeout 120 <a Python with wasiverse 0.1.0> <this file>

Each run is handed what Linux hands an interpreter: the rest of the `#!` line as one word where there is any, then
the script's full path, then the caller's words. A path provider at `/` keeps every call on a script. Python runs as a
fork of the saved image with `local_imports`, as part 9 runs it. It prints what it saw and asserts nothing.
"""

from __future__ import annotations

import asyncio
import errno
import os
from collections import Counter

from wasiverse import Mount, Snapshot, Stat, Wasiverse

BOM = "\ufeff"
FILES: dict[str, str] = {
    "/work/data.txt": "a\nb\nc\n",
    "/work/n.json": '{"a": 41}\n',
    "/work/helpers.py": "N = 42\n",
    "/work/s.py": "#!/usr/bin/env python3\nimport sys\nfrom helpers import N\nprint(sys.argv, N, sys.stdin.read())\n",
    "/work/noext": "#!/usr/bin/env python3\nimport sys\nprint(sys.argv)\n",
    "/work/bom.py": BOM + "#!/usr/bin/env python3\nprint('ran')\n",
    "/work/boom.py": "#!/usr/bin/env python3\n1 / 0\n",
    "/work/s.pl": '#!/usr/bin/perl -w\nprint "$0 @ARGV\\n"; my $u; print "u=" . $u . "\\n"; print <STDIN>;\n',
    "/work/bom.pl": BOM + '#!/usr/bin/perl\nprint "ran\\n";\n',
    "/work/s.awk": '#!/usr/bin/awk -f\n{ n++ } END { print n, FILENAME, ARGC }\n',
    "/work/args.awk": '#!/usr/bin/awk -f\nBEGIN { for (i = 0; i < ARGC; i++) print i, ARGV[i]; exit 3 }\n',
    "/work/bom.awk": BOM + '#!/usr/bin/awk -f\nBEGIN { print "ran" }\n',
    "/work/s.jq": "#!/usr/bin/jq -f\n.a + 1\n",
    "/work/s.sed": "#!/usr/bin/sed -f\ns/a/X/\n",
    "/work/s.mjs": '#!/usr/bin/env node\nimport fs from "node:fs";\nconsole.log(process.argv, fs.readFileSync(0, "utf8"));\n',
    "/work/esm.js": '#!/usr/bin/env node\nimport fs from "node:fs";\nconsole.log(process.argv);\n',
    "/work/plain": "#!/usr/bin/env node\nconsole.log(process.argv);\n",
    "/work/common.js": '#!/usr/bin/env node\nconst fs = require("fs");\nconsole.log(process.argv);\n',
    "/work/common_no_line.js": 'const fs = require("fs");\nconsole.log(process.argv);\n',
    "/work/types.ts": "#!/usr/bin/env bun\nconst n: number = 42;\nconsole.log(n, process.argv);\n",
    "/work/bom.mjs": BOM + "#!/usr/bin/env node\nconsole.log('ran');\n",
    "/work/s.sql": "#!/usr/bin/sqlite3 -init\nselect 42;\n",
    "/work/s.rev": "#!/usr/bin/rev\nabc\n",
    "/work/s.rg": "#!/usr/bin/rg -f\nb\n",
}


class Files:
    """A path provider over FILES that keeps every call made on a path."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def stat(self, path: str) -> Stat:
        self.calls.append(("stat", path))
        if path in FILES:
            return Stat("file", len(FILES[path].encode()))
        if path in ("/", "/work"):
            return Stat("dir")
        raise FileNotFoundError(errno.ENOENT, "No such file", path)

    def list(self, path: str) -> list[tuple[str, str]]:
        self.calls.append(("list", path))
        return [(p.rsplit("/", 1)[1], "file") for p in sorted(FILES)] if path == "/work" else [("work", "dir")]

    def read(self, path: str) -> bytes:
        self.calls.append(("read", path))
        if path not in FILES:
            raise FileNotFoundError(errno.ENOENT, "No such file", path)
        return FILES[path].encode()


CASES: list[tuple[str, str, list[str], bytes | None]] = [
    ("perl", "s.pl", ["-w", "/work/s.pl", "x y", "-z"], b"in\n"),
    ("perl", "s.pl, the option not handed", ["/work/s.pl"], None),
    ("perl", "a mark before the line", ["/work/bom.pl"], None),
    ("perl", "two options in one word", ["-w -l", "/work/s.pl"], None),
    ("perl", "-T in one word", ["-T", "/work/s.pl"], None),
    ("awk", "s.awk over a named file", ["-f", "/work/s.awk", "data.txt"], None),
    ("awk", "s.awk over input", ["-f", "/work/s.awk"], b"1\n2\n"),
    ("awk", "its words", ["-f", "/work/args.awk", "x y", "-z", "a=b"], None),
    ("awk", "the line with no -f", ["/work/s.awk", "data.txt"], None),
    ("awk", "a mark before the line", ["-f", "/work/bom.awk"], None),
    ("jq", "s.jq over input", ["-f", "/work/s.jq"], b'{"a": 41}'),
    ("jq", "s.jq over a named file", ["-f", "/work/s.jq", "n.json"], None),
    ("jq", "the line with no -f", ["/work/s.jq", "n.json"], None),
    ("sed", "s.sed over input", ["-f", "/work/s.sed"], b"abc\n"),
    ("node", "s.mjs", ["/work/s.mjs", "x y", "--inspect"], b"in"),
    ("node", "esm.js, import and a .js name", ["/work/esm.js", "x"], None),
    ("node", "a name with no extension, no import or require", ["/work/plain", "x"], None),
    ("node", "CommonJS with the line", ["/work/common.js", "x"], None),
    ("node", "CommonJS without it", ["/work/common_no_line.js", "x"], None),
    ("node", "a mark before the line", ["/work/bom.mjs"], None),
    ("bun", "types.ts", ["/work/types.ts", "x"], None),
    ("sqlite3", "-init", ["-init", "/work/s.sql"], b""),
    ("rev", "reads the script as its input", ["/work/s.rev"], None),
    ("rg", "-f", ["-f", "/work/s.rg", "/work/data.txt"], None),
    ("python3", "s.py", ["/work/s.py", "x y", "-z"], b"in"),
    ("python3", "a name with no extension, -u", ["-u", "/work/noext", "x"], None),
    ("python3", "two options in one word", ["-u -B", "/work/noext"], None),
    ("python3", "-Es, joined", ["-Es", "/work/noext"], None),
    ("python3", "a mark before the line", ["/work/bom.py"], None),
    ("python3", "a traceback", ["/work/boom.py"], None),
    ("python3", "a script that is not there", ["/work/gone.py"], None),
]


async def main() -> None:
    wasi = Wasiverse()
    image = Snapshot.load(os.environ["PYTHON_IMAGE"])
    for word, label, words, stdin in CASES:
        files = Files()
        more = {"snapshot": image, "local_imports": True} if word == "python3" else {}
        done = await wasi.run_async(
            word,
            words,
            mounts=[Mount(files, "/")],
            cwd="/work",
            stdin=stdin,
            max_fuel=20_000_000_000,
            max_memory_bytes=512 << 20,
            **more,
        )
        script = next((w for w in words if w.startswith("/work/")), "")
        print(f"{word}, {label}: {words}")
        print(f"    exit {done.exit_code} {done.stdout.decode(errors='replace')[:300]!r}")
        if done.stderr:
            print(f"    standard error {done.stderr.decode(errors='replace').strip()[-260:]!r}")
        print(f"    calls on the script {dict(Counter(kind for kind, path in files.calls if path == script))}")


asyncio.run(main())
