"""Plant, in process, the two faults the cut-short close test names."""
import os

from vfs.storage.backends.database import closing

_FAULT = os.environ.get("PLANT")

if _FAULT == "never":

    async def _never(self, dispose):
        if not self._in_hand:
            await dispose()

    closing.SessionGate.dispose_once_empty = _never

if _FAULT == "beneath":

    async def _beneath(self, dispose):
        await dispose()

    closing.SessionGate.dispose_once_empty = _beneath
