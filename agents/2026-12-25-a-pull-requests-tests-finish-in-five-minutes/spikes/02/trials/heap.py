import gc, time, collections, resource, pytest
def look(where, tr):
    t=time.perf_counter(); gc.collect(); dt=time.perf_counter()-t
    objs=gc.get_objects(); c=collections.Counter(str(type(o)) for o in objs)
    tr.append(f"{where}: {len(objs)} objects, full pass {dt:.2f} s, rss {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1024} MB; " + ", ".join(f"{k} {v}" for k,v in c.most_common(14)))
OUT=[]
@pytest.hookimpl(tryfirst=True)
def pytest_collection(session): look("before collection", OUT)
@pytest.hookimpl(trylast=True)
def pytest_collection_finish(session): look("after collection", OUT)
def pytest_sessionfinish(session): look("end", OUT)
def pytest_terminal_summary(terminalreporter):
    for l in OUT: terminalreporter.write_line(l)
