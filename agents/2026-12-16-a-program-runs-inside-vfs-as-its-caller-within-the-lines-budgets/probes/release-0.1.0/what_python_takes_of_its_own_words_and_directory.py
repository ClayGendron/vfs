"""Which flags wasiverse 0.1.0's python takes, which words it refuses to a host, and where it cannot run.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 200 <python with wasiverse 0.1.0> -I <this file> <image file>

It asserts nothing.
"""

from __future__ import annotations

import sys

from wasiverse import MemorySource, Mount, Snapshot, Wasiverse

W = Wasiverse()
IMAGE = Snapshot.load(sys.argv[1])
FILES = {"work/helpers.py": b"print('helpers ran')", "usr/local/lib/s.py": b"print('a stored file there ran')"}


def tried(word: str, words: list[str], **given: object) -> str:
    given = {"cwd": "/work", "mounts": [Mount(MemorySource(FILES), "/")], **given}
    try:
        done = W.run(word, words, **given)
    except Exception as error:
        return f"{type(error).__name__}, {error}"
    last = (done.stderr.decode().strip().splitlines() or [""])[-1][:110]
    return f"exit {done.exit_code} {done.stdout.decode().strip()[:90]!r} {last}"


def main() -> None:
    fork = {"snapshot": IMAGE, "local_imports": True}
    print("## flags, from the image and with none")
    flags = (
        ["-u"], ["-B"], ["-E"], ["-s"], ["-I"], ["-X", "dev"], ["-Xutf8"], ["-V"], ["--version"], ["-O"], ["-OO"],
        ["-W", "ignore"], ["-Wignore"], ["-S"], ["-P"], ["-b"], ["-q"], ["-v"], ["-i"], ["-h"], ["--help"], ["-Bu"],
        ["-x"], ["-d"], ["-R"],
    )
    for flag in flags:
        words = [*flag, "-c", "print('ok')"]
        a, b = tried("python3", words, **fork), tried("python3", words)
        print(f"{' '.join(flag)}: {a}" + ("" if a == b else f" | with no image {b}"))
    print("-X dev, its flag:", tried("python3", ["-X", "dev", "-c", "import sys; print(sys.flags.dev_mode)"], **fork))
    isolated = ["-I", "-c", "import sys; print(sys.flags.isolated); import helpers"]
    print("-I, its flag and a sibling:", tried("python3", isolated, **fork))
    print("## the runner's own flags")
    for flag in (
        ["-Xhost-results"], ["-Xhost-results=figures"], ["-Xhost-local-imports"], ["-B", "-Xhost-results"],
        ["-X", "dev", "-Xhost-results"], ["-B", "-Xhost-local-imports"], ["-X", "host-results"], ["-X", "-Xhost-results"],
        ["-IXhost-results"], ["-Xhost-other"], ["-Xhost-results=other"],
    ):
        print(f"{' '.join(flag)}:", tried("python3", [*flag, "-c", "print(41)\n42"], **fork))
    print("after the program:", tried("python3", ["-c", "import sys; print(sys.argv)", "-Xhost-results"], **fork))
    for word in ("rev", "jq", "awk", "node"):
        print(f"{word} -Xhost-results:", tried(word, ["-Xhost-results"]))
    print("## the working directory")
    one = ["-c", "import os; print(os.getcwd())"]
    for cwd in ("/usr/local/lib", "/usr/local/lib/python315.zip", "/usr/local/lib/below", "/usr/local", "/usr/local/libx"):
        print(f"{cwd}:", tried("python3", one, cwd=cwd, **fork))
    print("rev in /usr/local/lib:", tried("rev", [], cwd="/usr/local/lib"))
    print("a script stored in /usr/local/lib:", tried("python3", ["/usr/local/lib/s.py"], **fork))


main()
