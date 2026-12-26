"""The faults that moved a row, and those of the rows of low confidence, tried again with the final set deselected."""
import importlib.util, pathlib
def book(name):
    s = importlib.util.spec_from_file_location(name, pathlib.Path(__file__).with_name(f"book_{name}.py"))
    b = importlib.util.module_from_spec(s); s.loader.exec_module(b)
    return b.MUTANTS
ALL = {**book("fixes"), **book("thin"), **book("big")}
KEYS = "TR-lowpoint TR-back-edge TR-minimal-last CL-member-strip SC-hint-rev FX-first-touch FX-redrive-classify FX-merge-same-error FX-merge-no-dedup CP-chunk-2000"
MUTANTS = {k + ".final": {**ALL[k], "drop": "final-cut"} for k in KEYS.split()}
