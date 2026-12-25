# Read and write at a mount point is not read of every file beneath it

Output of [part_2_who_may_run_a_mounts_pass.py](part_2_who_may_run_a_mounts_pass.py) at `0b0dbfda`, run on 2026-12-25. The in-memory store.

- the caller reads /secret/plan.md: success=False kinds=['vfs.not_found']
- the caller runs install_extensions('/'), the check a pass will use: success=True
