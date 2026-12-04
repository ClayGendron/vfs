"""Decisions 1 to 4 applied as text edits to ``src/vfs/authority.py``, written to a temporary file and loaded.

Used by the other probes in this folder. ``applied(path)`` returns the changed source; ``load(text, name)`` imports a
source text as a module. The module imports only the standard library, so no build of vfs is needed.
"""

from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path
from types import ModuleType

EDITS = (
    ("from dataclasses import dataclass, field", "from dataclasses import KW_ONLY, InitVar, dataclass, field"),
    (
        "@dataclass(frozen=True, slots=True)\nclass Authority:",
        '_DOOR: Final = object()\n_DOORS: Final = ("Authority.of", "Authority.on_behalf_of", "Authority.system", '
        '"Authority.anonymous")\n\n\n@dataclass(frozen=True, slots=True)\nclass Authority:',
    ),
    (
        "    source_identity: str | None = None\n\n    def __post_init__(self) -> None:\n",
        "    source_identity: str | None = None\n    _: KW_ONLY\n    door: InitVar[object] = None\n\n"
        "    def __post_init__(self, door: object) -> None:\n"
        "        if door is not _DOOR:\n"
        "            msg = f\"an Authority is built through a door, never by its constructor: {', '.join(_DOORS)}\"\n"
        "            raise TypeError(msg)\n",
    ),
    (
        "source_identity=source_identity,\n        )",
        "source_identity=source_identity,\n            door=_DOOR,\n        )",
    ),
    ('provenance="system")', 'provenance="system", door=_DOOR)'),
    ('actor=nobody, provenance="constructed")', 'actor=nobody, provenance="constructed", door=_DOOR)'),
)


def applied(path: str | Path) -> str:
    text = Path(path).read_text()
    for old, new in EDITS:
        assert old in text, old
        text = text.replace(old, new)
    assert text.count("door=_DOOR") == 4
    return text


def load(text: str, name: str) -> ModuleType:
    folder = Path(tempfile.mkdtemp())
    (folder / f"{name}.py").write_text(text)
    spec = importlib.util.spec_from_file_location(name, folder / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module
