"""W1: every serve line, ordinary and odd, on the tree before (argv[1]) and after (argv[2]), with the MCP extra and without.

Without the extra is simulated by `sys.modules[name] = None` for mcp, mcp_types, jwt, starlette and uvicorn before vfs is
imported, so `import mcp` raises ImportError, as on a core install. With the extra, `vfs.mcp.command.serve` is replaced by
a recorder, so a well-formed line opens the store and records its transport instead of serving.
Run from the worktree: uv run --no-sync python <this file> <before tree> <after tree>
"""
import json
import os
import subprocess
import sys
import tempfile

CHILD = r'''
import io, json, os, sys
mode, scratch = sys.argv[1], sys.argv[3]
cases = json.load(open(sys.argv[2]))
for key in [k for k in os.environ if k.startswith("VFS_")]:
    del os.environ[key]
if mode == "core":
    for name in ("mcp", "mcp_types", "jwt", "starlette", "uvicorn"):
        sys.modules[name] = None
import vfs.command_line
served = []
if mode == "extra":
    import vfs.mcp.command as command
    async def _recorder(fs, *, transport):
        served.append(repr(transport))
    command.serve = _recorder
from vfs.cli import _run
opened = []
real = vfs.command_line.kernel_from_url
vfs.command_line.kernel_from_url = lambda *a, **k: opened.append(1) or real(*a, **k)
db = os.path.join(scratch, "x.db")
out_all = {}
for name, argv in cases.items():
    argv = [a.replace("@DB@", db) for a in argv]
    before_open, before_served = len(opened), len(served)
    out, err = io.StringIO(), io.StringIO()
    try:
        code = _run(argv, stdout=out, stderr=err, stdin=io.StringIO(""))
    except BaseException as exc:
        code = f"RAISED {type(exc).__name__}: {exc}"
    touched = os.path.exists(db)
    if touched:
        os.remove(db)
    loaded = sorted(m for m in sys.modules if m.startswith("vfs.mcp") and sys.modules[m] is not None)
    out_all[name] = [code, out.getvalue().replace(db, "@DB@"), err.getvalue().replace(db, "@DB@"), len(opened) - before_open, touched,
                     [s.replace(db, "@DB@") for s in served[before_served:]], bool(loaded)]
print(json.dumps(out_all))
'''

U = "sqlite+aiosqlite:///@DB@"
H = ["serve", "--url", U, "--transport", "http", "--issuer", "i", "--audience", "a"]
CASES = {
    "help": ["serve", "--help"],
    "help-short": ["serve", "-h"],
    "help-after-bogus": ["serve", "--bogus", "--help"],
    "help-before-bogus": ["serve", "--help", "--bogus"],
    "help-after-bad-transport": ["serve", "--transport", "nope", "--help"],
    "top-help": ["--help"],
    "version-after-serve": ["serve", "--version"],
    "bare": ["serve"],
    "bogus": ["serve", "--bogus"],
    "as-system": ["serve", "--url", U, "--as", "system"],
    "as-system-no-url": ["serve", "--as", "system"],
    "as-system-padded": ["serve", "--url", U, "--as", " system "],
    "repeated-url-and-as": ["serve", "--url", "sqlite+aiosqlite:///:memory:", "--url", U, "--as", "bob", "--as", "alice"],
    "repeated-transport": ["serve", "--url", U, "--transport", "http", "--transport", "stdio", "--as", "alice"],
    "empty-url": ["serve", "--url", "", "--as", "alice"],
    "blank-url": ["serve", "--url", "   ", "--as", "alice"],
    "empty-as": ["serve", "--url", U, "--as", ""],
    "empty-actor": ["serve", "--url", U, "--as", "alice", "--actor", ""],
    "missing-value": ["serve", "--url"],
    "dashdash-first": ["serve", "--", "--url", U],
    "dashdash-last": ["serve", "--url", U, "--as", "alice", "--"],
    "dashdash-middle": ["serve", "--url", U, "--", "--as", "alice"],
    "positional-first": ["serve", "extra", "--url", U, "--as", "alice"],
    "positional-last": ["serve", "--url", U, "--as", "alice", "extra"],
    "abbrev-url": ["serve", "--ur", U, "--as", "alice"],
    "abbrev-transport": ["serve", "--url", U, "--trans", "stdio", "--as", "alice"],
    "abbrev-ambiguous-a": ["serve", "--url", U, "--a", "alice"],
    "abbrev-ambiguous-allow": ["serve", "--url", U, "--as", "alice", "--allow"],
    "abbrev-allow-o": ["serve", "--url", U, "--as", "alice", "--allow-o"],
    "equals-form": ["serve", f"--url={U}", "--as=alice", "--tools=verbs"],
    "unicode-as": ["serve", "--url", U, "--as", "ålice"],
    "zero-width-as": ["serve", "--url", U, "--as", "al​ice"],
    "nul-actor": ["serve", "--url", U, "--as", "alice", "--actor", "bad\x00"],
    "unicode-tools": ["serve", "--url", U, "--as", "alice", "--tools", "rëad"],
    "long-as": ["serve", "--url", U, "--as", "a" * 100000],
    "long-tools": ["serve", "--url", U, "--as", "alice", "--tools", ",".join(["read"] * 20000)],
    "tools-trailing-comma": ["serve", "--url", U, "--as", "alice", "--tools", "read,"],
    "tools-cli-verbs": ["serve", "--url", U, "--as", "alice", "--tools", "cli,verbs"],
    "stdio-well-formed": ["serve", "--url", U, "--as", "alice", "--actor", "svc", "--tools", "verbs", "--allow-open"],
    "stdio-anon": ["serve", "--url", U, "--as", "anon"],
    "http-port-65536": [*H, "--public-key", "/no.pem", "--port", "65536"],
    "http-port-neg": [*H, "--public-key", "/no.pem", "--port", "-1"],
    "http-port-padded": [*H, "--public-key", "/no.pem", "--port", " 80 "],
    "http-port-hex": [*H, "--public-key", "/no.pem", "--port", "0x10"],
    "http-port-underscore": [*H, "--public-key", "/no.pem", "--port", "8_000"],
    "http-leeway-nan": [*H, "--public-key", "/no.pem", "--leeway", "nan"],
    "http-leeway-inf": [*H, "--public-key", "/no.pem", "--leeway", "inf"],
    "http-leeway-301": [*H, "--public-key", "/no.pem", "--leeway", "301"],
    "http-host-blank": [*H, "--public-key", "/no.pem", "--host", " "],
    "http-dup-kid": [*H, "--public-key", "k=/x", "--public-key", "k=/y"],
    "http-blank-key": [*H, "--public-key", " "],
    "http-blank-kid": [*H, "--public-key", "=/x"],
    "http-mixed-keys": [*H, "--public-key", "/x", "--public-key", "k=/y"],
    "http-missing-key-file": [*H, "--public-key", "/no/such.pem"],
    "http-as": [*H, "--public-key", "/x", "--as", "alice"],
    "http-actor": [*H, "--public-key", "/x", "--actor", "svc"],
    "http-tools-cli-read": [*H, "--public-key", "/no.pem", "--tools", "cli,read"],
    "stdio-http-flags": ["serve", "--url", U, "--as", "alice", "--host", "h", "--public-key", "/x"],
    "password-url-core": ["serve", "--url", "postgresql+asyncpg://u:s3cretpw@127.0.0.1:1/db", "--as", "alice"],
    "bad-scheme": ["serve", "--url", "bogus://x", "--as", "alice"],
    "bad-embedder": ["serve", "--url", U, "--as", "alice", "--embedder", "bogus"],
}


