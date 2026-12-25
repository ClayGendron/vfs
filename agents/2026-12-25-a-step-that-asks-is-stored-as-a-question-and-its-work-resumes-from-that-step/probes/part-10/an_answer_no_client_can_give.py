"""Which questions have a form that no answer over JSON fits, what None passes for, and what a cap on rounds does.

Four things are printed. Strict types whose schema is flat, each with the
value a client would send. Types that take None. Choice lists in the shape a
connected server writes, against the SDK's own surface for a form. And the
SDK's client in front of a server that asks again after every answer, with and
without a cap of three.

Run: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import datetime as dt
import enum
from typing import Annotated, Any

import mcp_types as t
from mcp.client import Client
from mcp.server import Server
from mcp_types import methods
from pydantic import BaseModel, BeforeValidator, ConfigDict, Strict, TypeAdapter, ValidationError

from vfs.results import ANSWERS, classified, refused
from vfs.results.execution import run_of
from vfs.results.kinds import ErrorKind
from vfs.results.envelope import Outcome


class Tone(enum.Enum):
    WARM = "warm"


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True)
    tone: Tone


Lenient = Annotated[str, BeforeValidator(lambda value: "" if value is None else value)]


def verdict(kind: Any, value: object) -> str:
    try:
        return f"fits, {TypeAdapter(kind).validate_python(value)!r}"
    except ValidationError as exc:
        return f"does not fit, {exc.errors()[0]['msg']}"


print("strict types, by the value a client sends")
for label, kind, value in (
    ("a strict date", Annotated[dt.date, Strict()], "2027-01-31"),
    ("a strict model with an Enum", StrictModel, {"tone": "warm"}),
    ("a date", dt.date, "2027-01-31"),
):
    print(f"   {label}: {TypeAdapter(kind).json_schema()}; {verdict(kind, value)}")
print("None as an answer:", "bool", verdict(bool, None), "| text with a validator first", verdict(Lenient, None))

print("choice lists as a connected server writes them")
one_of = [{"const": "a", "title": "Plan A"}, {"const": "b", "title": "Plan B"}]
for label, node in (
    ("string with oneOf", {"type": "string", "oneOf": one_of}),
    ("array with anyOf", {"type": "array", "items": {"anyOf": one_of}}),
):
    form = {"type": "object", "properties": {"answer": node}, "required": ["answer"]}
    ask = t.ElicitRequest(params=t.ElicitRequestFormParams(message="?", requested_schema=form))
    reply = t.InputRequiredResult(input_requests={"answer": ask}, request_state="s")
    try:
        sent = methods.serialize_server_result(
            "tools/call", "2026-07-28", reply.model_dump(by_alias=True, mode="json", exclude_none=True)
        )
        kept = sent["inputRequests"]["answer"]["params"]["requestedSchema"]["properties"]["answer"] == node
        print(f"   {label}: accepted, sent whole: {kept}")
    except ValidationError as exc:
        print(f"   {label}: refused, {exc.error_count()} errors")

print("the verb an early refusal names")
gone = classified(ErrorKind.conflict, detail="x")
for label, answer in (("a bare outcome", Outcome(errors=[gone])), ("a write's refusal", refused("write", gone))):
    print(f"   {label}: run_of gives {run_of(answer).ops}; refused('cli') gives {refused('cli', *answer.errors).ops}",
          f"status {refused('cli', *answer.errors).exit_code}; run_of(refused('cli')) status",
          run_of(refused("cli", *answer.errors)).exit_code, "| is of the type:", isinstance(answer, ANSWERS["cli"]))


async def exchange(cap: int | None) -> tuple[int, str]:
    """The questions shown and what the agent gets, from a server whose question no answer fits."""
    shown = 0

    async def call(_ctx: Any, params: t.CallToolRequestParams) -> t.CallToolResult | t.InputRequiredResult:
        rounds = int(params.request_state or 0)
        if cap is not None and rounds >= cap:
            return t.CallToolResult(content=[t.TextContent(type="text", text="Not approved")], is_error=True)
        form = {"type": "object", "properties": {"on": {"type": "string", "format": "date"}}, "required": ["on"]}
        ask = t.ElicitRequest(params=t.ElicitRequestFormParams(message="?", requested_schema=form))
        return t.InputRequiredResult(input_requests={"answer": ask}, request_state=str(rounds + 1))

    async def listed(_ctx: Any, _params: Any) -> t.ListToolsResult:
        return t.ListToolsResult(tools=[t.Tool(name="edit", input_schema={"type": "object"})])

    async def fill(_ctx: Any, _params: Any) -> t.ElicitResult:
        nonlocal shown
        shown += 1
        return t.ElicitResult(action="accept", content={"on": "2027-01-31"})

    async with Client(Server(name="s", on_call_tool=call, on_list_tools=listed), elicitation_callback=fill) as client:
        try:
            got = await client.call_tool("edit", {})
            return shown, f"is_error={got.is_error}, {got.content[0].text!r}"
        except Exception as exc:
            return shown, f"{type(exc).__name__}"


async def main() -> None:
    print("the SDK's client and a question no answer fits")
    for cap in (None, 3):
        shown, got = await exchange(cap)
        print(f"   cap {cap}: {shown} questions shown; the agent gets {got}")


asyncio.run(main())
