"""The hostile bodies, as pure functions of a kind and a size in bytes. No file is written by this module."""

from __future__ import annotations

import random

PROSE = (
    "The quarterly review found that it's not the ledger that drifts, but the people who read it. "
    'Nobody (least of all the auditors) had asked why; "we never do", said one. A copy was sent on Friday.\n'
)
MINIFIED = (
    'function a(b,c){return b?c[0]:{"k":[1,2,3],d:function(e){for(var i=0;i<9;i++){e+=i}return e}}}var f=a(1,[2]);'
)

RUNS = {
    "dash": "- ",
    "div": "<div>",
    "a-less": "a<",
    "paren": "(",
    "bracket": "[",
    "brace": "{",
    "prose": PROSE,
    "minified": MINIFIED,
}
KINDS = (*RUNS, "quote", "nested", "random")
SIZES = {"2k": 2_048, "32k": 32_768, "256k": 256_000}


def body(kind: str, size: int) -> bytes:
    """The hostile body of *kind*, at most *size* bytes."""
    if kind == "quote":
        return ('x = "' + "a b " * (size // 4)).encode()[:size]
    if kind == "nested":
        levels = size // 6
        return ("([{" * levels + "}])" * levels).encode()
    if kind == "random":
        rng = random.Random(20261224)
        pool = (
            [chr(c) for c in (*range(32, 127), 10, 9)] * 3 + [chr(c) for c in range(0xA1, 0x250)] + list("日本語→≠😀")
        )
        text = "".join(rng.choice(pool) for _ in range(size)).encode()[:size]
        return text.decode("utf-8", "ignore").encode()
    run = RUNS[kind]
    return (run * (size // len(run) + 1)).encode()[:size]


def python_stairs(levels: int = 511) -> bytes:
    """Nested blocks one space deeper each, with a string inside the last: an odd serialized length past the buffer."""
    lines = [" " * n + "if x:\n" for n in range(levels)]
    return ("".join(lines) + " " * levels + 'y = "a"\n').encode()


def ruby_heredoc(letters: int = 1019) -> bytes:
    """One heredoc whose identifier fills the serialize buffer past its last checked byte."""
    word = "A" * letters
    return f"x = <<{word}\nhello\n{word}\n{'y = 1' + chr(10)}".encode() * 2


TARGETED = {
    "yaml-dash": ("yaml", b"- " * 1100),
    "python-stairs": ("python", python_stairs()),
    "ruby-heredoc": ("ruby", ruby_heredoc()),
}
REPORTED = {
    "prose.lua": ("lua", (PROSE * (255_000 // len(PROSE))).encode()),
    "div.html": ("html", b"<div>" * 50_000),
    "a-less.rst": ("rst", b"a<" * 8_192),
    "a-less.cs": ("csharp", b"a<" * 16_384),
    "a-less.java": ("java", b"a<" * 16_384),
}