def run(tree: str, mode: str) -> dict:
    scratch = tempfile.mkdtemp(prefix=f"x01-{mode}-")
    env = dict(os.environ, PYTHONPATH=os.path.join(tree, "src"), PYTHONHASHSEED="0")
    cases_file = os.path.join(scratch, "cases.json")
    with open(cases_file, "w") as handle:
        json.dump(CASES, handle)
    done = subprocess.run([sys.executable, "-c", CHILD, mode, cases_file, scratch], cwd=tree, env=env,
                          capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise SystemExit(f"child failed on {tree} {mode}: {done.stderr[-2000:]}")
    return json.loads(done.stdout)


before, after = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
results = {(t, m): run(path, m) for t, path in (("before", before), ("after", after)) for m in ("extra", "core")}
broken = 0
for name in CASES:
    b, a, c = results[("before", "extra")][name], results[("after", "extra")][name], results[("after", "core")][name]
    same = b == a
    broken += not same
    print(f"{'HOLDS ' if same else 'BROKEN'}: with the extra, {name} is identical before and after: exit {a[0]}, err {a[2][:100]!r}")
    if not same:
        print(f"    before: {b[:3]} served={b[5]}\n    after:  {a[:3]} served={a[5]}")
    # without the extra: a line that is not served with the extra must give the same answer; a served line gives 78
    served_with_extra = bool(a[5]) or a[3] > 0 or a[0] not in (0, 64)
    if served_with_extra:
        ok = c[0] == 78 and c[2].endswith("install vfs-py[mcp]\n") and c[3] == 0 and not c[4] and not c[6]
        what = "a line served with the extra exits 78 with the hint, opens no store, touches no file, loads no vfs.mcp"
    else:
        ok = c[:3] == a[:3] and c[3] == 0 and not c[4] and not c[6]
        what = "same exit, stdout and stderr as with the extra, no store, no file, no vfs.mcp"
    broken += not ok
    print(f"{'HOLDS ' if ok else 'BROKEN'}: without the extra, {name}: {what}: exit {c[0]}, err {c[2][:100]!r}")
    if "password" in name:
        leak = any("s3cretpw" in r[name][1] + r[name][2] for r in results.values())
        broken += leak
        print(f"{'HOLDS ' if not leak else 'BROKEN'}: the URL password is printed in no mode on no tree")
core_before = results[("before", "core")]
print("before tree without the extra, for reference:", sorted({str(v[0]) for v in core_before.values()}))
print(f"total: {broken} broken")
