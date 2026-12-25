Captured at `0b0dbfda` on 2026-12-25 by `timeout 90 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-1/part_1_who_passes_an_entry_a_key_it_lacks.py`.

- `Op` in `vfs.__all__`: True
- literal constructions read: {'Entry': 2403, 'Edge': 195}; with a keyword the model lacks: 0
- `Entry(path='/a.md', flavour=1)` builds: /a.md
- `Edge(..., flavour=1)` builds: x
- keys of a dump of `Entry` that are no field: ['parent_dir']
    - with `extra="forbid"` the dump is refused: ValidationError, extra_forbidden
- keys of a dump of `Edge` that are no field: []
    - with `extra="forbid"` the dump validates back
