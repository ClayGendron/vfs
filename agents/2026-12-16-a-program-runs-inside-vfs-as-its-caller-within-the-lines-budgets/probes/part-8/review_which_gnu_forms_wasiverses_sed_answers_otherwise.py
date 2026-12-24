"""Review probe for part 8: GNU forms of sed that the shell's sed takes, run through wasiverse's sed.

Run in wasiverse's environment, with the store the part's build probe made (it holds sed.wasm at its pinned digest):

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/tmp/claude-0/s/996450330415/scratchpad/sedart \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache timeout 120 uv run --no-sync python <this file> <empty dir>

It prints each form's status, output and error; it times nothing. The shell's sed takes every form below
(READ, crates/vfs-shell/src/programs/sed/compile.rs:241-339, :603).
"""
import os
import sys

import wasiverse

root = sys.argv[1]
open(os.path.join(root, "f.txt"), "w").write("a1 b2\nfoo  bar\nx\ny\nz\n")
open(os.path.join(root, "g.txt"), "w").write("G\n")
forms = [
    ["--version"], ["--sandbox", "p"], ["--posix", "p", "f.txt"], ["-s", "-n", "$=", "f.txt", "f.txt"],
    [r"s/\w/W/g", "f.txt"], [r"s/o\+/O/", "f.txt"], ["-E", r"s/\s+/_/g", "f.txt"], [r"s/\s/_/", "f.txt"],
    ["-E", r"s/(\w+) (\w+)/\2 \1/", "f.txt"], ["-n", "/foo/,+1p", "f.txt"], ["-n", "2,~4p", "f.txt"], ["0~2d", "f.txt"],
    ["2Q", "f.txt"], ["2q5", "f.txt"], ["-n", "/x/{F;=}", "f.txt"], ["s/q/Q/;T;p", "f.txt"], ["1R g.txt", "f.txt"],
    ["1W out.txt", "f.txt"], ["v", "f.txt"], ["1z", "f.txt"], ["N;s/^b/B/M", "f.txt"],
    ["s/x/X/w /dev/stdout", "f.txt"], ["s/x/X/w /dev/stderr", "f.txt"], ["-n", "1w /dev/stdout", "f.txt"],
    ["-u", "-n", "1p", "f.txt"], ["--", "1d", "f.txt"], ["-n", r"/^a/Ip", "f.txt"], ["s/A/Z/I", "f.txt"],
    ["-i", "-e", "s/x/X/", "f.txt"],
]
for argv in forms:
    c = wasiverse.run(argv, program="sed", root=root, stdin=b"")
    print(repr(argv), "->", c.exit_code, repr(c.stdout[:60]), repr(c.stderr[:100]))
print("after -i -e:", repr(open(os.path.join(root, "f.txt")).read()))
