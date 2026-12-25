Captured 2026-12-25 on `0b0dbfda` by `uv run python probes/part-3/what_a_dotted_factory_meets.py`.

- the installed command's first line runs #! a file in the bin folder
- a module in the current folder, asked for by a script in another folder, as `vfs` is: not found
- a module in the current folder, asked for by the same script with PYTHONPATH naming the folder: found
- a module in the current folder, asked for by python -m, as `python -m vfs.cli` is: found
- a provider without the member, against a protocol that has it: False
