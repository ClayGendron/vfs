"""Probe 3: check scripts/docs_export.py + griffe rendering of param()-based Step dataclasses & Policy/Decision."""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

import griffe

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "scripts"))
import docs_export  # noqa: E402

SAMPLE_STEPS = '''"""Step classes."""
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

def param(kind: str, *, name: str | None = None, required: bool = False, nullable: bool = True, default: Any = None, doc: str = "") -> Any:
    return field(default=default)

def _targets() -> Any:
    return param("path_seq", name="paths", doc="batch form")

@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Line:
    """One shell line."""
    text: str
    cwd: str

@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Step:
    """Base step."""
    verb: ClassVar[str]
    authority: str
    via: Line | None = None
    paths: tuple[str, ...] = field(init=False)
    subtree: bool = field(init=False)

    def touches(self, path: str) -> bool:
        """Whether this step reaches path."""
        return True

@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class Mutation(Step):
    """A step that changes state."""

@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class EditStep(Mutation):
    """An edit that is about to run."""
    verb: ClassVar[str] = "edit"
    path: str | None = param("path", doc="the file to edit")
    old: str | None = param("str", doc="text to find")
    targets: tuple[str, ...] | None = _targets()
    replace_all: bool = param("bool", nullable=False, default=False, doc="replace every match")

@dataclass(frozen=True, slots=True, kw_only=True, repr=False)
class ChmodStep(Mutation):
    """A chmod that is about to run."""
    verb: ClassVar[str] = "chmod"
    path: str | None = param("path", doc="the file")
    targets: tuple[str, ...] | None = _targets()
    executable: bool = param("bool", required=True, nullable=False, doc="the bit")
'''

SAMPLE_DECISIONS = '''"""Policy and Decision."""
from __future__ import annotations
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import overload
from samplepkg.steps import Step

@dataclass(frozen=True, slots=True)
class Decision:
    """Allow or deny."""
    allowed: bool
    reason: str | None = None

    @classmethod
    def allow(cls) -> Decision:
        """Allow the step."""
        return cls(allowed=True)

    @classmethod
    def deny(cls, reason: str) -> Decision:
        """Deny the step."""
        return cls(allowed=False, reason=reason)

@dataclass(frozen=True, slots=True)
class Policy:
    """A registered policy."""
    function: Callable[[Step], Awaitable[Decision]]
    name: str
    timeout: float = 10.0
    covers: frozenset[type[Step]] = frozenset()

@overload
def policy(fn: Callable[[Step], Awaitable[Decision]], /) -> Policy: ...
@overload
def policy(*, name: str | None = None, timeout: float = 10.0) -> Callable[[Callable[[Step], Awaitable[Decision]]], Policy]: ...
def policy(fn: Callable[[Step], Awaitable[Decision]] | None = None, /, *, name: str | None = None, timeout: float = 10.0) -> Any:
    """Mark an async function as a policy."""
    return None
'''

SAMPLE_INIT = '''from samplepkg.decisions import Decision, Policy, policy
from samplepkg.steps import ChmodStep, EditStep, Line, Mutation, Step

__all__ = ["ChmodStep", "Decision", "EditStep", "Line", "Mutation", "Policy", "Step", "policy"]
'''


def main() -> None:
    print("=== 1. CHECK ALL TYPES REFERENCED BY 3A.2/3A.3 AGAINST vfs.__all__ ===")
    import vfs

    exported = set(vfs.__all__)
    needed_domain_types = [
        "Path",
        "Vid",
        "ByteRange",
        "Entry",
        "EditOperation",
        "Edge",
        "TwoPathOperation",
        "Op",
        "Authority",
        "CaseMode",
        "GrepOutputMode",
        "ObjectKind",
        "GrantLevel",
        "Posture",
    ]
    missing = [t for t in needed_domain_types if t not in exported]
    print(f"  vfs.__all__ count today: {len(exported)}")
    print(f"  domain types missing from vfs.__all__: {missing}")

    print("\n=== 2. GRIFFE + docs_export.py ON param()-BASED DATACLASSES ===")
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "src"
        pkg = src / "samplepkg"
        pkg.mkdir(parents=True)
        (pkg / "__init__.py").write_text(SAMPLE_INIT)
        (pkg / "steps.py").write_text(SAMPLE_STEPS)
        (pkg / "decisions.py").write_text(SAMPLE_DECISIONS)

        docs = Path(tmp) / "docs"
        api_dir = docs / "reference" / "python-api"
        api_dir.mkdir(parents=True)
        (api_dir / "steps.md").write_text(
            "# Steps\n\n::: samplepkg.Step\n::: samplepkg.Mutation\n::: samplepkg.Line\n"
            "::: samplepkg.EditStep\n::: samplepkg.ChmodStep\n"
        )
        (api_dir / "policies.md").write_text(
            "# Policies\n\n::: samplepkg.policy\n::: samplepkg.Policy\n::: samplepkg.Decision\n"
        )

        exported_data = docs_export.export(src, docs, package="samplepkg")
        for name in ["Step", "EditStep", "ChmodStep", "Decision", "Policy", "policy"]:
            obj = exported_data["objects"][name]
            print(f"\n  [{name}] kind={obj['kind']} sig={obj['signature']!r} bases={obj['bases']}")
            for m in obj["members"]:
                print(f"    member {m['name']:14s} kind={m['kind']:9s} ann={m['annotation']!r} val={m['value']!r} sig={m['signature']!r}")

    print("\n=== 3. CHECK REAL docs_export ON LIVE REPO TODAY ===")
    live = docs_export.export(REPO / "src", REPO / "documentation", package="vfs")
    print(f"  live export succeeded: {len(live['names'])} names, {len(live['glossary'])} glossary terms")
    page_counts: dict[str, int] = {}
    for name, pages in docs_export.api_blocks(REPO / "documentation", "vfs").items():
        for p in pages:
            page_counts[p] = page_counts.get(p, 0) + 1
    top_pages = sorted(page_counts.items(), key=lambda kv: -kv[1])[:5]
    print(f"  largest API pages today: {top_pages}")
    print(f"  Policy glossary entry types: {live['glossary']['Policy']['types']}")
    print(f"  Step glossary entry types: {live['glossary']['Step']['types']}")


if __name__ == "__main__":
    main()
