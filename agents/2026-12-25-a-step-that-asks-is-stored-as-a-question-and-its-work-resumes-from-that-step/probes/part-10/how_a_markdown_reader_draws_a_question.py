"""What a client that reads a question's message as Markdown draws, for three ways to write the message.

The three are the interrupt's text as it stands, the text with only its
preview indented by four spaces, and a fixed first line with the whole text
indented beneath it. Each is drawn by a CommonMark reader as sent, after the
client strips it, and after the client removes a common indent. A line counts
as drawn whole when its characters stand in the text a person would see.

Run: uv run python <this file>
"""

from __future__ import annotations

import textwrap

from markdown_it import MarkdownIt

LEAD = "This call waits for an answer:"
ASKED = "Asked by contracts_need_a_person, for ann."
PREVIEW = """edit would change: 1 file

  /contracts/acme.md
  - Payment is due in 30 days.
  + [30 days]: http://x.example
  + ![](http://x.example/a.png)
  + # not *a* heading <b>x</b>
  + \tafter a tab
  +
  + ```
  + <!-- the rest"""
MESSAGES = {
    "a plain message": "A change to a contract needs a person.",
    "a message whose second line opens a comment": "The connected server srv asks: go on?\n<!-- hidden from here",
    "a message that opens a comment": "<!-- hidden from here",
    "a message that ends in a list": "Two things:\n\n- one\n- two",
}


def indented(text: str) -> str:
    """*text* with four spaces before each line that is not blank."""
    return "\n".join(f"    {line}" if line.strip() else line for line in text.split("\n"))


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


def lost(sent: str, body: str) -> list[str]:
    """The lines of *body* that are not drawn whole when *sent* is what the client reads."""
    seen = drawn(sent)
    return [line.strip() for line in body.split("\n") if line.strip() and line.strip() not in seen]


for label, message in MESSAGES.items():
    body = f"{message}\n\n{ASKED}\n\n{PREVIEW}"
    lines = sum(1 for line in body.split("\n") if line.strip())
    print(f"{label}: {lines} lines")
    ways = {
        "as it stands": body,
        "the preview alone indented": f"{message}\n\n{ASKED}\n\n{indented(PREVIEW)}",
        "the whole indented, no first line": indented(body),
        "a fixed first line, the whole indented": f"{LEAD}\n\n{indented(body)}",
    }
    for way, sent in ways.items():
        for reads, text in (("as sent", sent), ("stripped", sent.strip()), ("dedented", textwrap.dedent(sent))):
            gone = lost(text, body)
            print(f"   {way}, {reads}: {len(gone)} lines not drawn whole{'; ' + repr(gone[:3]) if gone else ''}")
