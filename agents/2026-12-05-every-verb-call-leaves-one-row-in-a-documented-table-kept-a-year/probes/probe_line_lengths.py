"""Measure the lengths of shell lines and their outputs in a directory of recorded sessions.

The records are JSON lines whose messages hold `tool_use` blocks named
`Bash` and the `tool_result` blocks that answer them. It prints counts
and percentiles only, never a line's or an output's text, and stops
itself after DEADLINE seconds and reports what it had scanned.

    uv run python agents/2026-12-05-every-verb-call-leaves-one-row-in-a-documented-table-kept-a-year/probes/probe_line_lengths.py <directory>
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

DEADLINE = 90.0
BOUNDS = (1_024, 2_048, 4_096, 8_192, 16_384, 32_768, 65_536)


def percentile(sorted_values: list[int], q: float) -> int:
    if not sorted_values:
        return 0
    index = min(len(sorted_values) - 1, int(q * len(sorted_values)))
    return sorted_values[index]


def result_text(content: object) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(block.get("text", "") for block in content if isinstance(block, dict))
    return ""


def report(name: str, values: list[int]) -> None:
    values.sort()
    total = len(values)
    print(f"== {name}: {total:,} measured")
    if not total:
        return
    for q in (0.50, 0.90, 0.95, 0.99, 0.999):
        print(f"   p{q * 100:g}: {percentile(values, q):,} chars")
    print(f"   max: {values[-1]:,} chars")
    print(f"   mean: {sum(values) / total:,.0f} chars")
    for cap in (4_096, 8_192, 16_384):
        print(f"   mean when cut at {cap:,}: {sum(min(v, cap) for v in values) / total:,.0f} chars")
    for bound in BOUNDS:
        over = sum(1 for value in values if value > bound)
        print(f"   over {bound:>6,}: {over:>7,}  ({over / total:.3%})")


def main() -> None:
    root = Path(sys.argv[1]).expanduser()
    started = time.monotonic()
    commands: list[int] = []
    heredoc_commands: list[int] = []
    outputs: list[int] = []
    files = scanned = 0
    stopped_early = False
    for path in sorted(root.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True):
        if time.monotonic() - started > DEADLINE:
            stopped_early = True
            break
        files += 1
        bash_ids: set[str] = set()
        try:
            handle = path.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with handle:
            for line in handle:
                scanned += 1
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                message = record.get("message") if isinstance(record, dict) else None
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, list):
                    continue
                for block in content:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_use" and block.get("name") == "Bash":
                        command = (block.get("input") or {}).get("command")
                        if isinstance(command, str):
                            commands.append(len(command))
                            if "<<" in command:
                                heredoc_commands.append(len(command))
                            bash_ids.add(block.get("id", ""))
                    elif block.get("type") == "tool_result" and block.get("tool_use_id") in bash_ids:
                        outputs.append(len(result_text(block.get("content"))))
    print(f"files read: {files:,}; lines read: {scanned:,}; stopped early: {stopped_early}")
    report("shell lines", commands)
    report("shell lines holding a here-document", heredoc_commands)
    report("outputs of shell lines (as the harness kept them)", outputs)


if __name__ == "__main__":
    main()
