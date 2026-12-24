"""Whether a worker forked by a server can run a program, by what its parent did with wasiverse before the fork.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 50 <python with wasiverse 0.1.0> -I <this file>

It asserts nothing. Linux and macOS only: Windows forks no process.
"""

from __future__ import annotations

import os
import subprocess
import sys

BEFORE = {
    "imported wasiverse": "import wasiverse",
    "read one manual": "import wasiverse; wasiverse.manual('jq')",
    "read the catalogue": "import wasiverse; wasiverse.catalog()",
    "ran a program": "import wasiverse; wasiverse.run('jq', ['-n', '1'])",
    "read the catalogue in a child process of its own": (
        "import subprocess, sys; "
        "subprocess.run([sys.executable, '-Ic', 'import wasiverse; wasiverse.catalog()'], check=True)"
    ),
}
CHILD = """
import os, warnings
warnings.simplefilter('ignore')
pid = os.fork()
if pid == 0:
    import wasiverse
    try:
        print('ran, exit', wasiverse.run('jq', ['-n', '1']).exit_code, flush=True)
    except Exception as error:
        print(type(error).__name__ + ':', str(error)[:110], flush=True)
    os._exit(0)
os.waitpid(pid, 0)
"""

for label, code in BEFORE.items():
    done = subprocess.run([sys.executable, "-Ic", code + "\n" + CHILD], capture_output=True, text=True, env=os.environ)
    print(f"the parent {label}: the child {done.stdout.strip()}{done.stderr.strip()[-200:]}")
