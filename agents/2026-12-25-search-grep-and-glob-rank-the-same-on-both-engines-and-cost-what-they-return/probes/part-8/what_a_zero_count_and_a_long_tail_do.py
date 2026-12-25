"""What the shell's reader makes of a count of zero, and today's plan of a pattern with a very long tail. States and counts only."""

from __future__ import annotations

from vfs.native import extension
from vfs.shell import patterns

ZEROS = "0" * 5000
BODIES = (
    ("0", "0"),
    ("0,0", "0,0"),
    (",0", ",0"),
    ("1,0", "1,0"),
    ("0,", "0,"),
    (",", ","),
    ("0002", "0002"),
    ("5,000 zeros", ZEROS),
    ("0 and 5,000 zeros", "0," + ZEROS),
    ("1 and 5,000 zeros", "1," + ZEROS),
)
real = patterns._Reader._interval


def stripped(empty: str):
    """The reader with leading zeros stripped from each count; ``empty`` stands for a count that was all zeros."""

    def interval(self: patterns._Reader, opening: int, close: str) -> str:
        start = self.index + opening
        end = self.text.find(close, start)
        if end >= 0:
            counts = [(c.lstrip("0") or empty) if c else c for c in self.text[start:end].split(",")]
            if any(len(c) > len(str(patterns.REPEAT_CEILING)) for c in counts):
                raise patterns._NotServedError
            self.text = self.text[:start] + ",".join(counts) + self.text[end:]
        return real(self, opening, close)

    return interval


def read(body: str, dialect: str) -> str:
    pattern = "a{" + body + "}" if dialect == "extended" else "a\\{" + body + "\\}"
    try:
        answer = patterns.verb_regex(pattern, dialect)
    except ValueError:
        return "RAISES ValueError"
    return "None" if answer is None else f"`{answer.regex}`"


print("## A count of zero in the shell's reader\n")
print("| Count | Dialect | Today | Zeros stripped to nothing | A count of zeros kept as 0 |")
print("|---|---|---|---|---|")
for name, body in BODIES:
    for dialect in ("extended", "basic"):
        row = []
        for reader in (real, stripped(""), stripped("0")):
            patterns._Reader._interval = reader
            row.append(read(body, dialect))
        print(f"| {name} | {dialect} | {' | '.join(row)} |")
patterns._Reader._interval = real

print("\n## A word at the front of a long tail\n")
for count in (100, 10_000):
    plan = extension().ContentMatcher("[0-7][0-7](needle" + "a." * count + ")", False).gram_plan()
    print(f"- `[0-7][0-7](needle`, `a.` {count} times, `)`: {None if plan is None else len(plan)} branches")

print("\n## An alternation whose first arm is long\n")
for count in (100, 9_000):
    plan = extension().ContentMatcher("alpha[0-7]([0-7][0-7]" + "x+y+" * count + ")|gamma", False).gram_plan()
    print(f"- `alpha[0-7]([0-7][0-7]`, `x+y+` {count} times, `)|gamma`: {None if plan is None else len(plan)} branches")
