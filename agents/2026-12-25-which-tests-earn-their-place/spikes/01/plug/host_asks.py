"""Write, for each test, the requests its shell lines made of the vfs host; loaded with ``-p host_asks``."""
from __future__ import annotations
import collections, json, os
import pytest
from vfs.shell import host as host_module

ASKED: collections.Counter[str] = collections.Counter()
_answer = host_module._Host.answer


async def _counted(self, op, args):
    ASKED[op] += 1
    return await _answer(self, op, args)


host_module._Host.answer = _counted


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    ASKED.clear()
    try:
        return (yield)
    finally:
        with open(os.environ["HOST_ASKS"], "a") as out:
            out.write(json.dumps([item.nodeid, dict(ASKED)]) + "\n")
