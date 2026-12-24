"""Write what the ``bounded`` and ``links`` probes read. ``bodies.py WORK ORDINARY.py`` writes three lists of
``grammar<TAB>path``: ``links.tsv`` (hostile Markdown), ``parallel.tsv`` (ten bodies) and ``broken.tsv`` (one body whose
every sequence breaks off inside a character)."""

from __future__ import annotations

import sys
from pathlib import Path

from final import MARKDOWN_KINDS, markdown_body
from hostile import body, python_stairs

if __name__ == "__main__":
    work, ordinary = Path(sys.argv[1]).resolve(), sys.argv[2]
    into = work / "bodies"
    into.mkdir(exist_ok=True)

    def put(name: str, text: bytes) -> str:
        (into / name).write_bytes(text)
        return str(into / name)

    links = [put(f"{k}.{n}", markdown_body(k, n)) for n in (256_000, 2 << 20) for k in MARKDOWN_KINDS]
    (work / "links.tsv").write_text("".join(f"markdown\t{path}\n" for path in links))
    broken = put("broken", b"\xe3\x81a " * 300_000)
    (work / "broken.tsv").write_text(f"lua\t{broken}\n")
    blocks = "import first\n" + "".join(" " * i + "if x:\n" for i in range(2000)) + " " * 2000 + "import deep\n"
    parens = "import first\nx = " + "(" * 10_000 + "1" + ")" * 10_000 + "\nimport last\n"
    ten = [
        ("python", put("stairs", python_stairs())),
        ("lua", put("prose", body("prose", 256_000))),
        ("python", put("half", b"x = '" + b"\xe3" * 3_000_000)),
        ("lua", broken),
        ("java", put("a-less", body("a-less", 32_768))),
        ("python", put("blocks", blocks.encode())),
        ("python", put("parens", parens.encode())),
        ("python", ordinary),
        ("lua", put("dash", body("dash", 256_000))),
        ("markdown", put("prose.md", body("prose", 256_000))),
    ]
    (work / "parallel.tsv").write_text("".join(f"{grammar}\t{path}\n" for grammar, path in ten))
