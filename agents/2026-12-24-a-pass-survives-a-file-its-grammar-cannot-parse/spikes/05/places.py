"""Answers that carry places in the body and no text: equal rows against the shipped extension, their size, and the worker's peak.

``places.py LIBRARY STOCK CORPUS [EVERY]``. STOCK is the extension of a checkout, whose functions parse in process.
"""

from __future__ import annotations

import importlib.util
import resource
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "04"), str(HERE.parent / "01")]
from hostile import PROSE  # noqa: E402
from pool import Fault, GrammarPool, request  # noqa: E402

KB, MB = 1 << 10, 1 << 20


def loaded(path: Path) -> object:
    spec = importlib.util.spec_from_file_location("_native", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wide(paragraph: int, unit: str) -> bytes:
    """2 MiB of paragraphs that begin with 256 four-byte characters, then repeat *unit*."""
    head = "\U0001f600" * 256
    one = head + " " + unit * ((paragraph - len(head.encode()) - 3) // len(unit.encode())) + "\n\n"
    return (one * (2 * MB // len(one.encode()))).encode()


if __name__ == "__main__":
    library, stock, corpus, *rest = sys.argv[1:]
    mine, theirs = loaded(next(Path(library).glob("_native*"))), loaded(Path(stock))
    lines = [line.split("\t") for line in Path(corpus).read_text().splitlines()][:: int(rest[0]) if rest else 1]
    seen = spans_differ = refs_differ = garbled = faults = documents = 0
    largest = (0.0, "")
    with GrammarPool(library) as pool:
        for first in range(0, len(lines), 256):
            items = [
                (Path(path).read_bytes().decode("utf-8", "replace").encode(), grammar, path)
                for grammar, path in lines[first : first + 256]
                if Path(path).exists()
            ]
            for op, chosen in (("c", items), ("r", [item for item in items if item[1] == "markdown"])):
                bodies = [body for body, *_ in chosen]
                inside = (
                    theirs.chunk_spans([(b, g) for b, g, _ in chosen], chunk_size=2048) if op == "c" else theirs.markdown_refs(bodies)
                )
                for answer, rows, (body, _, path) in zip(
                    pool.ask([request(op, 2048, g, b) for b, g, _ in chosen]), inside, chosen, strict=True
                ):
                    if isinstance(answer, Fault):
                        faults += 1
                        continue
                    largest = max(largest, (len(answer) / max(len(body), 1), path))
                    cut = mine.cut_spans(body, answer) if op == "c" else mine.cut_references(body, answer)
                    if cut is None:
                        garbled += 1
                        print("garbled", op, path)
                    elif op == "c" and cut != [row[:4] for row in rows if row[1] > row[0]]:
                        spans_differ += 1
                        print("spans differ", path, body[:12], cut[:1], rows[:1], cut[-1:], rows[-1:], len(body))
                    elif op == "r" and cut != [row for row in rows if row[0]]:
                        refs_differ += 1
                        print("references differ", path)
                if op == "c":
                    seen += len(chosen)
                else:
                    documents += len(chosen)
    print(f"{seen} bodies, {documents} for references: {faults} faults, {garbled} garbled, {spans_differ} and {refs_differ} differ")
    print("largest answer, bytes a byte of body:", largest)

    odd = {
        "a byte order mark": ("python", "\ufeffx = 1\n"),
        "a continued line first, C": ("c", "\\\n\\\nint x;\n"),
        "a continued line first, bash": ("bash", "\\\necho a\n"),
        "a zero-width space first, JavaScript": ("javascript", "\u200bvar a = 1\n"),
        "only a zero-width space, JavaScript": ("javascript", "\u200b\u200b\u200b\u200b\n"),
        "only a continued line, C": ("c", "\\\n\\\n"),
        "a no-break space first, Java": ("java", "\u00a0class A {}\n"),
        "only white space": ("python", "\n\n \n"),
        "a form feed": ("python", "\x0c\nx = 1\n\x0c"),
        "a file separator": ("python", "\x1cx = 1\x1c"),
    }
    with GrammarPool(library, width=1) as pool:
        for name, (grammar, text) in odd.items():
            for body in (text.encode(), (text + "a = 1\n" * 600).encode()):
                answer = pool.ask([request("c", 64, grammar, body)])[0]
                rows = theirs.chunk_spans([(body, grammar)], chunk_size=64)[0]
                cut = answer if isinstance(answer, Fault) else mine.cut_spans(body, answer)
                print(f"{name}, {len(body)}: stock {rows[:1]}..{rows[-1:]}; here {cut[:1] if cut else cut}..{cut[-1:] if cut else ''}")

    big = {
        "32 paragraphs of a wide line and `/`": wide(64 * KB, "`/` "),
        "256 paragraphs of the same": wide(8 * KB, "`/` "),
        "[a](b) in paragraphs of 64 KB": ((("[a](b)" * 10_922) + "\n\n") * 32).encode()[: 2 * MB],
        "`/` a line": (b"`/`\n\n" * MB)[: 2 * MB],
        "[a]:b definitions": (b"[a]:b\n" * MB)[: 2 * MB],
        "prose": (PROSE * (2 * MB // len(PROSE))).encode(),
        "wide [](a)": wide(8 * KB, "[](a)"),
    }
    for name, body in big.items():
        with GrammarPool(library, width=1) as pool:
            answer, peak = pool.ask([request("r", 0, "", body), request("s", 0, "", b"")])
            if isinstance(answer, Fault):
                print(f"{name}: {len(body)} bytes, {answer}, {peak}")
                continue
            rows = mine.cut_references(body, answer)
            print(f"{name}: {len(body)} bytes, answer {len(answer)}, {len(answer) // 8} references, "
                  f"{len({id(line) for _, line in rows})} lines, {peak.decode()}, equal {rows == theirs.markdown_refs([body])[0]}")  # fmt: skip
    print("the host's own peak, KB:", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, struct.calcsize("<2I"))
