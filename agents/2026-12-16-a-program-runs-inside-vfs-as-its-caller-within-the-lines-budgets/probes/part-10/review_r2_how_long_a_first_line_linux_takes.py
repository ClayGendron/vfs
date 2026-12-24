"""How many bytes after #! the running Linux kernel takes from a script's first line.

Run with the system's Python, in a scratch directory (no repository code):

    timeout 60 python3 -I <this file> <scratch dir>

For each length L of the bytes after `#!` up to the newline, a script `#!/bin/echo <arg>` is written, made
executable and run by execve; echo prints the one argument the kernel handed it, so its length shows what the
kernel kept. A line whose interpreter path would be cut is shown too. It counts and prints; it times nothing.
"""

import os
import subprocess
import sys

where = sys.argv[1]
head = "/bin/echo "
for length in (252, 253, 254, 255, 256, 300):
    arg = "a" * (length - len(head))
    path = os.path.join(where, f"s{length}")
    with open(path, "w") as f:
        f.write("#!" + head + arg + "\nignored\n")
    os.chmod(path, 0o755)
    done = subprocess.run([path], capture_output=True, text=True)
    out = done.stdout.rstrip("\n").split(" ")[0]
    print(f"bytes after #!: {length}; exit {done.returncode}; argument kept {len(out)} of {len(arg)}; line kept {len(head) + len(out)}")
long_interp = "/" + "b" * 260
path = os.path.join(where, "interp")
with open(path, "w") as f:
    f.write("#!" + long_interp + " x\n")
os.chmod(path, 0o755)
try:
    subprocess.run([path], capture_output=True)
except OSError as exc:
    print(f"an interpreter path of 261 bytes: {type(exc).__name__} errno {exc.errno}")
