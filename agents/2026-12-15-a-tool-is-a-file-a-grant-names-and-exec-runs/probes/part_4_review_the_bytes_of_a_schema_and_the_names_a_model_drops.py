"""What Pydantic 2 prints for a signature's schema, and which parameter names a model drops.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_4_review_the_bytes_of_a_schema_and_the_names_a_model_drops.py

It builds no tool. It answers three questions the review of part 4 left: what removes the titles
Pydantic generates, what publishes ``bytes`` as a base64 string, and what ``create_model`` does with
a parameter named like a private or a reserved attribute.
"""

from __future__ import annotations

import functools
import json
import typing
import warnings
from pathlib import Path
from typing import Annotated, Any

import pydantic
from pydantic import ConfigDict, Field, TypeAdapter, create_model
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaValue
from pydantic_core import core_schema


class ManualSchema(GenerateJsonSchema):
    """Pydantic's generator with no generated title and ``bytes`` as a base64 string."""

    def field_title_should_be_set(self, schema: Any) -> bool:
        return False

    def bytes_schema(self, schema: core_schema.BytesSchema) -> JsonSchemaValue:
        return {"type": "string", "contentEncoding": "base64"}


def compact(schema: dict[str, Any]) -> str:
    return json.dumps(schema, sort_keys=True, separators=(",", ":"))


def main() -> None:
    print("pydantic", pydantic.VERSION)

    config = ConfigDict(extra="forbid", val_json_bytes="base64", strict=True)
    model = create_model("word_count", __config__=config, text=(str, ...), unique=(bool, False))
    print("\ndefault generator:")
    print(compact(model.model_json_schema()))
    print("generator with no field title:")
    printed = model.model_json_schema(schema_generator=ManualSchema)
    print(compact(printed))
    printed.pop("title", None)
    print("and the object's own title removed:")
    print(compact(printed))
    print("output schema of int:", compact(TypeAdapter(int).json_schema(schema_generator=ManualSchema)))

    described = create_model(
        "described",
        __config__=config,
        text=(Annotated[str, Field(description="The text to count.", title="Body")], ...),
        blob=(bytes, ...),
        limit=(int | None, None),
    )
    printed = described.model_json_schema(schema_generator=ManualSchema)
    printed.pop("title", None)
    print("\nan author's title, bytes, an optional integer:")
    print(compact(printed))
    print("base64 accepted:", described.model_validate_json('{"text":"a","blob":"aGk="}').blob)

    print("\nparameter names:")
    for name in ("_private", "model_config", "model_fields", "schema", "json", "copy", "validate"):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            try:
                made = create_model("m", __config__=config, **{name: (str, ...)})
                fields = list(made.model_fields)
                checked = made.model_validate_json(json.dumps({name: "v"})) if fields else None
                held = getattr(checked, name, None) if checked is not None else None
                print(f"  {name!r}: fields={fields} value={held!r} warnings={len(caught)}")
            except Exception as exc:  # the probe prints whatever is raised
                print(f"  {name!r}: {type(exc).__name__}: {str(exc).splitlines()[0][:90]}")

    print("\na default that is no JSON value:")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        odd = create_model(
            "odd", __config__=ConfigDict(extra="forbid", arbitrary_types_allowed=True), at=(Any, object())
        )
        print(
            " ",
            compact(odd.model_json_schema(schema_generator=ManualSchema)),
            "warnings:",
            [str(w.message)[:60] for w in caught],
        )
    pathy = create_model("pathy", __config__=config, at=(Path, Path("/tmp")), pair=(tuple[int, int], (1, 2)))
    print(" ", compact(pathy.model_json_schema(schema_generator=ManualSchema)))

    print("\nwhat has hints:")

    class Callable_:
        def __call__(self, text: str) -> int:
            """Count."""
            return len(text)

    def plain(text: str, n: int = 1) -> int:
        return n

    for label, thing in (
        ("a callable object", Callable_()),
        ("its __call__", Callable_().__call__),
        ("a partial", functools.partial(plain, n=2)),
    ):
        try:
            print(f"  {label}: {typing.get_type_hints(thing)} name={getattr(thing, '__name__', None)!r}")
        except Exception as exc:  # the probe prints whatever is raised
            print(f"  {label}: {type(exc).__name__}: {str(exc)[:80]} name={getattr(thing, '__name__', None)!r}")

    def later(text: str, other: "Undefined") -> "AlsoUndefined":  # noqa: F821
        return None

    try:
        typing.get_type_hints(later)
    except NameError as exc:
        print("  one unresolved name:", exc)


main()
