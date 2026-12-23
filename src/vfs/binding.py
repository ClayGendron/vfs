"""Pure schema-driven word binder turning ``exec`` words into a JSON argument object.

Given a JSON Schema's top-level ``properties`` and ``required`` list, this
module builds a :class:`BindingTable` once and binds command-line words and
connected-input presence into one JSON object (plus any ``@path`` file-read
requests) or one usage refusal. It imports no other ``vfs`` module, performs no
I/O, and never prints a refused argument value. A caller that bounds what JSON
may be parsed hands its own check in as ``before_parse``.
"""

from __future__ import annotations

import base64
import binascii
import json
import math
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NamedTuple, NoReturn

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence
    from typing import TypeAlias

    BeforeParse: TypeAlias = Callable[[str], None]

PropKind = Literal["enum", "base64", "string", "integer", "number", "boolean", "array", "json"]
StdinKind = Literal["string", "base64", "array", "object"]

# Option names reserved for the tool harness itself; properties of these names have no option.
RESERVED_OPTIONS: Final[frozenset[str]] = frozenset({"help", "json"})

# Manual line shown after Usage: where no stdin= parameter is pinned and a required argument can take input.
INPUT_HINT_LINE: Final = (
    "Input: bound to the one required argument the words leave unset, where it is text, base64, an array or an object."
)

# Grammar for usable option names and alias split boundaries.
_USABLE_NAME_RE: Final = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_-]*\Z", re.ASCII)
_ALIAS_BOUNDARY_RE: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", re.ASCII)

# The longest unknown option a refusal names by its text; a longer one is named by its place.
_NAMED_OPTION_CHARS: Final = 200

