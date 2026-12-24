"""The most memory a small run of each program held, and the least `max_memory_bytes` it ends the same way under.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 110 <python with wasiverse 0.1.0> -I <this file>

The least figure is found by halving, to 1 MiB. The Python runs have no image. It asserts nothing.
"""

from __future__ import annotations

import wasiverse

MIB = 1 << 20
ROWS = b"".join(b'{"a": %d, "b": "%s"}\n' % (n, b"x" * 80) for n in range(100_000))
RUNS = {
    "awk, a sum": ("awk", ["BEGIN{for (i = 0; i < 1000; i++) t += i; print t}"], b""),
    "awk, 10 MB of rows kept": ("awk", ["{r[NR] = $0} END{print NR}"], ROWS),
    "jq, one object": ("jq", [".a + 1"], b'{"a": 41}'),
    "jq, 10 MB of rows slurped": ("jq", ["-s", "length"], ROWS),
    "perl, print": ("perl", ["-e", "print 1"], b""),
    "js, print": ("js", ["-e", "console.log(1)"], b""),
    "python, print": ("python", ["-c", "print(1)"], b""),
}

print(f"the rows are {len(ROWS):,} bytes")
for name, (program, args, stdin) in RUNS.items():
    free = wasiverse.run(program, args, stdin=stdin)
    low, high = 0, 512
    failure = ""
    while high - low > 1:
        middle = (low + high) // 2
        done = wasiverse.run(program, args, stdin=stdin, max_memory_bytes=middle * MIB)
        if done.exit_code == 0 and done.stdout == free.stdout:
            high = middle
        else:
            low = middle
            tail = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
            failure = f"at {low} MiB: exit {done.exit_code}, stopped {done.stopped!r}, {tail[0][:80]!r}"
    print(f"{name}: exit {free.exit_code}, peak {free.peak_memory_bytes / MIB:.1f} MiB; ran at {high} MiB; {failure}")
