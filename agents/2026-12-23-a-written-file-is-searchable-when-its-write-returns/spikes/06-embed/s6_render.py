"""How long the bundled renderers run, and what a render on the offload pool does to the event loop beside it."""

from __future__ import annotations

import asyncio
import time
from functools import partial

from common import save
from samples import SAMPLES

from vfs.models.media import sniff_mime
from vfs.offload import call_offloaded, offload_pool
from vfs.rendering import RendererRegistry, RenderLimits, RenderSource


async def beside(work) -> tuple[object, float, float, int]:
    """Run *work* on the pool while the loop ticks each millisecond: the answer, its wall, the worst gap, the ticks."""
    worst, ticks, done = 0.0, 0, False

    async def tick() -> None:
        nonlocal worst, ticks
        last = time.perf_counter()
        while not done:
            await asyncio.sleep(0.001)
            now = time.perf_counter()
            worst, last, ticks = max(worst, now - last), now, ticks + 1

    beat = asyncio.create_task(tick())
    began = time.perf_counter()
    answer = await call_offloaded(offload_pool(), work)
    wall, done = time.perf_counter() - began, True
    await beat
    return answer, wall, worst, ticks


async def main() -> None:
    registry, limits = RendererRegistry.bundled(), RenderLimits()
    out = {"claims": sorted(registry.claims())}
    for label, (name, make) in SAMPLES.items():
        data = make()
        mime = sniff_mime(data[:16], ext=name.rsplit(".", 1)[-1])
        source = RenderSource(data, mime, name)
        cpu = time.process_time()
        rendering = registry.render(source, limits)
        cpu = time.process_time() - cpu
        _, wall, worst, ticks = await beside(partial(registry.render, source, limits))
        out[label] = {
            "bytes": len(data), "status": rendering.status, "chars": len(rendering.text or ""), "cpu_ms": round(cpu * 1e3, 1),
            "wall_on_pool_ms": round(wall * 1e3, 1), "worst_loop_gap_ms": round(worst * 1e3, 1), "loop_ticks": ticks,
        }  # fmt: skip
        print(label, out[label], flush=True)
    data = b"\x89PNG\r\n\x1a\n" + bytes(1000)
    made = registry.render(RenderSource(data, sniff_mime(data[:16]), "a.png"), limits)
    out["png"] = {"status": made.status, "detail": made.detail}
    # Four slow renders at once hold every offload worker: how long a grep's verify hop would wait behind them.
    name, make = SAMPLES["pdf 1 MB of text"]
    source = RenderSource(make(), "application/pdf", name)
    held = [asyncio.create_task(call_offloaded(offload_pool(), partial(registry.render, source, limits))) for _ in range(4)]
    await asyncio.sleep(0.05)
    began = time.perf_counter()
    await call_offloaded(offload_pool(), lambda: None)
    out["an empty hop behind four renders ms"] = round((time.perf_counter() - began) * 1e3, 1)
    await asyncio.gather(*held)
    save("s6_render", out)


if __name__ == "__main__":
    asyncio.run(main())
