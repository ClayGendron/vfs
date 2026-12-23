"""Binary samples made in memory: PDF written by hand, the Office formats by the libraries the renderers read them with."""

from __future__ import annotations

import io
import os
import zlib

import docx
import openpyxl
import pptx
from common import body_of


def _lines(chars: int) -> list[str]:
    text = " ".join(body_of(chars, ".md").replace("\\", " ").replace("(", " ").replace(")", " ").split())
    return [text[i : i + 90] for i in range(0, len(text), 90)]


def pdf(pages: int, *, words: bool, image_bytes: int = 0) -> bytes:
    """*pages* pages of 45 lines; with *words* each word is shown by its own operator, as a layout program writes it."""
    lines = _lines(min(pages, 60) * 45 * 90 + 90)
    objects: list[bytes] = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for page in range(pages):
        out = ["BT /F1 10 Tf 50 750 Td 12 TL"]
        for n in range(45):
            line = lines[(page * 45 + n) % len(lines)]
            if words:
                x = 0
                for word in line.split():
                    out.append(f"{x and 6 * x} 0 Td ({word} ) Tj" if x else f"({word} ) Tj")
                    x = len(word) + 1
                out.append("ET BT /F1 10 Tf 1 0 0 1 50 %d Tm" % (750 - 14 * (n + 1)))
            else:
                out.append(f"({line}) Tj T*")
        out.append("ET")
        stream = zlib.compress("\n".join(out).encode("latin-1", "replace"))
        objects.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(stream) + stream + b"\nendstream")
        body = len(objects)
        resources = b"/Font << /F1 3 0 R >>"
        if image_bytes:
            pixels = os.urandom(image_bytes // pages)
            objects.append(
                b"<< /Type /XObject /Subtype /Image /Width %d /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Length %d >>\nstream\n"
                % (len(pixels), len(pixels)) + pixels + b"\nendstream"
            )
            resources += b" /XObject << /I %d 0 R >>" % len(objects)
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R /Resources << %s >> >>" % (body, resources)
        )
        kids.append(b"%d 0 R" % len(objects))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (pages, b" ".join(kids))
    data, offsets = bytearray(b"%PDF-1.7\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    data += b"".join(b"%010d 00000 n \n" % at for at in offsets)
    data += b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(data)


def word(chars: int) -> bytes:
    made = docx.Document()
    lines = _lines(chars)
    for i in range(0, len(lines), 5):
        made.add_paragraph(" ".join(lines[i : i + 5]))
    return _saved(made)


def deck(slides: int) -> bytes:
    made, lines = pptx.Presentation(), _lines(slides * 450)
    for i in range(slides):
        slide = made.slides.add_slide(made.slide_layouts[1])
        slide.shapes.title.text = lines[i][:60]
        slide.placeholders[1].text = "\n".join(lines[i * 5 : i * 5 + 5])
    return _saved(made)


def sheet(rows: int) -> bytes:
    made = openpyxl.Workbook()
    for i in range(rows):
        made.active.append([i, f"name {i}", i * 1.5, "a cell of text", i % 7, f"note {i * 3}", i / 3, "end"])
    return _saved(made)


def _saved(made) -> bytes:
    out = io.BytesIO()
    made.save(out)
    return out.getvalue()


SAMPLES = {
    "pdf 2 pages": ("a.pdf", lambda: pdf(2, words=True)),
    "pdf 20 pages, 1 MB with images": ("a.pdf", lambda: pdf(20, words=True, image_bytes=1 << 20)),
    "pdf 100 pages": ("a.pdf", lambda: pdf(100, words=True)),
    "pdf 100 pages, a line an operator": ("a.pdf", lambda: pdf(100, words=False)),
    "pdf 1 MB of text": ("a.pdf", lambda: pdf(420, words=True)),
    "docx 40 KB of text": ("a.docx", lambda: word(40_000)),
    "docx 1 M characters": ("a.docx", lambda: word(1_000_000)),
    "pptx 40 slides": ("a.pptx", lambda: deck(40)),
    "xlsx 5,000 rows": ("a.xlsx", lambda: sheet(5_000)),
    "xlsx 50,000 rows": ("a.xlsx", lambda: sheet(50_000)),
}
