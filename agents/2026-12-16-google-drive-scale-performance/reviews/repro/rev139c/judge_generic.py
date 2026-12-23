"""judge.py with the dialect's range source removed (the generic floor's clause fan), as the suite's tests do."""
import asyncio, os, sys
from dataclasses import replace
sys.path.insert(0, os.path.dirname(__file__))
from vfs.storage.backends.database.engine import EngineHost
_orig = EngineHost.profile
EngineHost.profile = property(lambda self: replace(_orig.fget(self), range_source=None))
import judge
asyncio.run(judge.run(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])))
