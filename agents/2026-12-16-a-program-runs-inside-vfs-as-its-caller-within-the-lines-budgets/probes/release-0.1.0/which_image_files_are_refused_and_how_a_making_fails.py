"""Which saved Python images wasiverse 0.1.0 refuses, at the load or at the check, and what a failed making raises.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 200 <python with wasiverse 0.1.0> -I <this file> <image file> <empty scratch folder>

Run as root, since one case gives a file to another user. Each case is a copy of the image. It asserts nothing.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

from wasiverse import Snapshot, Wasiverse

IMAGE, SCRATCH = Path(sys.argv[1]), Path(sys.argv[2])


def told(error: BaseException) -> str:
    kinds = " < ".join(kind.__name__ for kind in type(error).__mro__[:2])
    return f"{kinds}: {str(error).replace(str(SCRATCH), '<scratch>')[-190:]}"


def tried(label: str, path: Path) -> None:
    try:
        image = Snapshot.load(path)
    except Exception as error:
        print(f"{label}: refused at the load, {told(error)}")
        return
    try:
        image.check()
    except Exception as error:
        print(f"{label}: loaded, refused at the check, {told(error)}")
        return
    print(f"{label}: taken, {image.origin.memory_bytes:,} bytes of memory")


def empty_folder() -> Path:
    folder = SCRATCH / "folder"
    folder.mkdir()
    return folder


def main() -> None:
    os.chmod(SCRATCH, 0o700)
    good = SCRATCH / "good.image"
    shutil.copyfile(IMAGE, good)
    os.chmod(good, 0o600)
    tried("the running user's own file, 0600", good)
    for mode in (0o644, 0o664, 0o606):
        os.chmod(good, mode)
        tried(f"mode {mode:04o}", good)
    for mode in (0o600, 0o644):
        os.chmod(good, mode)
        os.chown(good, 65534, -1)
        tried(f"another user's file, {mode:04o}", good)
    os.chown(good, os.getuid(), -1)
    os.chmod(good, 0o600)
    os.symlink(good, SCRATCH / "link.image")
    tried("a symbolic link to it", SCRATCH / "link.image")
    os.link(good, SCRATCH / "second.image")
    tried("a file with a second hard link", good)
    os.unlink(SCRATCH / "second.image")
    tried("no such file", SCRATCH / "none.image")
    tried("a folder", SCRATCH)
    wide = SCRATCH / "wide"
    wide.mkdir()
    os.chmod(wide, 0o777)
    os.rename(good, wide / "good.image")
    tried("in a folder others may write", wide / "good.image")
    body = IMAGE.read_bytes()
    os.rename(wide / "good.image", good)
    good.write_bytes(body[: 1 << 20])
    tried("cut short", good)
    first = body.index(b"\n") + 1
    second = body.index(b"\n", first)
    head = json.loads(body[first:second])
    head["origin"]["library_sha256"] = "0" * 64
    good.write_bytes(body[:first] + json.dumps(head).encode() + body[second:])
    tried("another release's library named in it", good)
    try:
        Wasiverse().run("python3", ["-c", "1"], snapshot=Snapshot.load(good))
    except Exception as error:
        print(f"a run from that one: {told(error)}")
    good.unlink()

    image, new = Snapshot.load(IMAGE), SCRATCH / "a" / "b" / "saved.image"
    for label, path in (
        ("a save where no folder is", new), ("a save over a file", new), ("a save over a link", SCRATCH / "link.image"),
        ("a save in a folder others may write", wide / "saved.image"), ("a save at a folder", empty_folder()),
        ("a save under a file", new / "x.image"),
    ):
        try:
            image.save(path)
            print(f"{label}: saved, mode {path.lstat().st_mode & 0o777:04o}, {os.listdir(path.parent)}", end="; ")
            tried("then loaded", path)
        except Exception as error:
            print(f"{label}: {told(error)}")

    empty = SCRATCH / "store"
    empty.mkdir()
    for label, box, options in (
        ("a making with no program downloaded", Wasiverse(str(empty)), {"root": True}),
        ("a making with no root", Wasiverse(), {}),
        ("a making out of memory", Wasiverse(), {"root": True, "max_memory_bytes": 100 << 20}),
    ):
        try:
            box.make_snapshot("python", packages=True, **options)
            print(f"{label}: made")
        except Exception as error:
            print(f"{label}: {told(error)}, reason {getattr(error, 'reason', None)!r}")


main()
