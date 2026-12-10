"""Check mcp_types revision filtering behavior, WithJsonSchema on WireRowPayload.populated, and 10,000-entry call_args scale."""

from __future__ import annotations

import json
import time
from typing import Annotated, Any

import mcp_types
from mcp_types.methods import serialize_server_result
from pydantic import BaseModel, ConfigDict, WithJsonSchema, field_validator

from probes.call_args_prototype import call_args  # type: ignore[import-not-found]


def main() -> None:
    # 1. Check whether mcp_types strips outputSchema/annotations on 2024-11-05 or 2025-03-26
    tool = mcp_types.Tool(
        name="read",
        description="Read a file.",
        input_schema={"type": "object", "properties": {"path": {"type": "string"}}, "additionalProperties": False},
        output_schema={"type": "object", "properties": {"success": {"type": "boolean"}}, "required": ["success"]},
        annotations=mcp_types.ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False),
    )
    dumped = mcp_types.ListToolsResult(tools=[tool]).model_dump(by_alias=True, mode="json", exclude_none=True)
    for rev in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-07-28"):
        wire = serialize_server_result("tools/list", rev, dumped)
        t0 = wire["tools"][0]
        print(
            f"unfiltered rev={rev}: has_outputSchema={'outputSchema' in t0}, "
            f"has_annotations={'annotations' in t0}, top={sorted(wire)}"
        )

    # 2. Check WithJsonSchema for populated field (forbidding "data" in JSON Schema AND Pydantic)
    WireFieldName = Annotated[str, WithJsonSchema({"type": "string", "not": {"const": "data"}})]

    class DemoRow(BaseModel):
        model_config = ConfigDict(extra="allow")
        path: str
        data: None = None
        populated: list[WireFieldName] | None = None

        @field_validator("populated")
        @classmethod
        def _forbid_data(cls, value: list[str] | None) -> list[str] | None:
            if value is not None and "data" in value:
                raise ValueError("wire row populated mask must not contain 'data'")
            return value

    sch = DemoRow.model_json_schema()
    print("\nDemoRow.populated schema:", json.dumps(sch["properties"]["populated"]))
    print("DemoRow.data schema     :", json.dumps(sch["properties"]["data"]))

    # 3. 10,000-entry write batch through call_args
    entries = [{"path": f"/batch/f{i:05d}.txt", "content": f"line {i}\n"} for i in range(10_000)]
    t0 = time.perf_counter()
    kw = call_args("write", {"entries": entries})
    dt = time.perf_counter() - t0
    assert isinstance(kw, dict) and len(kw["entries"]) == 10_000
    print(f"\n10,000-entry call_args('write', ...) succeeded in {dt * 1000:.1f} ms")


if __name__ == "__main__":
    main()
