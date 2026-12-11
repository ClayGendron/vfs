"""C6: `vfs serve`, `vfs sh` and `vfs rebuild` exit 1 with a Python traceback on URLs the engine refuses, not 78.

Also prints, per command, whether the password appeared anywhere in the output (the held half of the contract).
Run from the pull request worktree: uv run --no-sync python <this file>   (about 40 seconds)
"""
import subprocess
import sys

PW = "S3CRETPW"
ENTRY = "import sys; from vfs.cli import main; sys.exit(main())"
URLS = [
    f"sqlite+aiosqlite://user:{PW}@/tmp/x.db",
    f"postgresql+asyncpg://user:{PW}@127.0.0.1:1/db?bogus_option=1",
    f"postgresql+asyncpg://user:{PW}@127.0.0.1:1/db?ssl=bogus",
    f"postgresql+asyncpg://user:{PW}@127.0.0.1:notaport/db",
    f"postgresql+asyncpg://user:{PW}@127.0.0.1:1/db",
]
COMMANDS = {
    "sh": lambda u: ["sh", "--url", u, "-c", "ls /"],
    "serve": lambda u: ["serve", "--transport", "stdio", "--as", "alice", "--url", u],
    "rebuild": lambda u: ["rebuild", "--url", u],
}
tracebacks = 0
leaks = 0
for url in URLS:
    for name, build in COMMANDS.items():
        try:
            done = subprocess.run([sys.executable, "-c", ENTRY, *build(url)], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
            out, code = done.stdout + done.stderr, done.returncode
        except subprocess.TimeoutExpired:
            out, code = "", "timeout"
        trace = "Traceback (most recent call last)" in out
        leak = PW in out
        tracebacks += trace
        leaks += leak
        last = out.strip().splitlines()[-1][:110] if out.strip() else ""
        print(f"{name:8s} {url.replace(PW, '<pw>')[:58]:58s} exit={code} traceback={trace} password_echoed={leak} | {last}")
print(f"password echoed in {leaks} of {len(URLS) * len(COMMANDS)} runs")
if tracebacks:
    print(f"C6 REPRODUCED: {tracebacks} runs ended in an uncaught Python traceback with exit 1")
else:
    print("C6 not reproduced")
