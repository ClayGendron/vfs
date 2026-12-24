"""A probe plugin: every head ranking first waits for its manuals' vectors, the timing a later search sees."""
import vfs.manual_search as ms
import vfs.mcp_servers.fanout as fanout

_real = ms.rank_parts


async def _eager(parts, search, *, errors=()):
    for part in parts:
        if part.vectors is not None:
            part.vectors.want(part.pending)
            await part.vectors.settled()
    return await _real(parts, search, errors=errors)


def pytest_configure(config):
    ms.rank_parts = _eager
    fanout.rank_parts = _eager
