"""Each guard of ``pool.py`` taken out in turn, and the case of ``faults.py`` that then fails. ``mutants.py LIBRARY``."""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
MUTANTS = {
    "the host's SIGPIPE mask": ("signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGPIPE})", "pass"),
    "the fork hook": ("os.register_at_fork(after_in_child=_let_go)", "pass"),
    "the worker's ignored signals": ("('SIGINT','SIGTERM','SIGHUP')", "()"),
    "the deadline": ("now - lane.sent >= self.deadline", "False"),
    "the check of a reply": ("if start != at or end < start or end > length:", "if False:"),
    "the hello": ("if hello != struct.pack", "if False and hello != struct.pack"),
}
for name, (was, now) in MUTANTS.items():
    with tempfile.TemporaryDirectory() as made:
        shutil.copytree(HERE, Path(made, "spike"))
        shutil.copytree(HERE.parent / "01", Path(made, "01"))
        target = Path(made, "spike", "pool.py")
        text = target.read_text()
        assert was in text, name
        target.write_text(text.replace(was, now))
        try:
            done = subprocess.run([sys.executable, str(Path(made, "spike/faults.py")), sys.argv[1]], capture_output=True, text=True, timeout=25)
            print(f"| {name} | exit {done.returncode} | after {done.stdout.split()[-1:]} |", flush=True)
        except subprocess.TimeoutExpired as late:
            print(f"| {name} | hung | after {(late.stdout or b'').split()[-1:]} |", flush=True)
