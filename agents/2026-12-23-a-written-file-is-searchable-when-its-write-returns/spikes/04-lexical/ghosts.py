"""What a partial caller's statistics count between a rewrite and the next refresh, on the live tree.

    uv run python ghosts.py

``/pub/plan.txt`` first holds a word ``bob`` may not see, is indexed, is rewritten without it, and only then is ``bob``
let read ``/pub``. The run records what ``search`` exports to ``bob`` before and after a refresh, and the statements a search issues.
"""

from __future__ import annotations

import asyncio

from common import SCRATCH, save
from sqlalchemy import event

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage


async def main() -> None:
    target = SCRATCH / "ghosts.db"
    target.unlink(missing_ok=True)
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{target}")
    system, bob = Authority.system(), Authority.of(Principal("bob"))

    async def put(files: dict[str, str]) -> None:
        entries = [Entry(path=Path(p), content=body) for p, body in files.items()]
        result = await storage.write(entries=entries, parents=True, authority=system)
        assert result.success, result.errors

    log: list[dict[str, object]] = []

    async def look(moment: str, query: str, authority) -> None:
        issued: list[str] = []
        listen = lambda _c, _u, sql, *_: issued.append(sql)  # noqa: E731
        engine = storage._host.engine.sync_engine
        event.listen(engine, "before_cursor_execute", listen)
        kwargs = {"authority": authority or system}
        result = await storage.search(query=query, **kwargs)
        event.remove(engine, "before_cursor_execute", listen)
        stats = result.lexical_stats or {}
        log.append(
            {
                "moment": moment,
                "caller": "bob" if authority else "whole view",
                "query": query,
                "paths": [str(r.path) for r in result.rows],
                "n_docs": stats.get("n_docs"),
                "df": {t: v["df"] for t, v in stats.get("terms", {}).items()},
                "statements": len(issued),
                "tables_read": [
                    "+".join(
                        sorted(
                            {
                                w.strip('",()')
                                for w in sql.split()
                                if w.strip('",()').startswith("vfs_") and "." not in w
                            }
                        )
                    )
                    for sql in issued
                ],
            }
        )

    hidden = {f"/hr/{i}.txt": f"payroll note {i}\n" for i in range(5)}
    await put({"/pub/plan.txt": "falcon merger draft\n", "/pub/faq.txt": "lantern faq\n", **hidden})
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=system)).success
    assert (await storage.rebuild()).success
    await look("indexed", "falcon lantern", None)
    await put({"/pub/plan.txt": "lantern roadmap\n"})
    granted = await storage.grant(path=Path("/pub"), principal="bob", level="read", authority=system)
    assert granted.success, granted.errors
    for who in (None, bob):
        await look("rewritten, then granted, no refresh", "falcon lantern", who)
    assert (await storage.refresh()).success
    for who in (None, bob):
        await look("refreshed", "falcon lantern", who)
    await storage.close()
    save("ghosts.json", log)
    for row in log:
        print(row)


asyncio.run(main())
