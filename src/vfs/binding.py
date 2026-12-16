"""Pure schema-driven word binder turning ``exec`` words into a JSON argument object.

Given a JSON Schema's top-level ``properties`` and ``required`` list, this
module builds a :class:`BindingTable` once and binds command-line words and
connected-input presence into one JSON object (plus any ``@path`` file-read
requests) or one usage refusal. It imports no other ``vfs`` module, performs no
I/O, and never prints a refused argument value.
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
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Final, Literal, NoReturn

if TYPE_CHECKING:
    from collections.abc import Sequence

PropKind = Literal["enum", "base64", "string", "integer", "number", "boolean", "array", "json"]
StdinKind = Literal["string", "base64", "array", "object"]

# Option names reserved for the tool harness itself; properties of these names have no option.
RESERVED_OPTIONS: Final[frozenset[str]] = frozenset({"help", "json"})

# Manual line shown after Usage: when the host did not pin a stdin= parameter.
INPUT_HINT_LINE: Final = (
    "Input: bound to the one required argument the words leave unset, where it is text, base64, an array or an object."
)

# Grammar for usable option names and alias split boundaries.
_USABLE_NAME_RE: Final = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_-]*\Z", re.ASCII)
_ALIAS_BOUNDARY_RE: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", re.ASCII)

# JSON number grammar patterns.
_INTEGER_RE: Final = re.compile(r"\A-?(?:0|[1-9][0-9]*)\Z", re.ASCII)
_NUMBER_RE: Final = re.compile(r"\A-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?\Z", re.ASCII)

# Canonical base64 alphabets (standard and URL-safe, never mixed).
_STD_B64_RE: Final = re.compile(r"\A[A-Za-z0-9+/]*={0,2}\Z", re.ASCII)
_URL_B64_RE: Final = re.compile(r"\A[A-Za-z0-9_-]*={0,2}\Z", re.ASCII)

# Rows whose required properties can be filled by positional operands.
_OPERAND_KINDS: Final[frozenset[PropKind]] = frozenset({"string", "base64", "integer", "number", "enum"})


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


@dataclass(frozen=True, slots=True)
class BindingTable:
    """Immutable option and operand table built once from a tool's JSON Schema."""

    tool_name: str
    properties: Mapping[str, PropertyBinding]
    required: tuple[str, ...]
    stdin_property: str | None
    option_map: Mapping[str, tuple[str, bool]]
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
        exact_map, alias_map, neg_map = _resolve_spellings(specs)

        bindings: dict[str, PropertyBinding] = {}
        option_map: dict[str, tuple[str, bool]] = {}
        option_labels: dict[str, str] = {}
        usage_tokens: list[str] = [tool_name]

        for name, spec in specs.items():
            is_req = name in req_seen
            exact_opt = exact_map.get(name)
            alias_opt = alias_map.get(name)
            negations = neg_map.get(name, ())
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
                option_map[exact_opt] = (name, False)
            if alias_opt is not None:
                option_map[alias_opt] = (name, False)
            for neg in negations:
                option_map[neg] = (name, True)
            if display_opt is not None:
                option_labels[name] = display_opt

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
) -> BoundWords | BindJson | BindRefusal:
    """Bind command-line *words* and *stdin_connected* against *table* into values or one refusal."""
    if words and words[0] == "--json":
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
                pos_opt = bool_prop.display_option or used_opt
                neg_opt = bool_prop.display_negation or f"--no-{pos_opt[2:]}"
                return table.format_refusal(f"{used_opt} takes no separate value; use {pos_opt}=false or {neg_opt}")
            prev_bare_bool = None

            if word == "--json":
                return table.format_refusal("--json cannot be combined with other words")

            if word.startswith("--"):
                has_eq = "=" in word
                head, eq_val = word.split("=", 1) if has_eq else (word, None)
                found = table.option_map.get(head)
                if found is None:
                    return table.format_refusal(_unknown_option_reason(head, pos))
                prop_name, is_negation = found
                if is_negation and has_eq:
                    return table.format_refusal(_unknown_option_reason(head, pos))
                prop = table.properties[prop_name]

                if prop.spec.kind == "boolean":
                    if prop_name in set_props:
                        return table.format_refusal(f"option {head} was given more than once")
                    if is_negation:
                        values[prop_name] = False
                        prev_bare_bool = (head, prop)
                    elif has_eq:
                        assert eq_val is not None
                        if eq_val == "true":
                            values[prop_name] = True
                        elif eq_val == "false":
                            values[prop_name] = False
                        else:
                            return table.format_refusal(f"option {head} expects true or false")
                    else:
                        values[prop_name] = True
                        prev_bare_bool = (head, prop)
                    set_props.add(prop_name)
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

                if prop.spec.kind == "array":
                    item_spec = prop.spec.item_spec
                    assert item_spec is not None
                    ok, converted, why = _convert_word(item_spec, val_word)
                    if not ok:
                        return table.format_refusal(f"option {head} {why}")
                    array_options.setdefault(prop_name, []).append(converted)
                    set_props.add(prop_name)
                    continue

                if prop_name in set_props:
                    return table.format_refusal(f"option {head} was given more than once")
                set_props.add(prop_name)

                if prop.spec.kind in ("string", "base64") and val_word.startswith("@"):
                    if val_word.startswith("@@"):
                        literal = val_word[1:]
                        ok, converted, why = _convert_word(prop.spec, literal)
                        if not ok:
                            return table.format_refusal(f"option {head} {why}")
                        values[prop_name] = converted
                    else:
                        raw_path = val_word[1:]
                        if not raw_path:
                            return table.format_refusal(f"option {head} requires a path after @")
                        file_reads.append(
                            FileReadRequest(
                                prop_name=prop_name,
                                option_label=head,
                                raw_path=raw_path,
                                as_base64=prop.spec.kind == "base64",
                            )
                        )
                    continue

                ok, converted, why = _convert_word(prop.spec, val_word)
                if not ok:
                    return table.format_refusal(f"option {head} {why}")
                values[prop_name] = converted
                continue

            if word.startswith("-") and word != "-":
                head = word.split("=", 1)[0]
                return table.format_refusal(_unknown_option_reason(head, pos))

        operands.append((pos, word))
        idx += 1

    # Bind operands in required order to whatever scalar slots the options left unset.
    unset_scalar_slots = [
        table.properties[name]
        for name in table.required
        if name not in set_props and table.properties[name].takes_operand
    ]
    trailing_array = (
        table.properties[table.required[-1]]
        if table.required and table.properties[table.required[-1]].takes_trailing_operands
        else None
    )
    trailing_items: list[Any] = []

    for op_idx, (word_pos, word) in enumerate(operands):
        if op_idx < len(unset_scalar_slots):
            slot = unset_scalar_slots[op_idx]
            ok, converted, why = _convert_word(slot.spec, word)
            if not ok:
                label = slot.display_option or slot.name
                return table.format_refusal(f"argument {word_pos} ({label}) {why}")
            values[slot.name] = converted
            set_props.add(slot.name)
        elif trailing_array is not None:
            if trailing_array.name in array_options:
                label = trailing_array.display_option or trailing_array.name
                return table.format_refusal(f"cannot mix {label} with positional arguments")
            item_spec = trailing_array.spec.item_spec
            assert item_spec is not None
            ok, converted, why = _convert_word(item_spec, word)
            if not ok:
                label = trailing_array.display_option or trailing_array.name
                return table.format_refusal(f"argument {word_pos} ({label}) {why}")
            trailing_items.append(converted)
        else:
            return table.format_refusal(f"unexpected argument at position {word_pos}")

    values.update(array_options)
    if trailing_array is not None and trailing_items:
        values[trailing_array.name] = trailing_items
        set_props.add(trailing_array.name)

    stdin_target: PropertyBinding | None = None
    if stdin_connected:
        stdin_target = _waiting_stdin_property(table, set_props)
        if stdin_target is None:
            return table.format_refusal("standard input was not read")

    return BoundWords(values=values, file_reads=tuple(file_reads), stdin_target=stdin_target)


