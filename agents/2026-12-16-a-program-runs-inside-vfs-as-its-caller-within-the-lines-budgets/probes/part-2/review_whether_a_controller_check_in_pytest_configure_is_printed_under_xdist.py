"""Review probe for part 2, round 2: whether a `pytest.UsageError` raised in `pytest_configure` on the controller is printed under xdist.

Run in the vfs project environment on this branch:

    cd /home/user/vfs && timeout 240 uv run --no-sync python <this file> <scratch dir>

It writes a two-file project whose `pytest_configure` raises where `config` has no `workerinput`, the shape of the
amended decision 24, and runs it with and without `-n 2`. It counts lines; it times nothing.
"""

import subprocess
import sys
from pathlib import Path

SCRATCH = Path(sys.argv[1]).resolve()
SCRATCH.mkdir(parents=True, exist_ok=True)
(SCRATCH / "conftest.py").write_text(
    "import pytest\n\n\ndef pytest_configure(config):\n    if not hasattr(config, 'workerinput'):\n"
    "        raise pytest.UsageError('programs not installed: js, python; fill them with: wasiverse-py download --all')\n",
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
    print("    the error's message printed:", "wasiverse-py download --all" in text)
    print("    INTERNALERROR lines:", sum(1 for line in text.splitlines() if line.startswith("INTERNALERROR")))
