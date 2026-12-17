"""Hold the page that states the format of a skill to the words the check prints and to the reader it states."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

from vfs.skills import SKILL_FRONTMATTER_BYTES, manifest_faults

PAGE: Final = Path(__file__).resolve().parents[2] / "documentation" / "reference" / "skill-format.md"

# One text for each fault the reading answers, judged against a directory named `x`.
_TEXTS: Final = (
    "\ufeff---\nname: x\ndescription: d\n---\n",
    "name: x\n",
    "---\nname: x\n",
    "---\nname: x\ndescription: d\nk: " + "p" * SKILL_FRONTMATTER_BYTES + "\n---\n",
    "---\nname: [x\n---\n",
    "---\n- x\n---\n",
    "---\ndescription: d\n---\n",
    "---\nname: 1\ndescription: d\n---\n",
    "---\nname: " + "a" * 65 + "\ndescription: d\n---\n",
    "---\nname: X_y\ndescription: d\n---\n",
    "---\nname: y\n---\n",
    "---\nname: x\ndescription: [d]\n---\n",
    "---\nname: x\ndescription: ' '\n---\n",
    "---\nname: x\ndescription: " + "d" * 1_025 + "\n---\n",
    "---\nname: x\ndescription: a <b>\n---\n",
)

# What the program prints of the path itself, beside the faults of the text.
_PATH_WORDS: Final = (
    "is not named SKILL.md",
    "holds no SKILL.md",
    "is not text; write it as text",
    "is beneath /tmp, where no skill is kept",
    "is not where a skill is kept",
)


def _as_the_page_writes(message: str) -> str:
    """A fault's words with its count, its line and its directory as the page's placeholders."""
    message = re.sub(r"near line \d+", "near line `N`", message)
    message = re.sub(r"^is \d+ characters", "is `N` characters", message)
    return message.replace("`x`", "`` `NAME` ``")


def test_the_page_holds_the_words_of_every_fault() -> None:
    page = PAGE.read_text()
    faults = [fault for text in _TEXTS for fault in manifest_faults(text, directory="x")]
    faults += list(manifest_faults("---\nname: x\ndescription: d\n---\n", directory=""))
    codes = {(fault.field, fault.code) for fault in faults}
    assert len(codes) == 17, sorted(codes)
    for fault in faults:
        assert f"| `{fault.field}` | {_as_the_page_writes(fault.message)} |" in page, fault
    for words in _PATH_WORDS:
        assert f"| `file` | {words} |" in page, words
    [example] = re.findall(r"```markdown\n(.*?)```", page, flags=re.DOTALL)
    assert manifest_faults(example, directory="quarterly-report") == ()