def words_take_stdin(table: BindingTable, words: Sequence[str]) -> bool:
    """Return whether *words* accept connected stdin (either ``--json -`` or a waiting input property)."""
    if words and words[0] == "--help":
        return False
    bound = bind_words(table, words, stdin_connected=True)
    if isinstance(bound, BindJson):
        return bound.from_stdin
    if isinstance(bound, BoundWords):
        return bound.stdin_target is not None
    return False


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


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
    """Set aside a sole ``null`` alternative, then follow one local ``$ref``."""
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
            non_null_types = [t for t in prop_type if t != "null"]
            if len(non_null_types) == 1 and len(non_null_types) < len(prop_type) and isinstance(non_null_types[0], str):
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
        return ValueSpec(kind="json", union_types=union_types, nullable=nullable)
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


def _resolve_spellings(
    specs: Mapping[str, ValueSpec],
) -> tuple[dict[str, str], dict[str, str], dict[str, tuple[str, ...]]]:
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

    # Resolve collisions between kept aliases and boolean --no- negations without letting dropped names be stolen.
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
    return exact_map, alias_map, neg_map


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
    """Name an unknown option by *head* if it fits the option grammar, else by its word position."""
    stem = head[2:] if head.startswith("--") else head[1:]
    if _USABLE_NAME_RE.fullmatch(stem) is not None:
        return f"unknown option {head}"
    return f"unknown option at argument {pos}"


def _waiting_stdin_property(table: BindingTable, set_props: set[str]) -> PropertyBinding | None:
    """Return the single property waiting for connected stdin, or ``None`` if none is waiting."""
    if table.stdin_property is not None:
        if table.stdin_property in set_props:
            return None
        return table.properties.get(table.stdin_property)
    unset_required = [table.properties[name] for name in table.required if name not in set_props]
    if len(unset_required) == 1 and unset_required[0].stdin_kind is not None:
        return unset_required[0]
    return None


