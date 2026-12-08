"""Probe D: what the standard library's tomllib does with each shape the config grammar must rule on.

Run: python d_tomllib.py   (no project import; any Python from 3.11)
"""

from __future__ import annotations

import sys
import time
import tomllib

print("python", sys.version.split()[0])

CASES: dict[str, str] = {
    "the page's example": '[posture]\n"/" = "read"\n"/runbooks" = "read_write"\n"/policies/private" = "none"\n\n[files]\nexclude = ["*.log", "build/"]\n',
    "an empty file": "",
    "comments and blank lines alone": "# nothing\n\n",
    "an empty posture table": "[posture]\n",
    "a bare key that is no path": "[posture]\nrunbooks = \"read\"\n",
    "a bare key with a slash": "[posture]\n/runbooks = \"read\"\n",
    "a dotted bare key": "[posture]\na.b = \"read\"\n",
    "a quoted key with a dot": '[posture]\n"/a.b" = "read"\n',
    "a literal-quoted key": "[posture]\n'/runbooks' = 'read'\n",
    "the same key twice": '[posture]\n"/a" = "read"\n"/a" = "none"\n',
    "two keys that normalise to one": '[posture]\n"/a" = "read"\n"/a/" = "none"\n',
    "the same table twice": '[posture]\n"/a" = "read"\n[posture]\n"/b" = "none"\n',
    "a value that is not a string": '[posture]\n"/a" = 2\n',
    "a value that is a table": '[posture]\n"/a" = { level = "read" }\n',
    "posture as an array of tables": '[[posture]]\n"/a" = "read"\n',
    "posture as a string": 'posture = "read"\n',
    "an unknown table": '[server]\nport = 1\n',
    "an unknown key in files": '[files]\ninclude = ["a"]\n',
    "exclude as a string": '[files]\nexclude = "*.log"\n',
    "exclude with a number": '[files]\nexclude = ["*.log", 3]\n',
    "a top-level key": 'version = 1\n',
    "an unclosed string": '[posture]\n"/a" = "read\n',
    "a stray word": 'this is not toml\n',
    "a NUL byte": '[posture]\n"/a" = "re\x00ad"\n',
    "a multi-line key trick": '[posture]\n"/a\\n/b" = "read"\n',
    "a unicode escape in a key": '[posture]\n"/caf\\u00e9" = "read"\n',
    "a byte-order mark": '﻿[posture]\n"/a" = "read"\n',
    "carriage returns": '[posture]\r\n"/a" = "read"\r\n',
    "a secret-looking key twice": '[posture]\n"/hr/layoffs-2027" = "none"\n"/hr/layoffs-2027" = "read"\n',
    "a redefined namespace": '[posture."/hr/secret"]\nx = 1\n[posture]\n"/hr/secret" = "read"\n',
}

for name, text in CASES.items():
    try:
        value = tomllib.loads(text)
        print(f"{name}: parsed -> {value!r}")
    except tomllib.TOMLDecodeError as error:
        extra = {k: getattr(error, k) for k in ("msg", "lineno", "colno") if hasattr(error, k)}
        print(f"{name}: TOMLDecodeError {str(error)!r} attrs={extra}")

print("\nbytes that are not UTF-8, read in binary as tomllib.load requires:")
import io

try:
    tomllib.load(io.BytesIO(b'[posture]\n"/a\xff" = "read"\n'))
except Exception as error:  # noqa: BLE001
    print(" ", type(error).__name__, str(error)[:120])

print("\nkey order is the file's:", list(tomllib.loads('[posture]\n"/z" = "read"\n"/a" = "none"\n"/m" = "list"\n')["posture"]))

print("\nparse time by size (one run each; a clock, for the cost section only):")
for entries in (20, 1_000, 5_000, 20_000):
    body = "[posture]\n" + "".join(f'"/dir{i:06d}/sub" = "read"\n' for i in range(entries))
    start = time.perf_counter()
    parsed = tomllib.loads(body)
    took = time.perf_counter() - start
    print(f"  {entries:>6} entries, {len(body.encode()):>9,} bytes: {took * 1000:8.2f} ms, {len(parsed['posture'])} keys")
