"""Every abort, overflow, memory and stall body found so far, one at a time through one worker, an ordinary body after each.

``hostile_set.py LIBRARY [NAME..]``. The host asserts the culprit, the next body's rows and the count of starts.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "01")]

from hostile import PROSE, body, python_stairs, ruby_heredoc  # noqa: E402
from pool import BOOTSTRAP, HEAP, READS, STACK, Fault, GrammarPool, interpreter, request, spans  # noqa: E402

KB, MB = 1 << 10, 1 << 20
SCALE = {
    "ocaml": b"let x = 1\n" + b"(*" * MB,
    "fsharp": b"let x = 1\n" + b"(*" * MB,
    "elm": b"x = 1\n" + b"{-" * MB,
    "perl-1": b"$x = qq(" + b"(" * 2 * MB,
    "perl-2": b"x = q" + b"(" * 2 * MB,
    "svelte": b"{#if " + b"`${" * (2 * MB // 3),
}
SMALL = {
    "ocaml": SCALE["ocaml"][:60_000],
    "fsharp": SCALE["fsharp"][:2_000_000],
    "elm": SCALE["elm"][:300_000],
    "perl-1": SCALE["perl-1"][:120_000],
    "perl-2": SCALE["perl-2"][:120_000],
    "svelte": SCALE["svelte"][:300_000],
}


def run(unit: str, size: int) -> bytes:
    return (unit * (size // len(unit) + 1)).encode()[:size]


SET: dict[str, tuple[str, str, bytes]] = {
    "yaml, 254 levels": ("c", "yaml", b"- " * 254 + b"a"),
    "yaml, 1100 levels": ("c", "yaml", b"- " * 1100),
    "python, 511 blocks and a string": ("c", "python", python_stairs()),
    "python, the same, for its imports": ("i", "python", python_stairs()),
    "ruby, a word of 1019 letters": ("c", "ruby", ruby_heredoc()),
    "ruby, a word of 300 letters": ("c", "ruby", ruby_heredoc(300)),
    **{f"{{a: as {g}, {n}": ("c", g, run("{a:", n)) for g in ("javascript", "typescript", "tsx") for n in (65_700, 400_000)},
    **{f"{u} as {g}, {n}": ("c", g, run(u, n)) for g, u in (("go", "{["), ("java", "([{"), ("zig", "a?(")) for n in (120_000, 400_000)},
    **{f"scanner of {g}, {len(b)}": ("c", g.split("-")[0], b) for g, b in SMALL.items()},
    **{f"scanner of {g}, {len(b)}": ("c", g.split("-")[0], b) for g, b in SCALE.items() if g != "fsharp"},
    **{f"a< as {g}, 32 KB": ("c", g, run("a<", 32 * KB)) for g in ("java", "csharp", "groovy")},
    "a< as java after 98 KB of comment": ("c", "java", b"/*" + b"x " * 49 * KB + b"*/" + run("a<", 32 * KB)),
    "( as elm, 2 MB": ("c", "elm", run("(", 2 * MB)),
    "a< as kotlin, 2 MB": ("c", "kotlin", run("a<", 2 * MB)),
    "a< as swift, 256 KB": ("c", "swift", run("a<", 256_000)),
    "prose as lua, 255 KB": ("c", "lua", (PROSE * (255_000 // len(PROSE))).encode()),
    "<div> as html, 250 KB": ("c", "html", b"<div>" * 50_000),
    "a< as rst, 16 KB": ("c", "rst", run("a<", 16 * KB)),
    "a< as rst, 2 MB": ("c", "rst", run("a<", 2 * MB)),
    "an open quote as rust, 2 MB": ("c", "rust", body("quote", 2 * MB)),
    "a< as elm, 2 MB": ("c", "elm", run("a<", 2 * MB)),
    "<div> as swift, 2 MB": ("c", "swift", run("<div>", 2 * MB)),
    "minified as xml, 2 MB": ("c", "xml", body("minified", 2 * MB)),
    "one-letter paragraphs, for their references": ("r", "markdown", run("a\n\n", 256_000)),
}
ORDINARY = (HERE / "pool.py").read_bytes()

if __name__ == "__main__":
    library, *names = sys.argv[1:]
    limits = (STACK, HEAP, READS)
    command = ["prlimit", f"--as={4 << 30}", interpreter(), "-I", "-S", "-c", BOOTSTRAP, library, *map(str, limits)]
    with GrammarPool(library, width=1, command=command) as pool:
        plain = pool.ask([request("c", 2048, "python", ORDINARY)])[0]
        assert spans(plain, len(ORDINARY)), plain
        ended = 0
        for name, (op, grammar, text) in SET.items():
            if names and not any(part in name for part in names):
                continue
            at = time.perf_counter()
            hostile, after = pool.ask([request(op, 2048, grammar, text), request("c", 2048, "python", ORDINARY)])
            took = time.perf_counter() - at
            why = hostile.why if isinstance(hostile, Fault) else "rows"
            ended += why in {"died", "memory", "deadline"}
            assert after == plain, (name, after)
            assert pool.counts["started"] == 1 + ended, (name, pool.counts, ended)
            print(f"| {name} | {len(text)} | {why} | {getattr(hostile, 'status', '')} | {took:.2f} |", flush=True)
        print(dict(pool.counts), "ended", ended)
