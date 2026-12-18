"""An embedding provider for tests whose vectors are named by a word the text holds, and whose calls are counted."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from vfs.embedding.provider import Embedded

if TYPE_CHECKING:
    from collections.abc import Sequence


class Scripted:
    """An embedding provider whose vectors are named by a word the text holds, and whose calls are counted."""

    model_id = "test/scripted@3"
    dimension = 3
    max_input_tokens: int | None = None
    max_batch_inputs = 64
    max_batch_tokens: int | None = None

    def __init__(self, table: dict[str, list[float]] | None = None, default: Sequence[float] = (0.0, 0.0, 1.0)) -> None:
        self.table = table or {}
        self.default = list(default)
        self.queries: list[str] = []
        self.documents: list[str] = []
        self.hold: asyncio.Event | None = None
        self.query_hold: asyncio.Event | None = None
        self.fail = False
        self.query_fails = False
        self.queries_cancelled = 0

    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text) // 4)

    async def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        if self.query_hold is not None:
            try:
                await self.query_hold.wait()
            except asyncio.CancelledError:
                self.queries_cancelled += 1
                raise
        if self.query_fails:
            raise RuntimeError("the query embedder is down")
        return self._vector(text)

    async def embed_documents(self, texts: Sequence[str]) -> Embedded:
        self.documents.extend(texts)
        if self.hold is not None:
            await self.hold.wait()
        if self.fail:
            raise RuntimeError("the embedder is down: " + texts[0])
        return Embedded([self._vector(text) for text in texts], 0)

    def _vector(self, text: str) -> list[float]:
        return next((vector for word, vector in self.table.items() if word in text), self.default)
