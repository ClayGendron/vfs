"""What a `job` declared on an answer meets in the tree as it is, and what the values of a question need of pydantic.

The classes below are prototypes. Run with: uv run python <this file>. Prints states and sizes, never a time.
"""

import json
import warnings
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, ValidationError, model_validator

from pydantic.json_schema import SkipJsonSchema

from vfs.exceptions import exception_for_kind
from vfs.mcp.schemas import ROW_TYPES, _build_output_schema
from vfs.models import EntryRow
from vfs.paths import Path
from vfs.results import ANSWERS, Outcome, Rows, Run, kind_family
from vfs.results.execution import exit_status, run_of
from vfs.storage.backends.database.replays import answer_rules

DAY = datetime(2027, 1, 1, tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class PreviewedEntry:
    path: Path
    to: Path | None = None
    lines: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StepPreview:
    verb: str
    entries: tuple[PreviewedEntry, ...]
    count: int


@dataclass(frozen=True, slots=True)
class Interrupt:
    id: str
    message: str
    schema: dict[str, Any]
    preview: StepPreview | None


@dataclass(frozen=True, slots=True)
class Job:
    id: str
    state: Literal["interrupted", "running", "finished", "cancelled"]
    path: Path | None
    interrupt: Interrupt | None
    created_at: datetime


class WithJob(Outcome):
    job: Job | None = None


class WithHiddenJob(Outcome):
    job: SkipJsonSchema[Job | None] = None


class RowsWithJob(Rows[EntryRow]):
    job: Job | None = None


JOB = Job("0" * 32, "interrupted", Path("/a"), Interrupt("1" * 32, "Change it?", {"type": "boolean"},
          StepPreview("edit", (PreviewedEntry(Path("/a"), None, ("- x", "+ y")),), 1)), DAY)


class Approval(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    approved: StrictBool
    reason: str | None = Field(default=None, max_length=2_000)

    @model_validator(mode="before")
    @classmethod
    def _bare(cls, data: Any) -> Any:
        return {"approved": data} if type(data) is bool else data


def main() -> None:
    print("== the replay codec meets a dataclass on an answer")
    try:
        answer_rules(WithJob)
        print("a rule was found")
    except TypeError as error:
        print("TypeError:", str(error).split(":")[0])

    print("== a payload")
    held = WithJob(ops=("edit",), job=JOB)
    back = WithJob.from_payload(held.to_payload())
    print("round trip equal", back.job == JOB, "| path type", type(back.job.path).__name__)
    bad = held.to_payload()
    bad["job"]["state"] = "asleep"
    read = WithJob.from_payload(bad)
    print("a malformed job:", read.job, [(e.kind.value, e.severity.value) for e in read.errors])
    old = Outcome.from_payload(held.to_payload())
    print("a build with no such field keeps it as an extra:", sorted(old.model_extra or {}))

    print("== what keeps the field and what drops it")
    rows = RowsWithJob(ops=("read",), job=JOB, rows=(EntryRow(path=Path("/a"), kind="file"),))
    seen = {
        "model_copy": rows.model_copy(update={"errors": []}),
        "with_mount": rows.with_mount("/m"),
        "merge": RowsWithJob.merge([rows, rows]),
        "merge_branches": RowsWithJob.merge_branches([rows, rows]),
        "filter": rows.filter(lambda row: True),
        "union": rows | rows,
        "run_of": run_of(held),
        "run copied": Run(ops=("exec",)).model_copy(update={"job": JOB}),
    }
    for name, answer in seen.items():
        print(f"{name}: {getattr(answer, 'job', None) is not None}")

    print("== the one output schema of MCP, whose budget in the tests is 16384 bytes")
    models = tuple(dict.fromkeys(ANSWERS.values()))
    for label, extra in (("today", ()), ("with a job", (WithJob,)), ("with a job left out of schemas", (WithHiddenJob,))):
        schema = _build_output_schema((*models, *extra), ROW_TYPES)
        print(label, len(json.dumps(schema, separators=(",", ":"))), "bytes; job in it:", "job" in schema["properties"],
              "Job defined:", "Job" in schema["$defs"])
    hidden = WithHiddenJob(ops=("edit",), job=JOB)
    print("left out of schemas, its payload still round trips:", WithHiddenJob.from_payload(hidden.to_payload()).job == JOB)

    print("== the three kinds, before they are members")
    for kind in ("vfs.interrupted", "vfs.interrupt.denied", "vfs.interrupt.cancelled"):
        print(kind, "family", kind_family(kind), "status", exit_status(kind), "raises", exception_for_kind(kind).__name__)

    print("== Approval")
    adapter = TypeAdapter(Approval)
    for value in (True, False, {"approved": True, "reason": "ok"}, Approval(approved=False), "yes", 1, 0, None,
                  {"approved": 1}, {"approved": True, "by": "x"}, {"approved": True, "reason": "x" * 2_001}):
        try:
            got = adapter.validate_python(value)
            print(f"{str(value)[:40]!r} -> approved={got.approved} reason={got.reason}")
        except ValidationError as error:
            print(f"{str(value)[:40]!r} refused: {error.errors()[0]['type']}")
    print("a denial in a truth test:", bool(Approval(approved=False)))
    print("pydantic's own schema has anyOf:", "anyOf" in adapter.json_schema())

    print("== an answer kept as JSON and read back by its own schema")
    for name, schema, value in (("a date", datetime, DAY), ("a list of ints", list[int], ["1", 2]), ("a choice", Literal["a", "b"], "b"),
                                ("not a choice", Literal["a", "b"], "c"), ("a float that is not finite", float, float("inf"))):
        kind = TypeAdapter(schema)
        try:
            print(name, "->", kind.validate_json(kind.dump_json(kind.validate_python(value))))
        except ValidationError as error:
            print(name, "refused:", error.errors()[0]["msg"])
    for name, schema in (("a class pydantic cannot check", object.__new__(type("X", (), {})).__class__), ("a JSON Schema", {"type": "string"})):
        try:
            print(name, TypeAdapter(schema).json_schema())
        except Exception as error:
            print(name, "raises", type(error).__name__, "a TypeError or ValueError:", isinstance(error, (TypeError, ValueError)))

    print("== a model with a field named schema")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        type("Shadow", (BaseModel,), {"__annotations__": {"schema": dict}, "__module__": __name__})
    print([str(item.message)[:60] for item in caught])


main()
