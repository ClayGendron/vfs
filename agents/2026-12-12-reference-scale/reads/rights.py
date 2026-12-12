"""Exercise the public policy seam and several rights transitions on a single live index."""

from __future__ import annotations

import argparse
import asyncio

from matrix import VERBS, compare
from pairs import HIDDEN, VISIBLE, observe
from seeks import scoped
from stores import CALLER, GLOB, SYSTEM, TARGET, WORD, emit, grant, must, store, write

from vfs.base import AsyncVirtualFileSystem
from vfs.decisions import Decision, policy
from vfs.models import Entry
from vfs.paths import Path
from vfs.steps import GrepStep, SearchStep  # noqa: TC001 — policy resolves annotations at runtime


async def host(engine: str) -> None:
    async with store(engine) as s:
        await write(s, VISIBLE)
        for path in VISIBLE:
            await grant(s, path)
        await must(s.rebuild())
        checks = []
        deny = False

        @policy
        async def gate(step: GrepStep | SearchStep) -> Decision:
            checks.append(type(step).__name__)
            return Decision.deny("closed") if deny else Decision.allow()

        fs = AsyncVirtualFileSystem(storage=s)
        controls = {}
        try:
            for state in ("control", "dirty"):
                if state == "dirty":
                    await write(s, HIDDEN)
                for stage in ("absent", "allow", "deny"):
                    if stage == "allow":
                        fs.add_policy(gate)
                    deny = stage == "deny"
                    for op in ("grep", "search"):
                        options = {"limit": 1} if op == "search" else {}
                        checks.clear()
                        with observe(False, True):
                            answer = await getattr(fs, op)(WORD, authority=CALLER, globs=GLOB, **options)
                        assert len(checks) == int(stage != "absent")
                        assert answer.success != deny
                        fields = answer.model_dump()
                        clean = controls.setdefault((stage, op), fields)
                        current = controls.setdefault((state, op), fields)
                        if not deny:
                            assert current == fields
                        emit(
                            {
                                "engine": engine,
                                "stage": stage,
                                "state": state,
                                "op": op,
                                "policy_calls": len(checks),
                                "changed": compare(clean, fields),
                                "hits": len(answer.rows),
                            }
                        )
                fs.remove_policy(gate)
        finally:
            await fs.close()


async def mutations(engine: str) -> None:
    async with store(engine) as s:
        owned = "/scope/mine.md"
        nested = "/scope/deep/granted.md"
        other = "/scope/deep/other.md"
        await write(s, {TARGET: WORD, nested: WORD, other: WORD + "/extra"})
        await grant(s, TARGET)
        await must(s.grant(path=Path("/scope"), principal="reader", level="add", authority=SYSTEM))
        await must(s.write(entries=[Entry(path=Path(owned), content=WORD)], authority=CALLER))
        await must(s.revoke(path=Path("/scope"), principal="reader", authority=SYSTEM))
        await must(s.rebuild())
        visible = {TARGET, owned}
        for change in ("initial", "group", "leave", "open", "close"):
            if change == "group":
                await grant(s, nested, "group:test")
                await must(s.add_member(group="group:test", member="reader", authority=SYSTEM))
                visible.add(nested)
            if change == "leave":
                await must(s.remove_member(group="group:test", member="reader", authority=SYSTEM))
                visible.remove(nested)
            if change in ("open", "close"):
                await must(
                    s.set_posture(
                        path=Path("/scope/deep"), posture=("read" if change == "open" else "none"), authority=SYSTEM
                    )
                )
                visible = {TARGET, owned, nested, other} if change == "open" else {TARGET, owned}
            result = {}
            for op in ("ls", "glob", "grep", "search"):
                options = {**VERBS[op], "authority": CALLER}
                if op == "search":
                    options["limit"] = 10
                raw = await must(getattr(s, op)(**options))
                with scoped(s, op, engine == "sqlite"):
                    candidate = await must(getattr(s, op)(**options))
                assert raw.model_dump() == candidate.model_dump(), (change, op, raw, candidate)
                if op in ("grep", "search"):
                    assert {str(row.path) for row in raw.rows} == visible, (change, op, raw)
                result[op] = len(raw.rows)
            emit({"engine": engine, "change": change, "equal": 4, "output": result})


async def run(engine: str) -> None:
    await host(engine)
    await mutations(engine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("engine", choices=["sqlite", "postgres"])
    asyncio.run(run(parser.parse_args().engine))