# JSON number grammar patterns.
_INTEGER_RE: Final = re.compile(r"\A-?(?:0|[1-9][0-9]*)\Z", re.ASCII)
_NUMBER_RE: Final = re.compile(r"\A-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)

# How a word that is a JSON object or array begins.
_OPENS_CONTAINER_RE: Final = re.compile(r"[ \t\n\r]*+[\[{]")

# The types of a union that admit an object or an array.
_CONTAINER_TYPES: Final[frozenset[str]] = frozenset({"array", "object", "*"})

# Fast URL-safe to standard base64 character translation table.
_URL_B64_TO_STD: Final = str.maketrans("-_", "+/")

# Rows whose required properties can be filled by positional operands.
_OPERAND_KINDS: Final[frozenset[PropKind]] = frozenset({"string", "base64", "integer", "number", "enum"})


# ---------------------------------------------------------------------------
# Public binding types
# ---------------------------------------------------------------------------


class OptionTarget(NamedTuple):
    """One registered option spelling pointing at its property name and polarity."""

    prop_name: str
    is_negation: bool


@dataclass(frozen=True, slots=True)
class ValueSpec:
    """Normalized binding row for one property or array item schema."""

    kind: PropKind
    enum_values: tuple[Any, ...] = ()
    union_types: frozenset[str] | None = None
    object_only: bool = False
    null_only: bool = False
    nullable: bool = False
    item_spec: ValueSpec | None = None


@dataclass(frozen=True, slots=True)
class PropertyBinding:
    """Compiled option spellings, operand role, and stdin eligibility for one top-level property."""

    name: str
    spec: ValueSpec
    required: bool
    exact_option: str | None
    alias_option: str | None
    negations: tuple[str, ...]
    display_option: str | None
    display_negation: str | None
    takes_operand: bool
    takes_trailing_operands: bool
    stdin_kind: StdinKind | None
    json_only: bool


@dataclass(frozen=True, slots=True)
class FileReadRequest:
    """One ``@path`` option value deferred to the caller's ``stat`` + ranged ``read``."""

    prop_name: str
    option_label: str
    raw_path: str
    as_base64: bool


@dataclass(frozen=True, slots=True)
class BindJson:
    """Call spelled as ``--json <object>`` or ``--json -``."""

    from_stdin: bool
    text: str


@dataclass(frozen=True, slots=True)
class BoundWords:
    """Words bound to top-level values, ordered ``@path`` reads, and optional stdin target."""

    values: dict[str, Any]
    file_reads: tuple[FileReadRequest, ...]
    stdin_target: PropertyBinding | None


@dataclass(frozen=True, slots=True)
class BindRefusal:
    """Grammar or connected-input refusal carrying a secret-free reason and full usage stderr."""

    reason: str
    stderr: str


# ---------------------------------------------------------------------------
# Compiled binding table and entry points
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class BindingTable:
    """Immutable option and operand table built once from a tool's JSON Schema."""

    tool_name: str
    properties: Mapping[str, PropertyBinding]
    required: tuple[str, ...]
    stdin_property: str | None
    option_map: Mapping[str, OptionTarget]
    usage_line: str
    option_labels: Mapping[str, str]

    @classmethod
    def from_schema(
        cls,
        tool_name: str,
        schema: Mapping[str, Any],
        *,
        stdin_property: str | None = None,
    ) -> BindingTable:
        """Compile a :class:`BindingTable` from *schema*'s top-level ``properties`` and ``required``."""
        defs = _collect_defs(schema)
        raw_props = schema.get("properties")
        prop_schemas: dict[str, Mapping[str, Any]] = (
            {k: v for k, v in raw_props.items() if isinstance(k, str) and isinstance(v, Mapping)}
            if isinstance(raw_props, Mapping)
            else {}
        )

        raw_req = schema.get("required")
        req_list: list[str] = []
        req_seen: set[str] = set()
        if isinstance(raw_req, list):
            for name in raw_req:
                if isinstance(name, str) and name in prop_schemas and name not in req_seen:
                    req_list.append(name)
                    req_seen.add(name)
        required = tuple(req_list)
        last_required = required[-1] if required else None

        specs = {
            name: _classify_schema(prop_schema, defs, allow_array=True) for name, prop_schema in prop_schemas.items()
        }
        spellings = _resolve_spellings(specs)

        bindings: dict[str, PropertyBinding] = {}
        option_map: dict[str, OptionTarget] = {}
        option_labels: dict[str, str] = {}
        usage_tokens: list[str] = [tool_name]

        for name, spec in specs.items():
            is_req = name in req_seen
            exact_opt = spellings.exact.get(name)
            alias_opt = spellings.alias.get(name)
            negations = spellings.negations.get(name, ())
            display_opt = alias_opt or exact_opt
            display_neg = _pick_display_negation(display_opt, negations)
            takes_op = is_req and spec.kind in _OPERAND_KINDS
            takes_trailing = is_req and spec.kind == "array" and name == last_required
            stdin_kind = _stdin_kind_for(spec)
            json_only = exact_opt is None and alias_opt is None and not takes_op and not takes_trailing

            bindings[name] = PropertyBinding(
                name=name,
                spec=spec,
                required=is_req,
                exact_option=exact_opt,
                alias_option=alias_opt,
                negations=negations,
                display_option=display_opt,
                display_negation=display_neg,
                takes_operand=takes_op,
                takes_trailing_operands=takes_trailing,
                stdin_kind=stdin_kind,
                json_only=json_only,
            )
            if exact_opt is not None:
                option_map[exact_opt] = OptionTarget(name, False)
            if alias_opt is not None:
                option_map[alias_opt] = OptionTarget(name, False)
            for neg in negations:
                option_map[neg] = OptionTarget(name, True)
            if display_opt is not None:
                option_labels[name] = display_opt

        if stdin_property is not None:
            stdin_prop = bindings.get(stdin_property)
            if stdin_prop is None or stdin_prop.stdin_kind is None:
                msg = (
                    f"tool {tool_name!r}: stdin parameter {stdin_property!r} "
                    "must be a string, base64 string, array, or object"
                )
                raise TypeError(msg)

        for req_name in required:
            binding = bindings[req_name]
            if binding.takes_operand:
                usage_tokens.append(f"<{req_name}>")
            elif binding.takes_trailing_operands:
                usage_tokens.append(f"<{req_name}>...")
        usage_tokens.append("[options]")

        return cls(
            tool_name=tool_name,
            properties=MappingProxyType(bindings),
            required=required,
            stdin_property=stdin_property,
            option_map=MappingProxyType(option_map),
            usage_line="Usage: " + " ".join(usage_tokens),
            option_labels=MappingProxyType(option_labels),
        )

    def format_refusal(self, reason: str) -> BindRefusal:
        """Build a secret-free :class:`BindRefusal` with the usage line and ``--help`` hint."""
        stderr = f"{self.tool_name}: {reason}\n{self.usage_line}\nRun '{self.tool_name} --help' for details.\n"
        return BindRefusal(reason=reason, stderr=stderr)


def alias_of(name: str) -> str:
    """Return the lowercase hyphenated alias for *name* by splitting camelCase and acronyms."""
    return _ALIAS_BOUNDARY_RE.sub("-", name).replace("_", "-").lower()


def bind_words(
    table: BindingTable,
    words: Sequence[str],
    *,
    stdin_connected: bool,
    before_parse: BeforeParse | None = None,
) -> BoundWords | BindJson | BindRefusal:
    """Bind command-line *words* and *stdin_connected* against *table* into values or one refusal.

    *before_parse* is called once with each word about to be parsed as a JSON object or array, the only words
    that grow when parsed. What it raises leaves this call, with that word unparsed.
    """
    if words and words[0] == "--json":
        return _bind_json_words(table, words, stdin_connected=stdin_connected)

    parsed = _parse_options_and_operands(table, words, before_parse)
    if isinstance(parsed, BindRefusal):
        return parsed

    bound_ops = _bind_operands(table, parsed, before_parse)
    if isinstance(bound_ops, BindRefusal):
        return bound_ops

    stdin_target: PropertyBinding | None = None
    if stdin_connected:
        stdin_target = _waiting_stdin_property(table, parsed.set_props)
        if stdin_target is None:
            return table.format_refusal(_unread_input_reason(table, parsed))

    return BoundWords(values=parsed.values, file_reads=tuple(parsed.file_reads), stdin_target=stdin_target)


def words_take_stdin(table: BindingTable, words: Sequence[str], *, before_parse: BeforeParse | None = None) -> bool:
    """Return whether *words* accept connected stdin (either ``--json -`` or a waiting input property)."""
    if words and words[0] == "--help":
        return False
    bound = bind_words(table, words, stdin_connected=True, before_parse=before_parse)
    if isinstance(bound, BindJson):
        return bound.from_stdin
    if isinstance(bound, BoundWords):
        return bound.stdin_target is not None
    return False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


class _Spellings(NamedTuple):
    """Resolved exact options, kept aliases, and kept boolean negations per property."""

    exact: dict[str, str]
    alias: dict[str, str]
    negations: dict[str, tuple[str, ...]]


class _ParsedOptions(NamedTuple):
    """Intermediate state after scanning options and collecting positional operands."""

    values: dict[str, Any]
    set_props: set[str]
    array_options: dict[str, list[Any]]
    file_reads: list[FileReadRequest]
    operands: list[tuple[int, str]]
    operand_positions: dict[str, int]


class _ParsedJson(NamedTuple):
    """One strictly parsed RFC 8259 JSON value."""

    value: Any


class _Converted(NamedTuple):
    """One successfully converted word value."""

    value: Any


class _ConvertError(NamedTuple):
    """One secret-free word conversion failure reason."""

    reason: str


def _bind_json_words(
    table: BindingTable,
    words: Sequence[str],
    *,
    stdin_connected: bool,
) -> BindJson | BindRefusal:
    """Handle calls beginning with the reserved ``--json`` word."""
    if len(words) == 1:
        return table.format_refusal("option --json requires a value")
    if len(words) > 2:
        return table.format_refusal("--json cannot be combined with other words")
    if words[1] == "-":
        if not stdin_connected:
            return table.format_refusal("--json - requires connected input")
        return BindJson(from_stdin=True, text="")
    if stdin_connected:
        return table.format_refusal("standard input was not read")
    return BindJson(from_stdin=False, text=words[1])


def _parse_options_and_operands(
    table: BindingTable, words: Sequence[str], before_parse: BeforeParse | None
) -> _ParsedOptions | BindRefusal:
    """Single-pass scan binding options and recording positional operands in word order."""
    values: dict[str, Any] = {}
    set_props: set[str] = set()
    array_options: dict[str, list[Any]] = {}
    file_reads: list[FileReadRequest] = []
    operands: list[tuple[int, str]] = []
    after_double_dash = False
    prev_bare_bool: tuple[str, PropertyBinding] | None = None

    idx = 0
    total = len(words)
    while idx < total:
        word = words[idx]
        pos = idx + 1

        if not after_double_dash:
            if word == "--":
                after_double_dash = True
                prev_bare_bool = None
                idx += 1
                continue
            if prev_bare_bool is not None and word in ("true", "false"):
                used_opt, bool_prop = prev_bare_bool
                return table.format_refusal(_boolean_value_refusal(used_opt, bool_prop))
            prev_bare_bool = None

            if word == "--json":
                return table.format_refusal("--json cannot be combined with other words")

            if word.startswith("--"):
                has_eq = "=" in word
                head, eq_val = word.split("=", 1) if has_eq else (word, None)
                target = table.option_map.get(head)
                if target is None or (target.is_negation and has_eq):
                    return table.format_refusal(_unknown_option_reason(head, pos))
                prop = table.properties[target.prop_name]

                if prop.spec.kind == "boolean":
                    if target.prop_name in set_props:
                        return table.format_refusal(f"option {head} was given more than once")
                    if target.is_negation:
                        values[target.prop_name] = False
                        prev_bare_bool = (head, prop)
                    elif has_eq:
                        assert eq_val is not None
                        if eq_val == "true":
                            values[target.prop_name] = True
                        elif eq_val == "false":
                            values[target.prop_name] = False
                        else:
                            return table.format_refusal(f"option {head} expects true or false")
                    else:
                        values[target.prop_name] = True
                        prev_bare_bool = (head, prop)
                    set_props.add(target.prop_name)
                    idx += 1
                    continue

                if has_eq:
                    assert eq_val is not None
                    val_word = eq_val
                    idx += 1
                else:
                    if idx + 1 >= total:
                        return table.format_refusal(f"option {head} requires a value")
                    val_word = words[idx + 1]
                    idx += 2

                err = _apply_value_option(
                    prop, head, val_word, values, set_props, array_options, file_reads, before_parse
                )
                if err is not None:
                    return table.format_refusal(err)
                continue

            if word.startswith("-") and word != "-":
                head = word.split("=", 1)[0]
                return table.format_refusal(_unknown_option_reason(head, pos))

        operands.append((pos, word))
        idx += 1

    return _ParsedOptions(values, set_props, array_options, file_reads, operands, operand_positions={})


def _apply_value_option(
    prop: PropertyBinding,
    head: str,
    val_word: str,
    values: dict[str, Any],
    set_props: set[str],
    array_options: dict[str, list[Any]],
    file_reads: list[FileReadRequest],
    before_parse: BeforeParse | None,
) -> str | None:
    """Bind one value-taking option, returning an error reason or ``None``."""
    if prop.spec.kind == "array":
        item_spec = prop.spec.item_spec
        assert item_spec is not None
        converted = _convert_word(item_spec, val_word, before_parse)
        if isinstance(converted, _ConvertError):
            return f"option {head} {converted.reason}"
        array_options.setdefault(prop.name, []).append(converted.value)
        set_props.add(prop.name)
        return None

    if prop.name in set_props:
        return f"option {head} was given more than once"
    set_props.add(prop.name)

    if prop.spec.kind in ("string", "base64") and val_word.startswith("@"):
        if val_word.startswith("@@"):
            converted = _convert_word(prop.spec, val_word[1:], before_parse)
            if isinstance(converted, _ConvertError):
                return f"option {head} {converted.reason}"
            values[prop.name] = converted.value
            return None
        raw_path = val_word[1:]
        if not raw_path:
            return f"option {head} requires a path after @"
        file_reads.append(
            FileReadRequest(
                prop_name=prop.name,
                option_label=head,
                raw_path=raw_path,
                as_base64=prop.spec.kind == "base64",
            )
        )
        return None

    converted = _convert_word(prop.spec, val_word, before_parse)
    if isinstance(converted, _ConvertError):
        return f"option {head} {converted.reason}"
    values[prop.name] = converted.value
    return None


def _bind_operands(table: BindingTable, parsed: _ParsedOptions, before_parse: BeforeParse | None) -> BindRefusal | None:
    """Bind collected positional operands in ``required`` order to slots left unset by options."""
    unset_scalar_slots = [
        table.properties[name]
        for name in table.required
        if name not in parsed.set_props and table.properties[name].takes_operand
    ]
    trailing_array = (
        table.properties[table.required[-1]]
        if table.required and table.properties[table.required[-1]].takes_trailing_operands
        else None
    )
    trailing_items: list[Any] = []

    for op_idx, (word_pos, word) in enumerate(parsed.operands):
        if op_idx < len(unset_scalar_slots):
            slot = unset_scalar_slots[op_idx]
            converted = _convert_word(slot.spec, word, before_parse)
            if isinstance(converted, _ConvertError):
                label = slot.display_option or slot.name
                return table.format_refusal(f"argument {word_pos} ({label}) {converted.reason}")
            parsed.values[slot.name] = converted.value
            parsed.set_props.add(slot.name)
            parsed.operand_positions[slot.name] = word_pos
        elif trailing_array is not None:
            if trailing_array.name in parsed.array_options:
                label = trailing_array.display_option or trailing_array.name
                return table.format_refusal(f"cannot mix {label} with positional arguments")
            item_spec = trailing_array.spec.item_spec
            assert item_spec is not None
            converted = _convert_word(item_spec, word, before_parse)
            if isinstance(converted, _ConvertError):
                label = trailing_array.display_option or trailing_array.name
                return table.format_refusal(f"argument {word_pos} ({label}) {converted.reason}")
            trailing_items.append(converted.value)
            parsed.operand_positions.setdefault(trailing_array.name, word_pos)
        else:
            return table.format_refusal(f"unexpected argument at position {word_pos}")

    parsed.values.update(parsed.array_options)
    if trailing_array is not None and trailing_items:
        parsed.values[trailing_array.name] = trailing_items
        parsed.set_props.add(trailing_array.name)
    return None


def _boolean_value_refusal(used_opt: str, bool_prop: PropertyBinding) -> str:
    """Format the refusal when bare ``true`` or ``false`` immediately follows a boolean option."""
    pos_opt = bool_prop.display_option or used_opt
    if bool_prop.display_negation is not None:
        return f"{used_opt} takes no separate value; use {pos_opt}=false or {bool_prop.display_negation}"
    return f"{used_opt} takes no separate value; use {pos_opt}=false"


def _collect_defs(schema: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    """Gather local ``$defs`` and ``definitions`` maps from a root JSON Schema."""
    defs: dict[str, Mapping[str, Any]] = {}
    for key in ("definitions", "$defs"):
        block = schema.get(key)
        if isinstance(block, Mapping):
            for name, target in block.items():
                if isinstance(name, str) and isinstance(target, Mapping):
                    defs[f"#/{key}/{name}"] = target
    return defs


def _is_null_schema(schema: Any) -> bool:
    """Return whether *schema* is a plain ``{"type": "null"}`` alternative."""
    return (
        isinstance(schema, Mapping)
        and schema.get("type") == "null"
        and "enum" not in schema
        and "const" not in schema
        and "$ref" not in schema
        and "anyOf" not in schema
        and "oneOf" not in schema
    )


def _follow_local_ref(schema: Mapping[str, Any], defs: Mapping[str, Mapping[str, Any]]) -> Mapping[str, Any]:
    """Follow one local ``#/$defs/...`` or ``#/definitions/...`` reference when present."""
    ref = schema.get("$ref")
    if not isinstance(ref, str):
        return schema
    for prefix in ("#/$defs/", "#/definitions/"):
        if ref.startswith(prefix):
            raw_key = ref[len(prefix) :].replace("~1", "/").replace("~0", "~")
            target = defs.get(f"{prefix}{raw_key}")
            if target is not None:
                return target
    return schema


def _unwrap_nullable_and_ref(
    schema: Mapping[str, Any], defs: Mapping[str, Mapping[str, Any]]
) -> tuple[Mapping[str, Any], bool]:
    """Set aside a sole ``null`` alternative, normalize 1-element ``type`` lists, then follow one local ``$ref``."""
    nullable = False
    current: Mapping[str, Any] = schema

    for union_key in ("anyOf", "oneOf"):
        alts = current.get(union_key)
        if isinstance(alts, list):
            non_null = [alt for alt in alts if not _is_null_schema(alt)]
            if len(non_null) == 1 and len(non_null) < len(alts) and isinstance(non_null[0], Mapping):
                current = non_null[0]
                nullable = True
                break

    if not nullable:
        prop_type = current.get("type")
        if isinstance(prop_type, list):
            if len(prop_type) == 1 and isinstance(prop_type[0], str):
                current = {**current, "type": prop_type[0]}
                nullable = prop_type[0] == "null"
            else:
                non_null_types = [t for t in prop_type if t != "null"]
                if (
                    len(non_null_types) == 1
                    and len(non_null_types) < len(prop_type)
                    and isinstance(non_null_types[0], str)
                ):
                    current = {**current, "type": non_null_types[0]}
                    nullable = True

    return _follow_local_ref(current, defs), nullable


def _classify_schema(
    schema: Mapping[str, Any],
    defs: Mapping[str, Mapping[str, Any]],
    *,
    allow_array: bool,
) -> ValueSpec:
    """Classify one property or array-item schema into its binding table row."""
    unwrapped, nullable = _unwrap_nullable_and_ref(schema, defs)

    if "enum" in unwrapped and isinstance(unwrapped["enum"], list) and unwrapped["enum"]:
        return ValueSpec(kind="enum", enum_values=tuple(unwrapped["enum"]), nullable=nullable)
    if "const" in unwrapped:
        return ValueSpec(kind="enum", enum_values=(unwrapped["const"],), nullable=nullable)

    prop_type = unwrapped.get("type")
    if prop_type == "string":
        if unwrapped.get("contentEncoding") == "base64":
            return ValueSpec(kind="base64", nullable=nullable)
        return ValueSpec(kind="string", nullable=nullable)
    if prop_type == "integer":
        return ValueSpec(kind="integer", nullable=nullable)
    if prop_type == "number":
        return ValueSpec(kind="number", nullable=nullable)
    if prop_type == "boolean":
        return ValueSpec(kind="boolean", nullable=nullable)
    if prop_type == "array":
        if allow_array:
            raw_items = unwrapped.get("items")
            item_spec = (
                _classify_schema(raw_items, defs, allow_array=False)
                if isinstance(raw_items, Mapping)
                else ValueSpec(kind="json")
            )
            return ValueSpec(kind="array", nullable=nullable, item_spec=item_spec)
        return ValueSpec(kind="array", nullable=nullable)

    union_types = _extract_union_types(unwrapped, defs)
    if union_types is not None:
        effective = union_types | {"null"} if nullable else union_types
        return ValueSpec(kind="json", union_types=effective, nullable=nullable)
    if prop_type == "object" or "properties" in unwrapped or "additionalProperties" in unwrapped:
        return ValueSpec(kind="json", object_only=True, nullable=nullable)
    if prop_type == "null":
        return ValueSpec(kind="json", null_only=True, nullable=True)
    return ValueSpec(kind="json", nullable=nullable)


def _extract_union_types(schema: Mapping[str, Any], defs: Mapping[str, Mapping[str, Any]]) -> frozenset[str] | None:
    """Return accepted JSON type names for a multi-arm union, or ``None`` if *schema* is not a union."""
    prop_type = schema.get("type")
    if isinstance(prop_type, list) and len(prop_type) > 1:
        return frozenset(t for t in prop_type if isinstance(t, str))

    for union_key in ("anyOf", "oneOf"):
        alts = schema.get(union_key)
        if isinstance(alts, list) and len(alts) > 1:
            types: set[str] = set()
            for alt in alts:
                if isinstance(alt, Mapping):
                    _collect_arm_types(_follow_local_ref(alt, defs), types)
            return frozenset(types)
    return None


def _collect_arm_types(arm: Mapping[str, Any], out: set[str]) -> None:
    """Add every JSON type name accepted by one union arm into *out*."""
    if "enum" in arm and isinstance(arm["enum"], list):
        for member in arm["enum"]:
            out.add(_json_type_of(member))
        return
    if "const" in arm:
        out.add(_json_type_of(arm["const"]))
        return
    arm_type = arm.get("type")
    if isinstance(arm_type, str):
        out.add(arm_type)
    elif isinstance(arm_type, list):
        for t in arm_type:
            if isinstance(t, str):
                out.add(t)
    elif "properties" in arm or "additionalProperties" in arm:
        out.add("object")
    elif "items" in arm or "prefixItems" in arm:
        out.add("array")
    else:
        out.add("*")


def _stdin_kind_for(spec: ValueSpec) -> StdinKind | None:
    """Return the stdin conversion kind for *spec*, or ``None`` when the type does not accept stdin."""
    if spec.kind == "string":
        return "string"
    if spec.kind == "base64":
        return "base64"
    if spec.kind == "array":
        return "array"
    if spec.kind == "json" and spec.object_only:
        return "object"
    return None


def _resolve_spellings(specs: Mapping[str, ValueSpec]) -> _Spellings:
    """Compute exact options, uncontested aliases, and uncontested boolean negations."""
    usable = [name for name in specs if name not in RESERVED_OPTIONS and _USABLE_NAME_RE.fullmatch(name) is not None]
    exact_owners = {name: name for name in usable}
    cand_alias: dict[str, str | None] = {}
    for name in usable:
        made = alias_of(name)
        cand_alias[name] = made if made != name and made not in RESERVED_OPTIONS else None

    alias_counts = Counter(a for a in cand_alias.values() if a is not None)
    contested: set[str] = {a for a, count in alias_counts.items() if count > 1}
    active_alias: dict[str, str] = {
        name: a for name, a in cand_alias.items() if a is not None and a not in exact_owners and a not in contested
    }

    # Resolve alias collisions against exact-name negations first so dropped aliases never poison a third name.
    exact_neg_owners: dict[str, set[str]] = {}
    for name in usable:
        if (a := active_alias.get(name)) is not None:
            exact_neg_owners.setdefault(a, set()).add(name)
        if specs[name].kind == "boolean":
            exact_neg_owners.setdefault(f"no-{name}", set()).add(name)
    for spelling, owners in exact_neg_owners.items():
        if len(owners) > 1:
            contested.add(spelling)
    for name in [name for name, a in active_alias.items() if a in contested]:
        del active_alias[name]

    # Now resolve collisions involving negations of remaining kept aliases.
    while True:
        non_exact_owners: dict[str, set[str]] = {}
        for name in usable:
            if (a := active_alias.get(name)) is not None:
                non_exact_owners.setdefault(a, set()).add(name)
            if specs[name].kind == "boolean":
                non_exact_owners.setdefault(f"no-{name}", set()).add(name)
                if (a := active_alias.get(name)) is not None:
                    non_exact_owners.setdefault(f"no-{a}", set()).add(name)
        for spelling, owners in non_exact_owners.items():
            if len(owners) > 1:
                contested.add(spelling)
        dropped = [name for name, a in active_alias.items() if a in contested]
        if not dropped:
            break
        for name in dropped:
            del active_alias[name]

    exact_map = {name: f"--{name}" for name in usable}
    alias_map = {name: f"--{a}" for name, a in active_alias.items()}
    neg_map: dict[str, tuple[str, ...]] = {}
    for name in usable:
        if specs[name].kind != "boolean":
            continue
        candidates = [f"no-{name}"]
        if name in active_alias:
            candidates.append(f"no-{active_alias[name]}")
        neg_map[name] = tuple(
            f"--{neg}"
            for neg in candidates
            if neg not in exact_owners and neg not in RESERVED_OPTIONS and neg not in contested
        )
    return _Spellings(exact=exact_map, alias=alias_map, negations=neg_map)


def _pick_display_negation(display_opt: str | None, negations: tuple[str, ...]) -> str | None:
    """Pick the negation matching *display_opt* when available, else the first kept negation."""
    if not negations:
        return None
    if display_opt is not None:
        preferred = f"--no-{display_opt[2:]}"
        if preferred in negations:
            return preferred
    return negations[0]


def _unknown_option_reason(head: str, pos: int) -> str:
    """Name an unknown option by *head* if it is short and fits the option grammar, else by its word position."""
    stem = head[2:] if head.startswith("--") else head[1:]
    if len(stem) <= _NAMED_OPTION_CHARS and _USABLE_NAME_RE.fullmatch(stem) is not None:
        return f"unknown option {head}"
    return f"unknown option at argument {pos}"


def _waiting_stdin_property(table: BindingTable, set_props: set[str]) -> PropertyBinding | None:
    """Return the single property waiting for connected stdin, or ``None`` if none is waiting."""
    if table.stdin_property is not None:
        if table.stdin_property in set_props:
            return None
        prop = table.properties.get(table.stdin_property)
        return prop if prop is not None and prop.stdin_kind is not None else None
    unset_required = [table.properties[name] for name in table.required if name not in set_props]
    if len(unset_required) == 1 and unset_required[0].stdin_kind is not None:
        return unset_required[0]
    return None


def _unread_input_reason(table: BindingTable, parsed: _ParsedOptions) -> str:
    """Say that connected input was not read, naming the operand that took the pinned parameter's place."""
    unread = "standard input was not read"
    pinned = table.stdin_property
    if pinned is None or pinned not in parsed.operand_positions:
        return unread
    label = table.option_labels.get(pinned, pinned)
    return f"{unread}: argument {parsed.operand_positions[pinned]} was bound to {label}, which takes it"


def _reject_json_constant(token: str) -> NoReturn:
    """Refuse non-standard JSON constants (``NaN``, ``Infinity``, ``-Infinity``)."""
    raise ValueError(token)


def _parse_finite_float(token: str) -> float:
    """Parse a JSON float token and refuse overflow to infinity."""
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(token)
    return value


def _parse_strict_json(word: str, before_parse: BeforeParse | None) -> _ParsedJson | None:
    """Parse *word* as strict RFC 8259 JSON, rejecting non-finite numbers and deep recursion.

    A word that opens an object or an array is handed to *before_parse* first.
    """
    if before_parse is not None and _OPENS_CONTAINER_RE.match(word) is not None:
        before_parse(word)
    try:
        return _ParsedJson(json.loads(word, parse_constant=_reject_json_constant, parse_float=_parse_finite_float))
    except (ValueError, RecursionError):
        return None


def _loses_digits(word: str, value: Any) -> bool:
    """Return whether *value*, the float *word* was read as, is another number than the one *word* writes."""
    if not isinstance(value, float):
        return False
    try:
        return Decimal(word) != Decimal(repr(value))
    except InvalidOperation:  # an exponent past Decimal's own limits
        return True


def _json_type_of(value: Any) -> str:
    """Return the JSON Schema type name for a Python value."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    return "object"


def _json_equal(left: Any, right: Any) -> bool:
    """Compare two JSON values strictly without conflating booleans with integers."""
    if type(left) is bool or type(right) is bool:
        return type(left) is type(right) and left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(_json_equal(a, b) for a, b in zip(left, right, strict=True))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(_json_equal(left[k], right[k]) for k in left)
    return bool(left == right)


def _is_valid_base64(word: str) -> bool:
    """Return whether *word* is canonical standard or URL-safe base64 (padded or unpadded, no whitespace)."""
    if word == "":
        return True
    has_url = ("-" in word) or ("_" in word)
    has_std = ("+" in word) or ("/" in word)
    if has_url and has_std:
        return False
    raw = word.rstrip("=")
    pad = len(word) - len(raw)
    rem = len(raw) % 4
    if rem == 1:
        return False
    expected_pad = (4 - rem) % 4
    if pad > 0 and (len(word) % 4 != 0 or pad != expected_pad):
        return False
    std_raw = raw.translate(_URL_B64_TO_STD) if has_url else raw
    padded = std_raw + ("=" * expected_pad)
    try:
        base64.b64decode(padded, validate=True)
    except (binascii.Error, ValueError):
        return False
    if rem != 0:
        tail = padded[-4:]
        if base64.b64encode(base64.b64decode(tail, validate=True)).decode("ascii") != tail:
            return False
    return True


def _convert_word(spec: ValueSpec, word: str, before_parse: BeforeParse | None) -> _Converted | _ConvertError:
    """Convert one word by *spec*'s row into :class:`_Converted` or :class:`_ConvertError`."""
    kind = spec.kind
    if kind == "string":
        return _Converted(word)
    if kind == "base64":
        return _Converted(word) if _is_valid_base64(word) else _ConvertError("expects valid base64")
    if kind == "integer":
        if _INTEGER_RE.fullmatch(word) is None:
            return _ConvertError("expects an integer")
        try:
            return _Converted(int(word))
        except ValueError:
            return _ConvertError("expects an integer")
    if kind == "number":
        if _NUMBER_RE.fullmatch(word) is None:
            return _ConvertError("expects a number")
        if _INTEGER_RE.fullmatch(word) is not None:
            try:
                return _Converted(int(word))
            except ValueError:
                return _ConvertError("expects a number")
        val = float(word)
        if not math.isfinite(val):
            return _ConvertError("expects a finite number")
        return _Converted(val)
    if kind == "boolean":
        if word == "true":
            return _Converted(True)
        if word == "false":
            return _Converted(False)
        return _ConvertError("expects true or false")
    if kind == "enum":
        return _convert_enum_word(spec.enum_values, word, before_parse)
    if kind == "array":
        parsed_arr = _parse_strict_json(word, before_parse)
        if parsed_arr is not None and (
            isinstance(parsed_arr.value, list) or (parsed_arr.value is None and spec.nullable)
        ):
            return _Converted(parsed_arr.value)
        return _ConvertError("expects a JSON array")

    # Last row: object, model, union of several types, or untyped JSON.
    if spec.union_types is not None:
        # An object or an array that no arm admits is never parsed: the word is text or a refusal all the same.
        admitted = _OPENS_CONTAINER_RE.match(word) is None or not _CONTAINER_TYPES.isdisjoint(spec.union_types)
        parsed = _parse_strict_json(word, before_parse) if admitted else None
        if parsed is not None and not ("string" in spec.union_types and _loses_digits(word, parsed.value)):
            jtype = _json_type_of(parsed.value)
            if (
                "*" in spec.union_types
                or jtype in spec.union_types
                or (jtype == "integer" and "number" in spec.union_types)
            ):
                return _Converted(parsed.value)
        if "string" in spec.union_types:
            return _Converted(word)
        return _ConvertError("expects a valid JSON value")
    parsed = _parse_strict_json(word, before_parse)
    if parsed is None:
        return _ConvertError("expects valid JSON")
    if spec.object_only:
        if isinstance(parsed.value, dict) or (parsed.value is None and spec.nullable):
            return _Converted(parsed.value)
        return _ConvertError("expects a JSON object")
    if spec.null_only:
        if parsed.value is None:
            return _Converted(None)
        return _ConvertError("expects null")
    return _Converted(parsed.value)


def _convert_enum_word(
    members: tuple[Any, ...], word: str, before_parse: BeforeParse | None
) -> _Converted | _ConvertError:
    """Match *word* against enum/const *members*, letting a string member win any tie."""
    for member in members:
        if isinstance(member, str) and word == member:
            return _Converted(member)
    has_container = any(isinstance(member, (list, dict)) for member in members)
    parsed = _parse_strict_json(word, before_parse) if has_container else None
    for member in members:
        if isinstance(member, str):
            continue
        if isinstance(member, bool):
            if (member is True and word == "true") or (member is False and word == "false"):
                return _Converted(member)
        elif isinstance(member, int):
            if _INTEGER_RE.fullmatch(word) is not None:
                try:
                    if int(word) == member:
                        return _Converted(member)
                except ValueError:
                    continue
        elif isinstance(member, float):
            if _NUMBER_RE.fullmatch(word) is not None:
                try:
                    parsed_num: int | float = int(word) if _INTEGER_RE.fullmatch(word) is not None else float(word)
                    num_f = float(parsed_num)
                except (ValueError, OverflowError):
                    continue
                if math.isfinite(num_f) and num_f == member:
                    return _Converted(member)
        elif member is None:
            if word == "null":
                return _Converted(None)
        elif parsed is not None and _json_equal(parsed.value, member):
            return _Converted(member)
    return _ConvertError("expects one of the allowed values")
