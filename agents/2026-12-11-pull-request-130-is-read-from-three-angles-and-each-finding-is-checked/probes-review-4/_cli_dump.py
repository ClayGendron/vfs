"""Dump `vfs` help, usage errors and `python -m vfs.mcp` for 33 argument lists; argv[1] is a scratch directory."""
import io, os, subprocess, sys
from vfs import cli
U = "sqlite+aiosqlite:///" + os.path.join(sys.argv[1], "x.db")
cases = [["--help"], [], ["--version"], ["bogus"], ["serve", "--help"], ["sh", "--help"], ["rebuild", "--help"],
  ["serve"], ["serve", "--bogus"], ["serve", "--url", U, "--bogus"], ["serve", "--url", U, "--as", "system"],
  ["serve", "--url", U, "--as", " anon ", "--actor", "svc"], ["serve", "--url", U, "--transport", "http"],
  ["serve", "--url", U, "--transport", "http", "--as", "alice"], ["serve", "--url", U, "--port", "1"],
  ["serve", "--url", U, "--transport", "nope"], ["serve", "--url", U, "--as", "alice", "--tools", "cli,read"],
  ["serve", "--url", U, "--as", "alice", "--tools", ""], ["serve", "--url", "mysql://u:pw@h/db", "--as", "alice"],
  ["serve", "--url", "postgresql://u:pw@h/db", "--as", "alice"], ["serve", "--url", U, "--as", "alice", "--embedder", "bogus"],
  ["serve", "--url", U, "--transport", "http", "--issuer", "i", "--audience", "a", "--public-key", "/nonexistent"],
  ["serve", "--url", U, "--transport", "http", "--issuer", "i", "--audience", "a", "--public-key", "k=/x", "--public-key", "/y"],
  ["serve", "--url", U, "--transport", "http", "--issuer", "i", "--audience", "a", "--public-key", "/x", "--leeway", "abc"],
  ["serve", "--url", U, "--as", "alice", "extra-positional"], ["sh", "--url", U, "-c", "echo hi", "line"],
  ["sh"], ["sh", "--url", U, "--as", "system", "-c", "x"], ["sh", "--url", U, "--cwd", "../..", "-c", "x"],
  ["rebuild"], ["rebuild", "--url", "bogus://"], ["sh", "--url", U, "--bogus"], ["serve", "--url", U, "--as", "alice", "--actor", "bad\x00"],
]
for argv in cases:
    out, err = io.StringIO(), io.StringIO()
    try:
        rc = cli._run(argv, stdout=out, stderr=err, stdin=io.StringIO(""))
    except BaseException as exc:
        rc = f"RAISED {type(exc).__name__}: {exc}"
    print("ARGV", argv, "RC", rc, "OUT", repr(out.getvalue()), "ERR", repr(err.getvalue()))
for argv in (["--help"], ["--bogus"], [], ["--url", U, "--as", "system"]):
    done = subprocess.run([sys.executable, "-m", "vfs.mcp", *argv], capture_output=True, text=True, timeout=60)
    print("PYM", argv, done.returncode, repr(done.stdout), repr(done.stderr[-400:]))
