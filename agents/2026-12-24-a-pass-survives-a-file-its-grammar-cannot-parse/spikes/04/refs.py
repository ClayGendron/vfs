"""Markdown references and Python imports through the pool against the same bodies in process. ``refs.py LIBRARY CORPUS``."""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool import Fault, GrammarPool, request  # noqa: E402


def texts(answer: bytes) -> list[str]:
    out, at = [], 0
    while at < len(answer):
        size = struct.unpack_from("<I", answer, at)[0]
        out.append(answer[at + 4 : at + 4 + size].decode())
        at += 4 + size
    return out


if __name__ == "__main__":
    library, corpus = sys.argv[1:]
    spec = importlib.util.spec_from_file_location("_native", next(Path(library).glob("_native*")))
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    lines = [line.split("\t") for line in Path(corpus).read_text().splitlines()]
    with GrammarPool(library) as pool:
        for op, wanted, inside in (
            ("r", "markdown", lambda b: [part for row in native.markdown_refs([b])[0] for part in row]),
            ("i", "python", lambda b: [row[3] for row in native.python_imports([b])[0]]),
        ):
            bodies = [
                Path(path).read_bytes().decode("utf-8", "replace").encode()
                for grammar, path in lines
                if grammar == wanted and Path(path).exists()
            ]
            pool.seconds.clear()
            answers = pool.ask([request(op, 0, "", body) for body in bodies])
            faults = [a for a in answers if isinstance(a, Fault)]
            differ = sum(texts(a) != inside(b) for a, b in zip(answers, bodies, strict=True) if not isinstance(a, Fault))
            rows = sum(len(texts(a)) for a in answers if not isinstance(a, Fault))
            print(f"{wanted}: {len(bodies)} bodies, {rows} texts, {len(faults)} faults {faults[:3]}, {differ} differ, slowest {max(pool.seconds)}")
