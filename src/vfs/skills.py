"""Author Agent Skills as VFS entries.

A :class:`Skill` is the pure, validated value for one Agent Skill — the open
``SKILL.md`` format (https://agentskills.io/specification). It enforces the
spec's naming and length rules at construction, renders the ``SKILL.md``
manifest, and projects to the entry set that materializes the skill under
a caller-chosen container directory:

    Skill(
        name="pdf-processing",
        description="Extract text and fill PDF forms. Use when working with PDFs.",
        instructions="## Steps\\n1. ...",
    ).to_entries(at="/skills")

The skill *directory* is the unit — a plain directory holding a well-formed
``SKILL.md`` manifest at ``<at>/<name>/SKILL.md``, wherever the caller stores
it; its ``SKILL.md`` is a plain indexable file, and any bundled
``scripts``/``references``/``assets`` ride along as further files.
Intermediate directories are materialized by the write chokepoint, so only
the unit directory and the leaf files are emitted here.

A manifest is read back by :func:`manifest_head`, which answers its
``name`` and ``description`` where the text is well-formed, and by
:func:`manifest_faults`, which names each rule a text breaks; both are
one reading of the text, so a listing and a check never disagree.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Final, cast

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator
from yaml.constructor import ConstructorError

from vfs.models import Entry
from vfs.paths import Path, RelativePath

SKILL_MANIFEST = "SKILL.md"

# Constraints from the Agent Skills spec. The name must also match its parent
# directory — free here, since the directory is derived from the name.
NAME_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
NAME_MAX = 64
DESCRIPTION_MAX = 1024
COMPATIBILITY_MAX = 512

# Angle brackets in frontmatter can inject instructions into the system prompt;
# the spec calls them out, so every rendered metadata string rejects them.
_ANGLE_BRACKETS = ("<", ">")

# A frontmatter closes within this many bytes of the text as UTF-8, or the text is no manifest:
# a budget on one untrusted text, far past what a name and a description need.
SKILL_FRONTMATTER_BYTES: Final = 65_536

_FENCE: Final = "---"
_MERGE_TAG: Final = "tag:yaml.org,2002:merge"


class _RefusesMerges:
    """What a PyYAML loader is given to raise at a merge key, ``<<``, before a key of it is copied.

    A merge copies the keys of every mapping it names, so a short text that
    names one mapping many times costs the product of the two. A manifest
    has no use for one. An alias alone copies nothing and is read.
    """

    def flatten_mapping(self, node: Any) -> None:
        for key, _value in node.value:
            if key.tag == _MERGE_TAG:
                raise ConstructorError(None, None, "a manifest holds no merge key", key.start_mark)
        cast("Any", super()).flatten_mapping(node)


# The C loader where PyYAML was built with it, else the pure one; both are safe loaders.
_LOADER: Any = type("_ManifestLoader", (_RefusesMerges, getattr(yaml, "CSafeLoader", yaml.SafeLoader)), {})


# ---------------------------------------------------------------------------
# Skill value
# ---------------------------------------------------------------------------


class SkillResource(BaseModel):
    """One bundled file in a skill, addressed relative to the skill root.

    ``path`` is a forward-slash relative path (``scripts/extract.py``); it never
    leads with ``/`` and never contains ``.``/``..`` segments, so it cannot
    escape the skill directory when joined onto the root.
    """

    model_config = ConfigDict(frozen=True)

    path: RelativePath
    content: str


class Skill(BaseModel):
    """A pure, validated Agent Skill — renders ``SKILL.md`` and projects to entries.

    Construction enforces the spec: ``name`` matches the naming grammar and is
    1-64 characters; ``description`` is 1-1024 characters; ``compatibility`` is
    1-512; none is blank; and no frontmatter string carries an angle bracket. A frozen
    value object — never bound to storage. ``instructions`` is the Markdown body
    (optional but recommended); ``resources`` are bundled files.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    description: str
    instructions: str = ""
    license: str | None = None
    compatibility: str | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    resources: tuple[SkillResource, ...] = Field(default_factory=tuple)

    # --- Construction validation --------------------------------------------

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        if not (1 <= len(value) <= NAME_MAX) or NAME_PATTERN.fullmatch(value) is None:
            msg = (
                f"name must be 1-{NAME_MAX} chars of lowercase letters, digits, and single "
                f"hyphens (no leading/trailing/consecutive hyphens): {value!r}"
            )
            raise ValueError(msg)
        return value

    @field_validator("description")
    @classmethod
    def _check_description(cls, value: str) -> str:
        if not (1 <= len(value) <= DESCRIPTION_MAX):
            msg = f"description must be 1-{DESCRIPTION_MAX} characters, got {len(value)}"
            raise ValueError(msg)
        return value

    @field_validator("compatibility")
    @classmethod
    def _check_compatibility(cls, value: str | None) -> str | None:
        if value is not None and len(value) > COMPATIBILITY_MAX:
            msg = f"compatibility must be at most {COMPATIBILITY_MAX} characters, got {len(value)}"
            raise ValueError(msg)
        return value

    @field_validator("description", "license", "compatibility")
    @classmethod
    def _reject_blank(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None and not value.strip():
            msg = f"{info.field_name} must not be blank"
            raise ValueError(msg)
        return value

    @field_validator("description", "license", "compatibility")
    @classmethod
    def _no_angle_brackets(cls, value: str | None, info: ValidationInfo) -> str | None:
        if value is not None:
            _reject_angle_brackets(value, info.field_name or "field")
        return value

    @field_validator("metadata")
    @classmethod
    def _metadata_no_angle_brackets(cls, value: dict[str, str]) -> dict[str, str]:
        for key, val in value.items():
            _reject_angle_brackets(key, "metadata key")
            _reject_angle_brackets(val, "metadata value")
        return value

    @model_validator(mode="after")
    def _validate_resources(self) -> Skill:
        """Resources must not shadow the manifest, and their paths must be distinct.

        Paths are already canonical ``RelativePath`` values, so ``scripts//x`` and
        ``scripts/x`` collide as the same resource and are rejected, not silently
        last-writer-wins at materialization.
        """
        seen: set[str] = set()
        for resource in self.resources:
            if resource.path == SKILL_MANIFEST:
                msg = f"resource path collides with the manifest file {SKILL_MANIFEST!r}"
                raise ValueError(msg)
            if resource.path in seen:
                msg = f"duplicate resource path: {resource.path!r}"
                raise ValueError(msg)
            seen.add(resource.path)
        return self

    # --- Rendering and projection -------------------------------------------

    def render_manifest(self) -> str:
        """Render the ``SKILL.md`` text: YAML frontmatter then the Markdown body.

        Only populated fields appear, in spec order; the body is omitted when
        blank. Angle brackets are re-screened here, not only at construction: a
        frozen model's ``metadata`` dict stays mutable, so the guard is
        re-applied at the render sink.
        """
        for label, value in (
            ("name", self.name),
            ("description", self.description),
            ("license", self.license),
            ("compatibility", self.compatibility),
        ):
            if value is not None:
                _reject_angle_brackets(value, label)
        for meta_key, meta_value in self.metadata.items():
            _reject_angle_brackets(meta_key, "metadata key")
            _reject_angle_brackets(meta_value, "metadata value")

        front: dict[str, object] = {"name": self.name, "description": self.description}
        if self.license is not None:
            front["license"] = self.license
        if self.compatibility is not None:
            front["compatibility"] = self.compatibility
        if self.metadata:
            front["metadata"] = dict(self.metadata)

        dumped = yaml.safe_dump(front, sort_keys=False, default_flow_style=False, allow_unicode=True).rstrip("\n")
        manifest = f"---\n{dumped}\n---\n"
        body = self.instructions.strip("\n")
        if body:
            manifest += f"\n{body}\n"
        return manifest

    def to_entries(self, *, at: str) -> list[Entry]:
        """Project to the entries that create this skill beneath *at*, unit directory first.

        *at* is the caller-chosen container directory, validated and normalized
        through :class:`~vfs.paths.Path`. The unit is ``<at>/<name>`` with
        ``kind="directory"``; the ``SKILL.md`` manifest — carrying the name and
        ``description`` in its frontmatter — and every bundled resource are
        ordinary indexable files under it.
        """
        root = Path(at).joinpath(self.name)
        entries = [
            Entry(path=root, kind="directory"),
            Entry(path=root.joinpath(SKILL_MANIFEST), kind="file", content=self.render_manifest()),
        ]
        for resource in self.resources:
            entry_path = root.joinpath(resource.path)
            if not entry_path.startswith(root + "/"):
                msg = f"resource {resource.path!r} escapes the skill directory: {entry_path}"
                raise ValueError(msg)
            entries.append(Entry(path=entry_path, kind="file", content=resource.content))
        return entries


# ---------------------------------------------------------------------------
# Reading a manifest
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ManifestHead:
    """What a listing reads of a well-formed manifest: its ``name`` and its ``description``."""

    name: str
    description: str


@dataclass(frozen=True)
class ManifestFault:
    """One rule a manifest breaks: the ``field`` it is of, a stable ``code``, and fixed words.

    ``message`` holds no text of the manifest: its fixed words, a count,
    a line number, and the name of the directory the caller gave.
    """

    field: str
    code: str
    message: str


_TOO_LONG: Final = ManifestFault("frontmatter", "too_long", f"does not close within {SKILL_FRONTMATTER_BYTES:,} bytes")


def manifest_head(text: str) -> ManifestHead | None:
    """The ``name`` and ``description`` of *text* where it is a well-formed manifest, else ``None``.

    Well-formed means: the first line is ``---``; a later whole line ``---``
    closes the frontmatter within :data:`SKILL_FRONTMATTER_BYTES` of the
    text as UTF-8; the frontmatter is a YAML mapping, and holds no merge
    key, ``<<``, at any depth; ``name`` is text of
    lower-case letters, digits and single hyphens, at most 64 characters;
    ``description`` is text, not blank, at most 1,024 characters; and
    neither holds an angle bracket. A carriage return before a line feed
    is not part of a line, a byte-order mark is refused, of a repeated key
    the last is read, and no other key is read. It raises nothing.
    """
    head, faults = _read_manifest(text, directory=None, size_bytes=None)
    return head if not faults else None


def manifest_faults(
    text: str, *, directory: str | None = None, size_bytes: int | None = None
) -> tuple[ManifestFault, ...]:
    """Every rule *text* breaks as a manifest, in a fixed order; empty exactly where :func:`manifest_head` answers.

    *directory* is the name of the directory that holds the manifest, and
    the manifest's ``name`` must equal it; ``""`` is the root, which has
    no name, and ``None`` judges no directory. A fault of the file or of
    the frontmatter ends the reading and is the one answered, but for the
    root's, which stands beside the faults of the fields; the faults of
    ``name`` and of ``description`` are answered together. *size_bytes*
    is the size of the whole body where *text* is its first bytes: a
    frontmatter that does not close in a text cut from a body longer
    than :data:`SKILL_FRONTMATTER_BYTES` is too long, not unclosed.
    """
    _head, faults = _read_manifest(text, directory=directory, size_bytes=size_bytes)
    return faults


def frontmatter_unclosed(text: str) -> bool:
    """Whether *text* opens a frontmatter and holds no line that closes it.

    It reads the fences alone and parses no YAML, so a program can tell from
    the first bytes of a long body whether more of the body must be read.
    """
    located = _frontmatter(text, 0)
    return isinstance(located, ManifestFault) and located.code in ("not_closed", "too_long")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _reject_angle_brackets(value: str, label: str) -> None:
    """Reject angle brackets in a frontmatter string — a prompt-injection vector."""
    if any(ch in value for ch in _ANGLE_BRACKETS):
        msg = f"{label} must not contain angle brackets (prompt-injection risk)"
        raise ValueError(msg)


def _read_manifest(
    text: str, *, directory: str | None, size_bytes: int | None
) -> tuple[ManifestHead | None, tuple[ManifestFault, ...]]:
    """One reading of *text*: the head where no field is at fault, and every fault found."""
    if text.startswith("\ufeff"):
        return None, (ManifestFault("file", "byte_order_mark", "begins with a byte-order mark; remove it"),)
    located = _frontmatter(text, max(_size(text), size_bytes or 0))
    if isinstance(located, ManifestFault):
        return None, (located,)
    try:
        front = yaml.load(located, Loader=_LOADER)
    except Exception as exc:  # a loader raises far past YAMLError on hostile text: recursion, value errors
        return None, (_not_yaml(exc, located),)
    if not isinstance(front, dict):
        return None, (ManifestFault("frontmatter", "not_a_mapping", "must be lines of `key: value`"),)
    rooted = [ManifestFault("file", "no_directory", "is at `/`, which has no name a skill can take")]
    faults = [*(rooted if directory == "" else ()), *_name_faults(front, directory), *_description_faults(front)]
    if any(fault.field in ("name", "description") for fault in faults):
        return None, tuple(faults)
    return ManifestHead(name=front["name"], description=front["description"]), tuple(faults)


def _frontmatter(text: str, size: int) -> str | ManifestFault:
    """The frontmatter's lines with their carriage returns cut, or the fault that it is not there."""
    lines = text.split("\n")
    if lines[0].removesuffix("\r") != _FENCE:
        return ManifestFault("frontmatter", "not_opened", "the first line must be `---`")
    spent = _size(lines[0]) + 1
    # The last piece of a split ends with no line feed, so it is no whole line and closes nothing.
    for index, line in enumerate(lines[1:-1], start=1):
        spent += _size(line) + 1
        if spent > SKILL_FRONTMATTER_BYTES:
            return _TOO_LONG
        if line.removesuffix("\r") == _FENCE:
            return "\n".join(part.removesuffix("\r") for part in lines[1:index])
    if size > SKILL_FRONTMATTER_BYTES:
        return _TOO_LONG
    return ManifestFault("frontmatter", "not_closed", "no line `---` closes it")


def _size(text: str) -> int:
    """The bytes of *text* as UTF-8, a lone surrogate, which no loader reads, counted as three."""
    return len(text.encode("utf-8", "surrogatepass"))


def _not_yaml(exc: Exception, front: str) -> ManifestFault:
    """The loader's fault as a line number alone: its words differ between loaders and can quote the text.

    The line is counted in line feeds up to the loader's place, since the loader also breaks lines at
    U+0085, U+2028 and U+2029, which no manifest line ends at.
    """
    mark = getattr(exc, "problem_mark", None) or getattr(exc, "context_mark", None)
    if mark is None:
        return ManifestFault("frontmatter", "not_yaml", "is not valid YAML")
    # Counted from 0 within the frontmatter, which begins on the manifest's second line.
    line = front[: mark.index].count("\n") + 2
    return ManifestFault("frontmatter", "not_yaml", f"is not valid YAML, near line {line}")


def _name_faults(front: dict[Any, Any], directory: str | None) -> list[ManifestFault]:
    if "name" not in front:
        return [ManifestFault("name", "missing", "is missing")]
    name = front["name"]
    if not isinstance(name, str):
        return [ManifestFault("name", "not_text", "must be text; put the value in quotes")]
    faults = []
    if len(name) > NAME_MAX:
        faults.append(ManifestFault("name", "too_long", f"is {len(name)} characters; at most {NAME_MAX}"))
    if NAME_PATTERN.fullmatch(name) is None:
        faults.append(ManifestFault("name", "bad_characters", "must be lower-case letters, digits and single hyphens"))
    if directory and name != directory:
        faults.append(ManifestFault("name", "not_the_directory", f"must be the name of its directory, `{directory}`"))
    return faults


def _description_faults(front: dict[Any, Any]) -> list[ManifestFault]:
    if "description" not in front:
        return [ManifestFault("description", "missing", "is missing")]
    description = front["description"]
    if not isinstance(description, str):
        return [ManifestFault("description", "not_text", "must be text; put the value in quotes")]
    faults = []
    if not description.strip():
        faults.append(ManifestFault("description", "blank", "is blank"))
    if len(description) > DESCRIPTION_MAX:
        words = f"is {len(description)} characters; at most {DESCRIPTION_MAX:,}"
        faults.append(ManifestFault("description", "too_long", words))
    if any(char in description for char in _ANGLE_BRACKETS):
        faults.append(ManifestFault("description", "angle_bracket", "holds `<` or `>`; remove them"))
    return faults
