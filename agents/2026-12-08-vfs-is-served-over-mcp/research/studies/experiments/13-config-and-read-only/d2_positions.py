"""Probe D2: where a TOMLDecodeError carries its position on each supported Python, and what else its text holds."""

import re
import sys
import tomllib

POSITION = re.compile(r"\(at line (\d+), column (\d+)\)\s*$|\(at end of document\)\s*$")
cases = {
    "a table declared twice under a quoted key": '[posture."/hr/layoffs-2027"]\nx = 1\n[posture."/hr/layoffs-2027"]\ny = 2\n',
    "a value overwritten": '[posture]\n"/a" = "read"\n"/a" = "none"\n',
    "an unclosed string at the end": '[posture]\n"/a" = "read',
    "a stray word": "this is not toml\n",
}
print("python", sys.version.split()[0])
for name, text in cases.items():
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        attrs = {k: getattr(error, k, None) for k in ("msg", "lineno", "colno")}
        found = POSITION.search(str(error))
        print(f"  {name}: {str(error)!r}\n    attrs={attrs} regex={found.groups() if found else None}")
