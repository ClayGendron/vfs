"""OFF names the levers to switch off (c, e, f); REPEAT runs the three racing tests that many times each."""

import gc, os, pytest

OFF = os.environ.get("OFF", "")
N = int(os.environ.get("REPEAT", "0"))
LOG = os.environ.get("RACELOG")
NAMES = {
    "test_a_listing_beside_a_hidden_directory_reads_none_of_its_deleted_rows",
    "test_a_close_cut_short_leaves_the_dispose_to_the_last_session",
    "test_the_claim_is_committed_before_the_request_is_handed_on",
}


@pytest.hookimpl(trylast=True)
def pytest_configure():
    pass


@pytest.hookimpl(tryfirst=True)
def pytest_sessionstart():
    from sqlalchemy import MetaData
    from tests.support import replayed_tables, shared_statements

    if "e" in OFF:
        MetaData.create_all = replayed_tables.SQLALCHEMYS_OWN
    if "f" in OFF:
        shared_statements.core.create_async_engine = shared_statements._OWN


@pytest.hookimpl(wrapper=True, tryfirst=True)
def pytest_collection_finish():
    r = yield
    if "c" in OFF:
        gc.unfreeze()
        gc.set_threshold(*gc.get_threshold()[:2], 10)
    return r


def pytest_generate_tests(metafunc):
    if N and metafunc.function.__name__ in NAMES:
        metafunc.fixturenames.append("race_round")
        metafunc.parametrize("race_round", range(N))


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(items):
    import random

    keep = [
        i
        for i in items
        if not (
            getattr(i, "originalname", "") in NAMES
            and N
            and not ("glob-sqlite" in i.name or "in a file" in i.name or ("handed_on" in i.name and "sqlite" in i.name))
        )
    ]
    if N:
        random.Random(7).shuffle(keep)
    items[:] = keep


@pytest.fixture(autouse=True)
def _tell(request, monkeypatch):
    if LOG and "reads_none_of_its_deleted" in request.node.name:
        m = request.module
        own = m._listing_cost
        seen = []

        async def cost(storage, mp, verb):
            t = lambda: (lambda a: "none" if a is None else "done" if a.done() else "running")(storage._host._analysis)
            b = t()
            r = await own(storage, mp, verb)
            seen.append((b, t()))
            return r

        monkeypatch.setattr(m, "_listing_cost", cost)
        yield
        with open(LOG, "a") as f:
            f.write(f"{seen[-1][0]} {seen[-1][1]}\n")
    else:
        yield
