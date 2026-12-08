"""The disk-name rule of spec 4, decision 10, run with ntpath and posixpath on any machine.

Usage: uv run python h2_disk_names.py
Every vfs path the rule accepts must map to a disk path at or below the folder, and every
Windows segment it accepts must be one Windows opens under its own spelling.
"""

from __future__ import annotations

import itertools
import ntpath
import posixpath
import sys

WINDOWS_FORBIDDEN_CHARACTERS = frozenset('<>:"|?*\\/') | frozenset(chr(c) for c in range(32))
WINDOWS_DEVICE_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{port}{digit}" for port in ("COM", "LPT") for digit in "0123456789\u00b9\u00b2\u00b3"}
)


def forbidden_on_disk(segment: str, *, windows: bool) -> bool:
    if segment in ("", ".", "..") or "\x00" in segment or "/" in segment:
        return True
    if not windows:
        return False
    if any(character in WINDOWS_FORBIDDEN_CHARACTERS for character in segment):
        return True
    if segment[-1] in ". ":
        return True
    stem = segment.partition(".")[0].rstrip(" ").upper()
    return stem in WINDOWS_DEVICE_STEMS


def to_disk_path(folder: str, segments: list[str], flavour) -> str | None:
    windows = flavour is ntpath
    if any(forbidden_on_disk(segment, windows=windows) for segment in segments):
        return None
    result = folder
    for segment in segments:
        result = flavour.join(result, segment)
    if flavour.commonpath([folder, result]) != folder:
        raise AssertionError(f"escaped: {segments!r} -> {result!r}")
    return result


def main() -> None:
    print("python", sys.version.split()[0], "| ntpath.isreserved present:", hasattr(ntpath, "isreserved"))
    review = [["a\\..\\..\\x"], ["C:\\Windows\\win.ini"], ["C:"], ["\\\\server\\share\\f"], ["con"], ["a:stream"], ["a."], ["a "], ["nul.txt"], ["COM\u00b9"], ["conin$"], ["policies", "mfa.md"]]
    for flavour, folder in ((ntpath, "D:\\served"), (posixpath, "/srv/served")):
        for segments in review:
            print(flavour.__name__, segments, "->", to_disk_path(folder, segments, flavour))
    alphabet = ["a", ".", " ", ":", "\\", "/", "C", "?", "*", "<", "|", '"', "\x00", "\x01", "N", "U"]
    singles = ["".join(p) for n in (1, 2, 3) for p in itertools.product(alphabet, repeat=n)]
    names = ["CON", "con.txt", "Nul", "nul .txt", "LPT9", "lpt\u00b3.md", "COM0", "CONOUT$", "aux.", "prn  ", "conx", "con2", "COM10", "a.b.c"]
    segments = singles + names
    for flavour, folder in ((ntpath, "D:\\served"), (posixpath, "/srv/served")):
        windows = flavour is ntpath
        accepted = refused = 0
        for one in segments:
            for path in ([one], [one, "x"], ["x", one]):
                result = to_disk_path(folder, path, flavour)
                if result is None:
                    refused += 1
                    continue
                accepted += 1
                assert flavour.normpath(result) == result, (path, result)
                if windows:
                    assert not ntpath.isreserved(result.removeprefix(folder)), (path, result)
        print(flavour.__name__, "paths tried", accepted + refused, "accepted", accepted, "refused", refused, "every accepted path inside the folder and unchanged by normpath: True")
    # The declared device set against Python 3.13's own referee, over every name of the set and its neighbours.
    probes = list(WINDOWS_DEVICE_STEMS) + [n.lower() + ext for n in WINDOWS_DEVICE_STEMS for ext in ("", ".txt", " .md")] + ["conx", "con2", "com10", "lpt", "auxiliary"]
    disagreements = [n for n in probes if forbidden_on_disk(n, windows=True) != (ntpath.isreserved(n) or n[-1] in ". ")]
    print("device names checked against ntpath.isreserved:", len(probes), "disagreements:", disagreements)


if __name__ == "__main__":
    main()
