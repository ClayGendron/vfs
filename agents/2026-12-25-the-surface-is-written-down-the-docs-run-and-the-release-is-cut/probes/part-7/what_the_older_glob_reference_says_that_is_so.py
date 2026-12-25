"""Which statements of ``docs/reference/glob-patterns.md`` hold on the public ``glob`` of an in-memory file system?

Each row is a pattern, a path, and whether the page says the pattern matches it.
Run from the repository root: ``timeout 120 uv run python <this file>``.
"""

from __future__ import annotations

from vfs import Entry, VirtualFileSystem

MATCHES: list[tuple[str, str, bool]] = [
    ("/READ*", "/README", True), ("*.PY", "/a.py", False),
    ("/src/*", "/src/a", True), ("/src/*", "/src/.env", True), ("/src/*", "/src/a/b", False),
    ("/src/a*", "/src/a", True), ("/src/*.py", "/src/.py", True),
    ("a?c", "/abc", True), ("a?c", "/ac", False), ("a?c", "/abbc", False), ("?env", "/.env", True),
    ("/v[0-9]", "/v3", True), ("/v[0-9]", "/vX", False), ("/v[a-cx]", "/vb", True), ("/v[!0-9]", "/vX", True),
    ("/v[^0-9]", "/vX", True), ("/v[^0-9]", "/v3", False), ("/f[]]", "/f]", True), ("[[]", "/[", True), ("/a[x", "/a[x", True),
    ("**/x.py", "/x.py", True), ("**/x.py", "/a/b/x.py", True), ("/a/**/b", "/a/b", True), ("/a/**/b", "/a/x/y/b", True),
    ("/src/**", "/src/.hidden/x", True), ("/a/**/**/b", "/a/x/b", True),
    ("*.{ts,tsx}", "/a.tsx", True), ("{src,docs}/**/*.md", "/docs/a.md", True), ("x{a,}", "/x", True), ("{a}", "/a", True),
    ("{src/a,b}", "/deep/b", True), ("src/*.py", "/x/src/a.py", False), ("*/x.py", "/x.py", False), ("*/x.py", "/a/x.py", True),
    ("*.py", "/deep/a.py.txt", False), ("/f[*]", "/f*", True), ("/f[*]", "/fx", False), ("/f[?]", "/f?", True),
    ("/f[[]", "/f[", True), ("/[{]a,b[}].txt", "/{a,b}.txt", True), ("/a!b", "/a!b", True), ("/a\\*.py", "/a\\x.py", True),
]
REFUSED = ["a**b", "***", "**a", "a**", "/data/", "//x", "x//y", "/", "", "{a,b", "a}b", "x{}y", "{a,{b,c}}", "x/{a,}"]


def one(path: str) -> VirtualFileSystem:
    fs = VirtualFileSystem()
    made = fs.write([Entry(path=path, content="x")], parents=True)
    assert made.success, (path, str(made))
    return fs


def main() -> None:
    wrong = 0
    for pattern, path, said in MATCHES:
        found = one(path).glob(pattern)
        got = path in {str(row.path) for row in found.rows}
        if got is not said:
            wrong += 1
            print(f"- FALSE: `{pattern}` on `{path}`: the page says {said}, glob answers {got} {found.errors}")
    print(f"- matches the page states: {len(MATCHES)}; that do not hold: {wrong}")

    fs = one("/a.py")
    for pattern in REFUSED:
        answer = fs.glob(pattern)
        print(f"- `{pattern}`: success={answer.success} {answer.errors[0].kind if answer.errors else ''}")
    wide = "{" + ",".join(f"a{n}" for n in range(65)) + "}"
    edge = "{" + ",".join(f"a{n}" for n in range(64)) + "}"
    print(f"- 64 arms: success={fs.glob(edge).success}; 65 arms: success={fs.glob(wide).success}")

    print(f"- `*.PY` with case_mode='insensitive': {[str(r.path) for r in fs.glob('*.PY', case_mode='insensitive').rows]}")
    root = {str(row.path) for row in fs.glob("**").rows}
    print(f"- bare `**` holds the root itself: {'/' in root}")
    ext = VirtualFileSystem()
    ext.write([Entry(path=p, content="x") for p in ("/a.py", "/b.txt", "/c.rs", "/noext")])
    files = lambda **given: [str(r.path) for r in ext.glob("*", kind="file", paths=None, **given).rows]  # noqa: E731
    own = {"/a.py", "/b.txt", "/c.rs", "/noext"}
    for given in ({"ext": ("py", ".TXT")}, {"ext": ("",)}, {"ext_not": (".TXT",)}, {"ext_not": ("",)}):
        print(f"- {given}: {[p for p in files(**given) if p in own]}")


if __name__ == "__main__":
    main()
