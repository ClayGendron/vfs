# Probes of SQLAlchemy 2.1 under vfs

Each runs from the root of the repository, in its environment, against the SQLAlchemy release that stands first on `PYTHONPATH`. The environment's own release, 2.0.52, is the control and needs no path.

```bash
sa=$(mktemp -d)
uv pip install --no-deps --target "$sa" sqlalchemy==2.1.10
probes=agents/2026-12-23-vfs-runs-on-sqlalchemy-2-1/probes
PYTHONPATH=$sa uv run --no-sync python $probes/p01_a_commit_on_a_closed_connection.py
PYTHONPATH=$sa uv run --no-sync python $probes/p02_what_vfs_meets.py
```

The four test files, as the code is and then with the version question on a cursor of its own:

```bash
files="tests/storage/database/test_core.py tests/storage/database/test_commits.py tests/storage/database/test_drivers.py tests/test_url.py"
PYTHONPATH=$sa uv run --no-sync python -m pytest -n 0 -q $files
PYTHONPATH=$sa:$probes uv run --no-sync python -m pytest -p p03_a_cursor_of_its_own -n 0 -q $files
```
