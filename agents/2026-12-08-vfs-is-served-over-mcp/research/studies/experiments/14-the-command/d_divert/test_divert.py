"""Probe D: the diversion as decided, descriptor 1 and sys.stdout both pointed at standard error.

An APP-like module prints and writes to descriptor 1 at import and in its factory, under capfd.
Run, from d_divert/: uv run pytest -c pytest.ini -p no:cacheprovider -n 2 -q test_divert.py, and again with -p no:xdist.
Run under the parallel suite's plugin with two workers and with none; d_divert.out holds both runs.
"""

import contextlib
import importlib
import os
import sys


@contextlib.contextmanager
def divert_standard_output():
    sys.stdout.flush()
    saved = os.dup(1)
    os.dup2(2, 1)
    try:
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        sys.stdout.flush()
        os.dup2(saved, 1)
        os.close(saved)


APP = (
    "import os\n"
    "print('printed at import')\n"
    "os.write(1, b'os.write at import\\n')\n"
    "def make():\n"
    "    print('printed in the factory')\n"
    "    os.write(1, b'os.write in the factory\\n')\n"
    "    return object()\n"
)


def test_an_app_that_prints_at_import_and_in_its_factory_reaches_standard_error(capfd, tmp_path, monkeypatch):
    (tmp_path / "probe_app.py").write_text(APP)
    monkeypatch.syspath_prepend(str(tmp_path))
    with divert_standard_output():
        module = importlib.import_module("probe_app")
        module.make()
    out, err = capfd.readouterr()
    assert out == ""
    for line in ("printed at import", "os.write at import", "printed in the factory", "os.write in the factory"):
        assert line in err
    assert sys.stdout is not sys.stderr


def test_after_the_diversion_standard_output_is_descriptor_1_again(capfd):
    with divert_standard_output():
        pass
    os.write(1, b"after\n")
    out, _ = capfd.readouterr()
    assert out == "after\n"
