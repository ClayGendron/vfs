"""Probe E: which files does a .gitignore leave out, by four readers of the same tree?

Run: uv run --with pathspec python e_gitignore_parity.py <scratch-dir>

The readers: git itself (the reference), ripgrep's binary (the `ignore`
crate), the Python package pathspec, and a sketch that turns each
.gitignore line into a pattern of vfs's own glob language and judges it
with vfs's native glob program. The sketch is an experiment, not the
code a build would ship. Output: the files each reader keeps, and where
each differs from git.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pathspec

from vfs.native import glob_set
from vfs.pattern_matching import compile_glob
from vfs.pattern_matching.glob import _canonical, _program

ROOT_IGNORE = """\
# a comment
*.log
!keep.log
build/
/dist
docs/*.tmp
**/cache
logs/**/debug.txt
a**b.txt
*.py[co]
\\#hash
\\!bang
foo/**
{brace}.txt
[!a]x.dat
[^b]y.dat
temp?
node_modules
!node_modules/keep/
sub/*
!sub/keep.txt
trail.txt
lit\\*star
[[:digit:]]digit.txt
Upper.TXT
vendor/**/gen
!vendor/x/gen
**/deep/**/leaf.bin
/rooted/*.cfg
"""

NESTED_IGNORE = """\
*.md
!README.md
/only-here.txt
inner/
!*.log
"""

FILES = [
    "a.log", "keep.log", "x/y/z.log", "x/keep.log",
    "build/out.o", "src/build/out.o", "src/build.txt", "build.txt",
    "dist/pkg.tar", "src/dist/pkg.tar",
    "docs/a.tmp", "docs/sub/a.tmp", "other/docs/a.tmp",
    "cache/c1", "p/q/cache/c2", "p/cachex/c3",
    "logs/debug.txt", "logs/a/debug.txt", "logs/a/b/debug.txt", "x/logs/debug.txt",
    "ab.txt", "aXXb.txt", "a/b.txt",
    "m.pyc", "m.pyo", "m.py",
    "#hash", "!bang",
    "foo/one", "foo/two/three", "x/foo/four",
    "{brace}.txt", "brace.txt",
    "bx.dat", "ax.dat", "ay.dat", "by.dat",
    "temp1", "temp", "temp12",
    "node_modules/keep/k.js", "node_modules/m/i.js", "w/node_modules/n.js",
    "sub/keep.txt", "sub/drop.txt", "sub/d/keep.txt",
    "trail.txt", "lit*star", "litXstar",
    "1digit.txt", "xdigit.txt",
    "Upper.TXT", "upper.txt",
    "vendor/x/gen/g1", "vendor/y/z/gen/g2", "vendor/gen/g3",
    "u/deep/v/leaf.bin", "deep/leaf.bin", "u/deep/leaf.bin",
    "rooted/a.cfg", "x/rooted/a.cfg", "rooted/s/a.cfg",
    "sub2/notes.md", "sub2/README.md", "sub2/only-here.txt", "sub2/x/only-here.txt",
    "sub2/inner/i.txt", "sub2/x/inner/i.txt", "sub2/run.log", "sub2/x/run.log", "sub2/keep.log",
    "plain.txt", "x/plain.txt",
]

POSIX_CLASSES = {
    "alpha": "a-zA-Z", "digit": "0-9", "alnum": "a-zA-Z0-9", "upper": "A-Z", "lower": "a-z",
    "space": " \t", "punct": "!-/:-@[-`{-~", "xdigit": "0-9a-fA-F",
}


def make_tree(root: Path) -> None:
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    for name in FILES:
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("x\n")
    (root / ".gitignore").write_text(ROOT_IGNORE)
    (root / "sub2" / ".gitignore").write_text(NESTED_IGNORE)
    subprocess.run(["git", "init", "-q", str(root)], check=True)


def by_git(root: Path) -> set[str]:
    out = subprocess.run(
        ["git", "-c", "core.quotepath=off", "-C", str(root), "ls-files", "--others", "--exclude-standard", "-z"],
        check=True, capture_output=True,
    ).stdout
    return {name for name in out.decode().split("\0") if name}


def by_ripgrep(root: Path) -> set[str]:
    out = subprocess.run(
        ["rg", "--files", "--hidden", "--no-ignore-global", "--no-ignore-parent", "--no-require-git", "-g", "!.git", "-0"],
        check=True, capture_output=True, cwd=root,
    ).stdout
    return {name.removeprefix("./") for name in out.decode().split("\0") if name}


class Rule:
    def __init__(self, line: str) -> None:
        self.negated = self.dir_only = False
        self.ok = True
        text = line.rstrip("\n")
        while text.endswith(" ") and not text.endswith("\\ "):
            text = text[:-1]
        if not text or text.startswith("#"):
            self.ok = False
            return
        if text.startswith("!"):
            self.negated, text = True, text[1:]
        if text.endswith("/"):
            self.dir_only, text = True, text[:-1]
        anchored = "/" in text
        text = text.removeprefix("/")
        self.by_path = anchored
        self.pattern = ("/" if anchored else "") + self._translate(text)
        self.program = compile_glob(self.pattern)

    @staticmethod
    def _translate(text: str) -> str:
        """A gitignore line's pattern text as vfs glob text: escapes become one-member classes."""
        out: list[str] = []
        index = 0
        while index < len(text):
            char = text[index]
            if char == "\\" and index + 1 < len(text):
                escaped = text[index + 1]
                out.append(f"[{escaped}]" if escaped in "*?[]{}" else escaped)
                index += 2
            elif char in "{}":
                out.append(f"[{char}]")
                index += 1
            elif char == "[":
                end = text.find("]", index + 2)
                if end == -1:
                    out.append("[[]")
                    index += 1
                    continue
                body = text[index + 1 : end]
                while "[:" in body and ":]" not in body:  # a POSIX class closes with ":]]"
                    end = text.find("]", end + 1)
                    body = text[index + 1 : end]
                for name, ranges in POSIX_CLASSES.items():
                    body = body.replace(f"[:{name}:]", ranges)
                if body.startswith("^"):
                    body = "!" + body[1:]
                out.append(f"[{body}]")
                index = end + 1
            else:
                out.append(char)
                index += 1
        joined = "".join(out)
        # '**' that is not a whole component reads as '*'.
        parts = [part if part == "**" else part.replace("**", "*") for part in joined.split("/")]
        return "/".join(parts)

    def matches(self, relative: str, name: str, is_dir: bool) -> bool:
        if self.dir_only and not is_dir:
            return False
        return self.program.is_match("/" + relative if self.by_path else name)


def by_sketch(root: Path) -> set[str]:
    kept: set[str] = set()

    def walk(directory: Path, stack: list[tuple[str, list[Rule]]]) -> None:
        ignore_file = directory / ".gitignore"
        here = stack
        if ignore_file.is_file():
            base = directory.relative_to(root).as_posix()
            base = "" if base == "." else base + "/"
            rules = [rule for rule in map(Rule, ignore_file.read_text().splitlines()) if rule.ok]
            here = [*stack, (base, rules)]
        for entry in sorted(os.scandir(directory), key=lambda e: e.name):
            if entry.name == ".git":
                continue
            relative = Path(entry.path).relative_to(root).as_posix()
            is_dir = entry.is_dir(follow_symlinks=False)
            verdict = None
            for base, rules in reversed(here):  # the deepest file first; within a file the last line wins
                for rule in reversed(rules):
                    if rule.matches(relative[len(base):], entry.name, is_dir):
                        verdict = not rule.negated
                        break
                if verdict is not None:
                    break
            if verdict:
                continue
            if is_dir:
                walk(Path(entry.path), here)
            else:
                kept.add(relative)

    walk(root, [])
    return kept


def by_pathspec(root: Path) -> set[str]:
    kept: set[str] = set()

    def walk(directory: Path, stack: list[tuple[str, pathspec.GitIgnoreSpec]]) -> None:
        ignore_file = directory / ".gitignore"
        here = stack
        if ignore_file.is_file():
            base = directory.relative_to(root).as_posix()
            base = "" if base == "." else base + "/"
            here = [*stack, (base, pathspec.GitIgnoreSpec.from_lines(ignore_file.read_text().splitlines()))]
        for entry in sorted(os.scandir(directory), key=lambda e: e.name):
            if entry.name == ".git":
                continue
            relative = Path(entry.path).relative_to(root).as_posix()
            is_dir = entry.is_dir(follow_symlinks=False)
            verdict = None
            for base, spec in reversed(here):
                result = spec.check_file(relative[len(base):] + ("/" if is_dir else ""))
                if result.include is not None:
                    verdict = result.include
                    break
            if verdict:
                continue
            if is_dir:
                walk(Path(entry.path), here)
            else:
                kept.add(relative)

    walk(root, [])
    return kept


def main(scratch: Path) -> None:
    root = scratch / "parity"
    make_tree(root)
    git = by_git(root)
    readers = {"ripgrep": by_ripgrep(root), "pathspec": by_pathspec(root), "vfs-glob sketch": by_sketch(root)}
    print("git", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip())
    print("ripgrep", subprocess.run(["rg", "--version"], capture_output=True, text=True).stdout.splitlines()[0])
    print("pathspec", pathspec.__version__)
    print("files in the tree", len(FILES) + 2, "kept by git", len(git))
    print("git keeps:", sorted(git))
    for name, kept in readers.items():
        print(f"{name}: keeps {len(kept)}; keeps what git drops {sorted(kept - git)}; drops what git keeps {sorted(git - kept)}")

    # How long one reader takes to judge 100,000 paths against the 28 root rules, one path at a time.
    rules = [rule for rule in map(Rule, ROOT_IGNORE.splitlines()) if rule.ok]
    spec = pathspec.GitIgnoreSpec.from_lines(ROOT_IGNORE.splitlines())
    paths = [f"d{index % 97}/e{index % 13}/file{index}.txt" for index in range(100_000)]
    began = time.perf_counter()
    for path in paths:
        name = path.rsplit("/", 1)[-1]
        any(rule.matches(path, name, False) for rule in reversed(rules))
    sketch_seconds = time.perf_counter() - began
    began = time.perf_counter()
    for path in paths:
        spec.match_file(path)
    pathspec_seconds = time.perf_counter() - began
    print(f"100,000 paths against {len(rules)} rules: sketch one program a rule {sketch_seconds:.2f}s, pathspec {pathspec_seconds:.2f}s")

    # The same judgement as one native set: one group a rule, every row judged in one call off the GIL.
    file_rules = [rule for rule in rules if not rule.dir_only]
    programs = [(_program(_canonical(rule.pattern), recursive=True), rule.by_path) for rule in file_rules]
    began = time.perf_counter()
    judge = glob_set(programs, [[index] for index in range(len(programs))], budget=None)
    rows = [("/" + path, path.rsplit("/", 1)[-1]) for path in paths]
    built = time.perf_counter()
    verdicts, completed = judge.judge(rows, budget=None)
    set_seconds = time.perf_counter() - built
    agree = all(
        bool(word) == any(rule.matches(path, row[1], False) for rule in file_rules)
        for path, row, word in zip(paths[:5000], rows[:5000], verdicts[:5000], strict=True)
    )
    print(f"one native set of {len(programs)} groups over 100,000 rows: build and rows {built - began:.2f}s, "
          f"judge {set_seconds:.3f}s, completed {completed}, agrees with the loop on the first 5,000 {agree}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
