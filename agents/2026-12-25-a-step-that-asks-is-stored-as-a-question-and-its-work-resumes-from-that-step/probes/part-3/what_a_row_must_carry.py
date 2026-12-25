"""What a job's row must carry back: an authority, a preview with hostile text, and a lifetime past the calendar.

Run with: uv run python <this file>. No database is opened but for one time written to each engine.
"""

import asyncio
import dataclasses
import json
from datetime import UTC, datetime, timedelta

import pydantic
import sqlalchemy as sa
from job_store_prototype import Clock, places

import vfs.authority as authority_module
from vfs import Authority, Principal, VirtualFileSystem
from vfs.storage.request_keys import canonical_json


@dataclasses.dataclass(frozen=True, slots=True, kw_only=True)
class Line:
    text: str


def principal(p):
    return {"sub": p.sub, "kind": p.kind, "scopes": sorted(p.scopes)}


def record(a):
    subjects = sorted((principal(p) for p in a.subjects), key=canonical_json)
    return {"subjects": subjects, "actor": principal(a.actor), "provenance": a.provenance,
            "narrowing": a.narrowing.value, "source_identity": a.source_identity, "session_folder": a.session_folder}


def rebuilt(r):
    def back(p):
        return Principal(p["sub"], kind=p["kind"], scopes=frozenset(p["scopes"]))
    return Authority(subjects=frozenset(map(back, r["subjects"])), actor=back(r["actor"]), provenance=r["provenance"],
                     narrowing=authority_module.Narrowing(r["narrowing"]), source_identity=r["source_identity"],
                     session_folder=r["session_folder"], door=authority_module._DOOR)


def attempt(call):
    try:
        return repr(call())
    except Exception as failure:
        return f"{type(failure).__name__}"


async def times() -> None:
    async with places() as made:
        for label, make in made:
            store = make(Clock())
            await store.ensure_ready()
            meta = store.tables.meta
            for stamp in (datetime(9999, 1, 1, tzinfo=UTC), datetime.max.replace(tzinfo=UTC)):
                async def fn(t, stamp=stamp):
                    await t.execute(sa.update(meta).values(created_at=stamp))
                    return (await t.execute(sa.select(meta.c.created_at))).scalar_one()
                back = await store.commit(fn)
                back = back if back.tzinfo else back.replace(tzinfo=UTC)
                print(f"  {label}: {stamp.isoformat()} comes back equal:", back == stamp)


def main() -> None:
    ann, bob = Principal("ann", scopes=frozenset({"a", "b"})), Principal("bob")
    bot = Principal("bot", kind="service")
    made = [Authority.of(ann), Authority.on_behalf_of({ann, bob}, actor=bot, source_identity="desk"),
            Authority.on_behalf_of({ann}, actor=bot).in_session("/tmp/ann/s1"), Authority.system()]
    print("authorities that come back equal from their JSON:",
          sum(rebuilt(json.loads(canonical_json(record(a)))) == a for a in made), "of", len(made))
    people = {Principal(f"person-{n:03d}" + "x" * 245) for n in range(64)}
    print("characters of 64 subjects at the longest name:",
          len(canonical_json(record(Authority.on_behalf_of(people, actor=bot)))))

    fs = VirtualFileSystem()
    root = Authority.system()
    print("a write of a lone surrogate is taken:", fs.write(path="/a.txt", content="x\ud800y", authority=root).success)
    kept = fs.read("/a.txt", authority=root)
    print("and read back as:", ascii(kept.rows[0].content if kept.success else str(kept)))
    fs.close()
    line = Line(text="x\ud800\x00y")
    adapter = pydantic.TypeAdapter(Line)
    print("pydantic writes that text as JSON:", attempt(lambda: adapter.dump_json(line)))
    print("pydantic checks a value that holds it:", attempt(lambda: adapter.validate_python({"text": line.text})))
    print("canonical JSON and back is equal:", Line(**json.loads(canonical_json({"text": line.text}))) == line)
    print("a year past the calendar:", attempt(lambda: datetime.now(UTC) + timedelta.max))
    print("the latest time a row may lapse:")
    asyncio.run(times())


main()