def _reject_json_constant(token: str) -> NoReturn:
    """Refuse non-standard JSON constants (``NaN``, ``Infinity``, ``-Infinity``)."""
    raise ValueError(token)


def _parse_finite_float(token: str) -> float:
    """Parse a JSON float token and refuse overflow to infinity."""
    value = float(token)
    if not math.isfinite(value):
        raise ValueError(token)
    return value


def _parse_strict_json(word: str) -> tuple[bool, Any]:
    """Parse *word* as strict RFC 8259 JSON, rejecting non-finite numbers and deep recursion."""
    try:
        return True, json.loads(word, parse_constant=_reject_json_constant, parse_float=_parse_finite_float)
    except (ValueError, RecursionError):
        return False, None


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
    is_std = _STD_B64_RE.fullmatch(word) is not None
    is_url = not is_std and _URL_B64_RE.fullmatch(word) is not None
    if not is_std and not is_url:
        return False
    raw = word.rstrip("=")
    pad = len(word) - len(raw)
    rem = len(raw) % 4
    if rem == 1:
        return False
    expected_pad = (4 - rem) % 4
    if pad > 0 and (len(word) % 4 != 0 or pad != expected_pad):
        return False
    padded = raw + ("=" * expected_pad)
    try:
        if is_std:
            decoded = base64.b64decode(padded, validate=True)
            return base64.b64encode(decoded).decode("ascii") == padded
        decoded = base64.urlsafe_b64decode(padded)
        return base64.urlsafe_b64encode(decoded).decode("ascii") == padded
    except (binascii.Error, ValueError):  # pragma: no cover - guarded by regex and length checks above
        return False


def _convert_word(spec: ValueSpec, word: str) -> tuple[bool, Any, str]:
    """Convert one word by *spec*'s row into ``(ok, value, failure_reason)``."""
    kind = spec.kind
    if kind == "string":
        return True, word, ""
    if kind == "base64":
        if _is_valid_base64(word):
            return True, word, ""
        return False, None, "expects valid base64"
    if kind == "integer":
        if _INTEGER_RE.fullmatch(word) is None:
            return False, None, "expects an integer"
        try:
            return True, int(word), ""
        except ValueError:
            return False, None, "expects an integer"
    if kind == "number":
        if _NUMBER_RE.fullmatch(word) is None:
            return False, None, "expects a number"
        if _INTEGER_RE.fullmatch(word) is not None:
            try:
                return True, int(word), ""
            except ValueError:
                return False, None, "expects a number"
        val = float(word)
        if not math.isfinite(val):
            return False, None, "expects a finite number"
        return True, val, ""
    if kind == "boolean":
        if word == "true":
            return True, True, ""
        if word == "false":
            return True, False, ""
        return False, None, "expects true or false"
    if kind == "enum":
        return _convert_enum_word(spec.enum_values, word)
    if kind == "array":
        ok, parsed = _parse_strict_json(word)
        if ok and (isinstance(parsed, list) or (parsed is None and spec.nullable)):
            return True, parsed, ""
        return False, None, "expects a JSON array"

    # Last row: object, model, union of several types, or untyped JSON.
    ok, parsed = _parse_strict_json(word)
    if spec.union_types is not None:
        if ok:
            jtype = _json_type_of(parsed)
            if (
                "*" in spec.union_types
                or jtype in spec.union_types
                or (jtype == "integer" and "number" in spec.union_types)
            ):
                return True, parsed, ""
        if "string" in spec.union_types:
            return True, word, ""
        return False, None, "expects a valid JSON value"
    if not ok:
        return False, None, "expects valid JSON"
    if spec.object_only:
        if isinstance(parsed, dict) or (parsed is None and spec.nullable):
            return True, parsed, ""
        return False, None, "expects a JSON object"
    if spec.null_only:
        if parsed is None:
            return True, None, ""
        return False, None, "expects null"
    return True, parsed, ""


def _convert_enum_word(members: tuple[Any, ...], word: str) -> tuple[bool, Any, str]:
    """Match *word* against enum/const *members*, letting a string member win any tie."""
    for member in members:
        if isinstance(member, str) and word == member:
            return True, member, ""
    for member in members:
        if isinstance(member, str):
            continue
        if isinstance(member, bool):
            if (member is True and word == "true") or (member is False and word == "false"):
                return True, member, ""
        elif isinstance(member, int):
            if _INTEGER_RE.fullmatch(word) is not None:
                try:
                    if int(word) == member:
                        return True, member, ""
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
                    return True, member, ""
        elif member is None:
            if word == "null":
                return True, None, ""
        else:
            ok, parsed = _parse_strict_json(word)
            if ok and _json_equal(parsed, member):
                return True, member, ""
    return False, None, "expects one of the allowed values"
