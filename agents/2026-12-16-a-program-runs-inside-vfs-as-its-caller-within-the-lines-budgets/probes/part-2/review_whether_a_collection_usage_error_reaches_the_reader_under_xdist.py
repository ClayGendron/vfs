"""Review probe for part 2: what a run under pytest-xdist prints when `pytest_collection_modifyitems` raises `pytest.UsageError`.

Run in the vfs project environment on this branch:

    cd /home/user/vfs && timeout 240 uv run --no-sync python <this file> <scratch dir>

It writes a two-file test project under <scratch dir>, whose hook raises the error decision 23 names, and runs it
with and without `-n 2`, as the suite's `addopts` run it with `-n auto`. It counts lines; it times nothing.
"""

import subprocess
import sys
from pathlib import Path

SCRATCH = Path(sys.argv[1]).resolve()
SCRATCH.mkdir(parents=True, exist_ok=True)
(SCRATCH / "conftest.py").write_text(
    "import pytest\n\n\ndef pytest_collection_modifyitems(config, items):\n"
    "    raise pytest.UsageError('program jq is absent; fill it with: wasiverse-py download --programs jq')\n",
    encoding="utf-8",
)
(SCRATCH / "test_a.py").write_text("def test_one():\n    assert True\n", encoding="utf-8")
for extra in ([], ["-n", "2"]):
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-c", "/dev/null", "--rootdir", str(SCRATCH), *extra, str(SCRATCH)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    text = out.stdout + out.stderr
    print(f"--- pytest {' '.join(extra) or '(no xdist)'}: exit {out.returncode}")
    print("    the error's message printed:", "wasiverse-py download --programs jq" in text)
    print("    INTERNALERROR lines:", sum(1 for line in text.splitlines() if line.startswith("INTERNALERROR")))
    print("    last line:", text.strip().splitlines()[-1])
