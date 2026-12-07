"""Facts of the tree at 52e28207 that the spec for the character budget cites."""
import inspect

from vfs.models import EntryRow, GrepHit, Node, SearchHit
from vfs.ops import ALL_OPS
from vfs.params import PARAMS
from vfs.paths import Path
from vfs.result_errors import ErrorKind, Severity, classified
from vfs.results import ANSWERS, Grants, Graph, Maintenance, Outcome, Ranking, Rows, Run
from vfs.results import render

print("ALL_OPS", len(ALL_OPS), "exec" in ALL_OPS, "run" in ALL_OPS)
for cls in (Outcome, Rows, Run, Grants, Graph, Maintenance, Ranking):
    print(cls.__name__, "to_str defined on", [c.__name__ for c in cls.__mro__ if "to_str" in c.__dict__][0], inspect.signature(cls.to_str))
for fn in ("render_result", "render_errors", "render_graph", "render_grants"):
    print(fn, inspect.signature(getattr(render, fn)))
print("budget constant", hasattr(render, "RENDER_CHARACTER_BUDGET"))
print("read range", [p.name for p in PARAMS["read"]])
print("exec params", [p.name for p in PARAMS["exec"]])

# 10,000 read rows each with the pending-render warning.
rows = tuple(EntryRow(path=Path(f"/bin/f{i:05}.pdf"), content="x") for i in range(10_000))
errors = [
    classified(ErrorKind.unavailable, Path(f"/bin/f{i:05}.pdf"), severity=Severity.warning, retryable=True,
               detail="the binary awaits a rendering; run rebuild", data={"render_status": "pending"})
    for i in range(10_000)
]
result = Rows[EntryRow](ops=("read",), rows=rows, errors=errors)
text = result.to_str()
section = text.split("\n\n")[-1]
print("read 10k: text", len(text), "errors section", len(section), "lines", section.count("\n") + 1)
rolled = Rows[EntryRow].from_payload(result.to_payload(max_errors=100))
rtext = rolled.to_str()
rsection = rtext.split("\n\n")[-1]
print("rolled: entries", len(rolled.errors), "section chars", len(rsection), "ends", rsection[-24:])

# Run text today.
print(repr(Run(stdout="a\nb\n", errors=[classified(ErrorKind.not_found, Path("/x"), severity=Severity.warning)]).to_str()))
