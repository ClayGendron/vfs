"""Dense synthetic one-chunk files. Expand three real VFS templates and feed native builders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sqlalchemy import delete, func, insert, select, update
from stores import TARGET, WORD, grant, must, write

from vfs.models.lexical import BlockRow, SummaryRow, lexical_builder
from vfs.models.postings import postings_builder

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage

BANDS = (100, 1_000, 10_000, 50_000, 100_000, 500_000)
ROOT = "/g" * len(BANDS)
UNDER = dict(zip(BANDS, ["/g" * i for i in reversed(range(1, len(BANDS) + 1))], strict=True))
HOT = f"{ROOT}/hot.md"
COLD = f"{ROOT}/cold.md"
SAMPLES = {TARGET: WORD + " haystack", HOT: WORD + " " + WORD, COLD: "haystack"}
TOP = 2_000_000
PAGE = 16_384


@dataclass
class Population:
    storage: DatabaseStorage
    count: int = 0
    outside: int = 0

    async def seed(self) -> None:
        s = self.storage
        await write(s, SAMPLES)
        for n, parent in UNDER.items():
            for path in (parent, TARGET):
                await grant(s, path, f"v{n}")
        await must(s.rebuild())
        t = s._host.tables
        # Keep the visible marker's identity fixed. Hidden candidates sort ahead of it.
        async with s._host.engine.begin() as conn:
            await conn.execute(update(t.entry).where(t.entry.c.path == TARGET).values(id=TOP))
        self.count = 3
        self.outside = 3

    async def grow(self, size: int, visible: int) -> None:
        """All files except the scope's marker and hidden siblings live in nested grant bands."""
        for n, name in UNDER.items():
            if n > visible or n <= self.outside:
                continue
            # 1,001 out-of-scope matches outrank the marker once the caller sees all of them.
            strong = min(n, 1003) - self.outside
            if strong > 0:
                await self._copies(name, HOT, strong)
                self.outside += strong
            if n > self.outside:
                await self._copies(name, COLD, n - self.outside)
                self.outside = n
        if self.count < size:
            await self._copies("/scope", HOT, size - self.count)
        assert self.count == size
        await self._repost()

    async def _copies(self, parent: str, model: str, number: int) -> None:
        """Each new body matches the seed, including its fingerprint, source and token count."""
        host = self.storage._host
        t = host.tables
        pg = host.engine.dialect.name == "postgresql"
        entries = t.entry.fullname
        chunks = t.chunks.fullname
        content = t.content.fullname
        docs = t.lex_docs.fullname
        segments = t.segments.fullname
        for offset in range(0, number, 50_000):
            take = min(number - offset, 50_000)
            lo = self.count + 101
            hi = lo + take - 1
            seq = (
                f"select generate_series({lo},{hi})"
                if pg
                else f"select {lo} union all select i+1 from series where i<{hi}"
            )
            identity = "cast(lpad(to_hex(i),32,'0') as uuid)" if pg else "cast(printf('%016x',i) as blob)"
            name = "'f'||i||'.md'"
            fields = ", ".join(
                c.name for c in t.entry.columns if c.name not in {"id", "entry_id", "parent_id", "path", "name"}
            )
            where = f"id between {lo} and {hi}"
            sql = [
                f"with recursive series(i) as ({seq}) "
                f"insert into {entries}(id,entry_id,parent_id,path,name,{fields}) "
                f"select i,{identity},(select entry_id from {entries} where path='{parent}'),"
                f"'{parent}/'||{name},{name},{fields} from {entries} cross join series where path='{model}'",
                f"insert into {content}(entry_id,created_at,content) select entry_id,created_at,'{SAMPLES[model]}' "
                f"from {entries} where {where}",
                f"insert into {chunks}(id,entry_id,chunk_index,line_start,line_end,content_hash,encoded,content) "
                f"select id,entry_id,0,1,1,content_hash,false,'{SAMPLES[model]}' from {entries} where {where}",
                f"insert into {docs}(epoch,chunk_id,entry_id,dl) select 1,id,entry_id,{len(SAMPLES[model].split())} "
                f"from {entries} where {where}",
                f"insert into {segments}(segment,entry_id) select '{parent.rsplit('/', 1)[1]}',entry_id from {entries} "
                f"where {where}",
            ]
            async with host.engine.begin() as conn:
                for stmt in sql:
                    await conn.exec_driver_sql(stmt)
            self.count += take

    async def _repost(self) -> None:
        """Rebuild all postings from stored text, indexed by the real file and chunk keys."""
        host = self.storage._host
        t = host.tables
        grams, terms = postings_builder(), lexical_builder()
        async with host.engine.begin() as conn:
            e, c, d = t.entry.c, t.chunks.c, t.lex_docs.c
            for table in [t.entry, t.chunks, t.segments, t.lex_docs, t.content]:
                await conn.exec_driver_sql("ANALYZE " + table.fullname)
            for table in [t.lex_postings, t.lex_df, t.posting_list]:
                await conn.execute(delete(table))
            # The three texts are already lowercase ASCII. No case folding changes their byte strings.
            source = select(e.id, c.content).join(t.chunks, c.entry_id == e.entry_id).order_by(e.id)
            count = 0
            async for rows in (await conn.stream(source)).partitions(PAGE):
                grams.add_docs([(r.id, r.content.encode()) for r in rows])
                count += len(rows)
            assert count == self.count
            source = select(c.id, c.content, d.dl).join(t.lex_docs, d.chunk_id == c.id).order_by(c.id)
            async for rows in (await conn.stream(source)).partitions(PAGE):
                assert terms.add_docs([(r.id, r.content) for r in rows]) == [r.dl for r in rows]
            n, avg = terms.finish()
            assert n == self.count
            assert (await conn.scalar(select(func.count()).select_from(t.content))) == n
            await conn.execute(update(t.lex_stats).values(n_docs=n, avg_dl=avg))
            while batch := grams.next_batch(8 << 20):
                await conn.execute(
                    insert(t.posting_list),
                    [
                        {"epoch": 1, "gram_key": k, "postings": b, "doc_count": num, "byte_size": len(b)}
                        for k, b, num in batch
                    ],
                )
            while batch := terms.next_df_batch(128):
                await conn.execute(insert(t.lex_df), [dict(epoch=1, **SummaryRow(*r)._asdict()) for r in batch])
            while batch := terms.next_batch(512):
                await conn.execute(insert(t.lex_postings), [dict(epoch=1, **BlockRow(*r)._asdict()) for r in batch])
            for table in [t.lex_postings, t.lex_df, t.posting_list]:
                await conn.exec_driver_sql("ANALYZE " + table.fullname)
