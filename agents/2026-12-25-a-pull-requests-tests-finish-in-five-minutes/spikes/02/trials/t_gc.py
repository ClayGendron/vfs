"""Trial: everything collection made is set aside from the collector, so a pass visits what the tests made."""
import gc, os
import pytest

@pytest.hookimpl(trylast=True)
def pytest_collection_finish(session):
    if os.environ.get("T_GC"):
        gc.collect()
        gc.freeze()
        if n := int(os.environ.get("T_GC_THRESHOLD", "0")):
            gc.set_threshold(n, 10, 10)
