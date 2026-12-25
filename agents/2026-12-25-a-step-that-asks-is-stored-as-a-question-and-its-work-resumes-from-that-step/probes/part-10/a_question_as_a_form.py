"""Which questions can be put as a form of MCP 2026-07-28, and whether the answers come back as the schema's type.

``form_of`` is a prototype of the rule: a flat question becomes the form's
``requestedSchema``, and any other gives ``None``. Each form is checked by the
SDK's own model of a form field and by the server's surface for the revision.
Each answer a client could send is read back through pydantic.

Run: uv run python <this file>
"""

from __future__ import annotations

import datetime as dt
import enum
import json
from collections.abc import Mapping
from typing import Annotated, Any, Literal

import mcp_types as t
from mcp_types import methods
from mcp_types._v2025_11_25 import PrimitiveSchemaDefinition
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

APPROVAL = {
    "title": "Approval",
    "anyOf": [
        {"type": "boolean"},
        {"type": "object", "properties": {"approved": {"type": "boolean"}, "reason": {"type": ["string", "null"]}},
         "required": ["approved"]},
    ],
}
KEPT = {
    "boolean": ("title", "description", "default"),
    "integer": ("title", "description", "default", "minimum", "maximum"),
    "number": ("title", "description", "default", "minimum", "maximum"),
    "string": ("title", "description", "default", "minLength", "maxLength", "format", "enum"),
    "array": ("title", "description", "default", "minItems", "maxItems"),
}
FORMATS = {"date", "date-time", "email", "uri"}


def field(node: Mapping[str, Any], defs: Mapping[str, Any]) -> tuple[dict[str, Any], bool] | None:
    """The form's field for one schema, and whether the schema also takes null."""
    node = dict(node)
    nullable = False
    if "anyOf" in node:
        arms = [arm for arm in node.pop("anyOf") if arm != {"type": "null"}]
        if len(arms) != 1:
            return None
        nullable, node = True, {**arms[0], **node}
    if "$ref" in node:
        target = defs.get(str(node.pop("$ref")).removeprefix("#/$defs/"))
        if target is None:
            return None
        node = {**target, **node}
    if "const" in node:
        node["enum"] = [node.pop("const")]
    kind = node.get("type")
    if kind not in KEPT:
        return None
    if "enum" in node and (kind != "string" or not all(isinstance(one, str) for one in node["enum"])):
        return None
    made = {"type": kind, **{key: node[key] for key in KEPT[kind] if node.get(key) is not None}}
    if made.get("format") not in FORMATS:
        made.pop("format", None)
    if kind == "array":
        inner = field(node.get("items") or {}, defs)
        if inner is None or inner[1] or "enum" not in inner[0]:
            return None
        made["items"] = {"type": "string", "enum": inner[0]["enum"]}
    return made, nullable


def form_of(schema: Mapping[str, Any]) -> tuple[dict[str, Any], bool] | None:
    """The form, and whether its one field ``answer`` stands for the whole answer."""
    if schema == APPROVAL:
        fields = {
            "approved": {"type": "boolean", "title": "Approve"},
            "reason": {"type": "string", "title": "Reason", "maxLength": 2000},
        }
        return {"type": "object", "properties": fields, "required": ["approved"]}, False
    defs = schema.get("$defs", {})
    if schema.get("type") != "object":
        one = field(schema, defs)
        if one is None or one[1]:
            return None
        return {"type": "object", "properties": {"answer": one[0]}, "required": ["answer"]}, True
    required = list(schema.get("required", ()))
    fields = {}
    for name, node in schema.get("properties", {}).items():
        one = field(node, defs)
        if one is None or (one[1] and name in required):
            return None
        fields[name] = one[0]
    if not fields or isinstance(schema.get("additionalProperties"), dict):
        return None
    return {"type": "object", "properties": fields, "required": required}, False


class Tone(enum.Enum):
    WARM = "warm"
    COOL = "cool"


class Party(BaseModel):
    name: str


class Flat(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ticket: Annotated[str, Field(pattern=r"^T-\d+$", max_length=20)]
    days: Annotated[int, Field(ge=1, le=90)]
    on: dt.date
    tone: Tone
    note: str | None = None
    regions: list[Literal["eu", "us"]] = []


class Nested(BaseModel):
    party: Party


class NullNeeded(BaseModel):
    days: int | None


class OpenList(BaseModel):
    names: list[str]


CHOICE = {"title": "Choice", "type": "string", "enum": ["keep", "drop"]}
CASES: list[tuple[str, Any, Any]] = [
    ("Approval", APPROVAL, None),
    ("Choice", CHOICE, None),
    ("int", int, {"answer": 30}),
    ("int, sent as 30.0", int, {"answer": 30.0}),
    ("bool", bool, {"answer": True}),
    ("date", dt.date, {"answer": "2027-01-31"}),
    ("an Enum", Tone, {"answer": "warm"}),
    ("Literal['go']", Literal["go"], {"answer": "go"}),
    ("a flat model", Flat, {"ticket": "T-7", "days": 45, "on": "2027-01-31", "tone": "cool", "regions": ["eu"]}),
    ("a flat model, a rule the form cannot say", Flat, {"ticket": "7", "days": 45, "on": "2027-01-31", "tone": "cool"}),
    ("a nested model", Nested, None),
    ("a field that must be given and may be null", NullNeeded, None),
    ("a list of free text", OpenList, None),
    ("int or str", int | str, None),
    ("dict[str, int]", dict[str, int], None),
    ("Literal[1, 2]", Literal[1, 2], None),
    ("a model with no field", type("Empty", (BaseModel,), {}), None),
]
checker = TypeAdapter(PrimitiveSchemaDefinition)


def surface(requested: Mapping[str, Any]) -> str:
    """What the server's surface for the revision says of a reply that asks with *requested*."""
    ask = t.ElicitRequest(params=t.ElicitRequestFormParams(message="?", requested_schema=dict(requested)))
    reply = t.InputRequiredResult(input_requests={"answer": ask}, request_state="s")
    try:
        methods.serialize_server_result("tools/call", "2026-07-28", reply.model_dump(by_alias=True, mode="json", exclude_none=True))
    except ValidationError as exc:
        return f"refused, {exc.error_count()} errors"
    return "accepted"


print("the schema of Approval sent as it is stored:", surface(APPROVAL))
for label, given, content in CASES:
    adapter = None if isinstance(given, dict) else TypeAdapter(given)
    schema = given if adapter is None else adapter.json_schema()
    made = form_of(schema)
    if made is None:
        print(f"{label}: no form")
        continue
    form, whole = made
    for one in form["properties"].values():
        checker.validate_python(one)
    print(f"{label}: {surface(form)}; {json.dumps(form['properties'])}; required {form['required']}")
    if adapter is not None and content is not None:
        value = content["answer"] if whole else {name: content[name] for name in form["properties"] if name in content}
        try:
            print("   comes back as", repr(adapter.validate_python(value)))
        except ValidationError as exc:
            print("   does not fit:", exc.errors()[0]["loc"], exc.errors()[0]["msg"])
