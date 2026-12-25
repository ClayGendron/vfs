"""Which form schemas the SDK's own server writes for a model, and what a small check of flat forms takes and refuses.

Run with: uv run --no-sync python <this file>. No server is started. The check is a prototype of the part's table.
"""

import json
from enum import Enum
from typing import Annotated, Any, Literal

from mcp.server import elicitation
from pydantic import BaseModel, Field


class Colour(Enum):
    red = "red"
    blue = "blue"


class Every(BaseModel):
    language: Literal["french", "german"]
    count: Annotated[int, Field(ge=1, le=9)] = 3
    share: float | None = None
    sure: bool = False
    tags: list[Literal["a", "b"]] = Field(default_factory=list)
    name: Annotated[str, Field(min_length=1, max_length=5, description="Who")]


class Reference(BaseModel):
    colour: Colour


class Nested(BaseModel):
    inner: Every


PRIMITIVE = {"string": str, "integer": int, "number": (int, float), "boolean": bool}


def field_check(schema: dict[str, Any]):
    """A function that says what is wrong with a value, or None when the property is not flat."""
    if "$ref" in schema or "allOf" in schema:
        return None
    kind = schema.get("type")
    if kind == "array":
        items = schema.get("items", {})
        allowed = items.get("enum") or [c["const"] for c in items.get("anyOf", []) if "const" in c] or None
        if items.get("type", "string") != "string":
            return None

        def of_array(v):
            if type(v) is not list or any(type(i) is not str for i in v):
                return "a list of strings"
            if allowed is not None and any(i not in allowed for i in v):
                return f"each one of {allowed}"
            if not schema.get("minItems", 0) <= len(v) <= schema.get("maxItems", len(v)):
                return "another number of items"
            return None

        return of_array
    if kind not in PRIMITIVE:
        return None
    allowed = schema.get("enum") or [c["const"] for c in schema.get("oneOf", []) if "const" in c] or None

    def of_one(v):
        if not isinstance(v, PRIMITIVE[kind]) or (kind != "boolean" and isinstance(v, bool)):
            return f"a {kind}"
        if allowed is not None and v not in allowed:
            return f"one of {allowed}"
        if kind == "string" and not schema.get("minLength", 0) <= len(v) <= schema.get("maxLength", len(v)):
            return "another length"
        if kind in ("integer", "number") and not schema.get("minimum", v) <= v <= schema.get("maximum", v):
            return "another size"
        return None

    return of_one


def form(schema: dict[str, Any]):
    if schema.get("type") != "object":
        return None
    checks = {name: field_check(one) for name, one in schema.get("properties", {}).items()}
    if any(c is None for c in checks.values()):
        return None

    def check(answer):
        if type(answer) is not dict:
            return "an object"
        for name in schema.get("required", []):
            if name not in answer:
                return f"{name} is missing"
        for name, value in answer.items():
            if name not in checks:
                return f"{name} is not asked"
            if (wrong := checks[name](value)) is not None:
                return f"{name}: {wrong}"
        return "fits"

    return check


print("== the form the SDK's server writes for a model of flat fields")
for model in (Every, Reference, Nested):
    try:
        got = elicitation.render_elicitation_schema(model)
    except TypeError as exc:
        print(f"  {model.__name__}: refused by the SDK: {str(exc)[:130]}")
    else:
        print(f"  {model.__name__}: flat by the check: {form(got) is not None}")
        for name, one in got["properties"].items():
            print(f"    {name}: {json.dumps(one)}")

print("== answers against a hand-written form of every kind the protocol names")
SHAPE = {
    "type": "object",
    "properties": {
        "language": {"type": "string", "enum": ["french", "german"]},
        "colour": {"type": "string", "oneOf": [{"const": "r", "title": "Red"}, {"const": "b", "title": "Blue"}]},
        "count": {"type": "integer", "minimum": 1, "maximum": 9},
        "share": {"type": "number"},
        "sure": {"type": "boolean", "default": True},
        "tags": {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}, "maxItems": 1},
        "name": {"type": "string", "maxLength": 3, "format": "email"},
    },
    "required": ["language"],
}
check = form(SHAPE)
for answer in (
    {"language": "french"},
    {"language": "french", "colour": "r", "count": 9, "share": 1, "sure": False, "tags": ["a"], "name": "abc"},
    {},
    {"language": "dutch"},
    {"language": "french", "count": True},
    {"language": "french", "count": 2.5},
    {"language": "french", "count": 10},
    {"language": "french", "tags": ["a", "b"]},
    {"language": "french", "name": "abcd"},
    {"language": "french", "other": 1},
    "french",
    True,
):
    print(f"  {json.dumps(answer)}: {check(answer)}")
print("  an empty form takes {}:", form({"type": "object", "properties": {}})({}))
for title, odd in (
    ("a nested object", {"type": "object", "properties": {"a": {"type": "object"}}}),
    ("a reference", {"type": "object", "properties": {"a": {"$ref": "#/x"}}}),
    ("not an object", {"type": "string"}),
):
    print(f"  {title} is flat: {form(odd) is not None}")
