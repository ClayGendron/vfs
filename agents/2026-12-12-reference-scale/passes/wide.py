"""Change only the vocabulary, page size and body distribution. Compare every output leaf with a fresh build."""

from __future__ import annotations

import argparse
import hashlib
import struct
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import corpus
import leaf
from leaf import Fold, Store, build, pack, report


class Sources:
    """Spool the fixture with a disk-resident offset table. Reads use only a single body."""

    def __init__(self, n, salt):
        self.offsets = tempfile.TemporaryFile()
        self.bodies = tempfile.TemporaryFile()
        for _, value in corpus.generate(n, salt=salt):
            data = value.encode()
            self.offsets.write(struct.pack("<QQ", self.bodies.tell(), len(data)))
            self.bodies.write(data)
        self.size = self.bodies.tell()

    def __getitem__(self, i):
        self.offsets.seek(i * 16)
        offset, n = struct.unpack("<QQ", self.offsets.read(16))
        self.bodies.seek(offset)
        return self.bodies.read(n).decode()

    def close(self):
        self.offsets.close()
        self.bodies.close()


def main(db, folder, n, width, spool=False):
    if spool:
        baseline = Sources(n, 0)
        edits = Sources(n, 1)
    else:
        baseline = [text for _, text in corpus.generate(n)]
        edits = [text for _, text in corpus.generate(n, salt=1)]

    def measured(phase, db, t, **metrics):
        if spool:
            metrics.update(
                child_kib=int(Path(f"/proc/{folder.proc.pid}/status").read_text().split("VmHWM:")[1].split()[0])
            )
        report(phase, db, t, **metrics)

    def text(i, ver):
        body = (baseline if ver == 1 else edits)[i - 1]
        return [body[j * len(body) // 10 : (j + 1) * len(body) // 10] for j in range(10)]

    db.setup()
    with patch.object(leaf, "chunk_texts", text):
        t = time.monotonic()
        db.calls = 0
        keys = payload = 0
        for offset in range(0, n, width):
            part, _ = build([(i, 1) for i in range(offset + 1, offset + width + 1)])
            keys += len(part)
            payload += len(pack(part))
            assert db.checkpoint(offset // width + 1, "base", part)
        measured(
            "cold",
            db,
            t,
            files=n,
            width=width,
            keys=keys,
            bytes=payload,
            body_bytes=baseline.size if isinstance(baseline, Sources) else sum(map(len, baseline)),
        )
        db.calls = 0
        t = time.monotonic()
        keys = payload = 0
        digest = hashlib.sha256()
        for offset in range(0, n, width):
            page = offset // width + 1
            old = db.get("base", page)
            changes = {i: 0 if i % 100 == 0 else 2 for i in range(offset + 10, offset + width + 1, 10)}
            new, _ = build(sorted(changes.items()))
            merged = folder.merge(old, new, changes)
            keys += len(merged)
            raw = pack(merged)
            payload += len(raw)
            digest.update(raw)
            assert db.checkpoint(page, "next", merged)
        measured("fold", db, t, files=n, width=width, keys=keys, bytes=payload, digest=digest.hexdigest())
        t = time.monotonic()
        for offset in range(0, n, width):
            expected, _ = build(
                [(i, 0 if i % 100 == 0 else 2 if i % 10 == 0 else 1) for i in range(offset + 1, offset + width + 1)]
            )
            assert expected == db.get("next", offset // width + 1)
        measured("checked", db, t, files=n, width=width, pages=n // width)

    if isinstance(baseline, Sources) and isinstance(edits, Sources):
        baseline.close()
        edits.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("target")
    parser.add_argument("width", type=int)
    parser.add_argument("--exe", default="../fold")
    parser.add_argument("--spool", action="store_true")
    args = parser.parse_args()
    assert 4000 % args.width == 0 and args.width % 10 == 0
    with closing(Store(args.target)) as store, closing(Fold(args.exe)) as kernel:
        main(store, kernel, 4000, args.width, args.spool)
