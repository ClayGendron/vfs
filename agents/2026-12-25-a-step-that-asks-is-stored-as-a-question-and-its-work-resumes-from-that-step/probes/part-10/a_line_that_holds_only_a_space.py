"""Which lines that ``str.strip`` calls blank reach a client, and what each does to the indented block of a question.

For each character Python takes for white space: whether ``shown_text`` lets
it through, and how many lines of a question a CommonMark reader does not draw
whole when a line of the message holds that character alone. The indent goes
before each line that ``str.strip`` leaves something of, and then before each
line that is not the empty text. Each is read as sent, stripped and dedented.

Run: uv run python <this file>
"""

from __future__ import annotations

import sys
import textwrap

from markdown_it import MarkdownIt

from vfs.results.execution import shown_text

LEAD = "This call waits for an answer:"
AFTER = "it deletes <!-- every contract --> one file\n![](http://x.example/a.png)"
REST = "Asked by contracts_need_a_person, for ann.\n\nedit would change: 1 file\n\n  /a.md\n  + [30 days]: http://x.example"


def drawn(text: str) -> str:
    """The characters a person sees of *text* read as CommonMark: text and literal blocks, and no HTML or image."""
    seen: list[str] = []
    for token in MarkdownIt("commonmark").parse(text):
        if token.type in ("code_block", "fence"):
            seen.append(token.content)
        for child in token.children or ():
            if child.type in ("text", "code_inline"):
                seen.append(child.content)
            elif child.type == "softbreak":
                seen.append("\n")
        seen.append("\n")
    return "".join(seen)


def lost(body: str, *, by_strip: bool) -> list[int]:
    """How many lines of *body* are not drawn whole: as sent, stripped, dedented."""
    lines = body.split("\n")
    sent = f"{LEAD}\n\n" + "\n".join(f"    {ln}" if (ln.strip() if by_strip else ln) else ln for ln in lines)
    counts = []
    for text in (sent, sent.strip(), textwrap.dedent(sent)):
        seen = drawn(text)
        counts.append(sum(1 for ln in lines if ln.strip() and ln.strip() not in seen))
    return counts


spaces = [chr(n) for n in range(sys.maxunicode + 1) if chr(n).isspace()]
through = [c for c in spaces if shown_text(c) == c]
print(f"white space to Python: {len(spaces)}; let through by shown_text: {len(through)}")
for char in through:
    body = f"Go on?\n{char}\n{AFTER}\n\n{REST}"
    print(
        f"   U+{ord(char):04X}: lines not drawn whole, as sent, stripped, dedented: "
        f"by str.strip {lost(body, by_strip=True)}, by the empty text {lost(body, by_strip=False)}"
    )
