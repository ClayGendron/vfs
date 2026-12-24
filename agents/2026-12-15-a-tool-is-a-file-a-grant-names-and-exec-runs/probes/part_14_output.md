# What the part 14 probe printed

Run on 2026-12-15 on the work branch, built on `dev` at `c279eb26`, Python 3.13.18, two SQLite databases in memory, by `uv run --no-sync python` on [the probe](part_14_what_two_skill_containers_answer_and_what_a_page_of_their_names_costs.py). The run ended with status 0 and wrote nothing to standard error but the warning of `uv` about `UV_NATIVE_TLS`. No Postgres leg was run.

the names this part adds, on dev:
  skill_paths in the constructor: False
  Skill.to_entries parameters: ['self']
  Skill(...).to_entries() paths: ['/.agents/skills/pdf', '/.agents/skills/pdf/SKILL.md']
  stat /.vfs/skills: rows [] errors ['vfs.not_found@/.vfs'] next_after None
  ls /.vfs/skills: rows [] errors ['vfs.not_found@/.vfs'] next_after None
  grant at /.vfs/skills/pdf: success True, errors []
  grants at /.vfs/skills/pdf: [('*', '/', 'read_write'), ('bob', '/.vfs/skills/pdf', 'read')]
  write beneath /.vfs/skills: [('vfs.invalid', "Invalid: Cannot mutate beneath the reserved tree '/.vfs'")]
  copy from beneath /.vfs/skills: [('vfs.invalid', "Invalid: Cannot mutate beneath the reserved tree '/.vfs'")]
  locate /.vfs/skills/pdf, exists asked: Location(path='/.vfs/skills/pdf', mount='/', storage_name='memory', storage_type='InMemoryStorage', storage_path='/.vfs/skills/pdf', exists=False, kind=None, note=None)
  resolve_path(''): /
  resolve_path('skills'): /skills
  resolve_path('/skills/'): /skills
  resolve_path('/a/.vfs/b'): /a/.vfs/b

the source rows, as a named caller who holds read at / and /team, none at /skills/hidden, list at /skills/listonly:
  ls /skills: rows ['/skills/a(directory,r)', '/skills/a-z(directory,r)', '/skills/a.(directory,r)', '/skills/dirshaped(directory,r)', '/skills/listonly(directory,r)', '/skills/loose.md(file,r)', '/skills/notaskill(directory,r)', '/skills/pdf(directory,r)'] errors [] next_after None
  ls /team/skills: rows ['/team/skills/hidden(directory,r)', '/team/skills/pdf(directory,r)', '/team/skills/zed(directory,r)'] errors [] next_after None
  tree /skills, paths in order: ['/skills/a', '/skills/a-z', '/skills/a-z/SKILL.md', '/skills/a.', '/skills/a./SKILL.md', '/skills/a/SKILL.md', '/skills/dirshaped', '/skills/dirshaped/SKILL.md', '/skills/dirshaped/SKILL.md/inner.txt', '/skills/listonly', '/skills/listonly/SKILL.md', '/skills/loose.md', '/skills/notaskill', '/skills/notaskill/readme.txt', '/skills/pdf', '/skills/pdf/SKILL.md', '/skills/pdf/scripts', '/skills/pdf/scripts/x.py']
  one stat of 12 manifests in two mounts: statements 11
    rows ['/skills/a/SKILL.md(file,r)', '/skills/a-z/SKILL.md(file,r)', '/skills/a./SKILL.md(file,r)', '/skills/pdf/SKILL.md(file,r)', '/skills/listonly/SKILL.md(file,-)', '/skills/dirshaped/SKILL.md(directory,r)', '/team/skills/pdf/SKILL.md(file,r)', '/team/skills/hidden/SKILL.md(file,r)', '/team/skills/zed/SKILL.md(file,r)'] errors ['vfs.not_found@/skills/hidden', 'vfs.not_found@/skills/notaskill/SKILL.md', 'vfs.not_found@/skills/missing'] next_after None
  read /skills/hidden/SKILL.md: rows [] errors ['vfs.not_found@/skills/hidden'] next_after None
  read /skills/listonly/SKILL.md: rows [] errors ['vfs.permission_denied@/skills/listonly/SKILL.md'] next_after None
  read /skills/dirshaped/SKILL.md: rows [] errors ['vfs.wrong_kind@/skills/dirshaped/SKILL.md'] next_after None
  read /skills/pdf/scripts/missing.py: rows [] errors ['vfs.not_found@/skills/pdf/scripts/missing.py'] next_after None
  one grep scoped to three units in two mounts: statements 29, paths ['/skills/pdf/SKILL.md', '/team/skills/hidden/SKILL.md', '/team/skills/zed/SKILL.md'], errors []
  glob **/*.py scoped to /skills/pdf: ['/skills/pdf/scripts/x.py']

a page of the merged names, by the sketch:
  whole: [('a', '/skills'), ('a-z', '/skills'), ('a.', '/skills'), ('hidden', '/team/skills'), ('listonly', '/skills'), ('pdf', '/skills'), ('zed', '/team/skills')], key None
  in order of the view path: True
  limit 1, slice 1: equal to the whole True, most calls for one page 9
  limit 1, slice 2: equal to the whole True, most calls for one page 6
  limit 1, slice 1000: equal to the whole True, most calls for one page 4
  limit 2, slice 1: equal to the whole True, most calls for one page 11
  limit 2, slice 2: equal to the whole True, most calls for one page 6
  limit 2, slice 1000: equal to the whole True, most calls for one page 4
  limit 3, slice 1: equal to the whole True, most calls for one page 15
  limit 3, slice 2: equal to the whole True, most calls for one page 10
  limit 3, slice 1000: equal to the whole True, most calls for one page 4

a pattern beneath one unit, a key from elsewhere, an error's fields, and a caller with no name:
  glob 'scripts/*.py' scoped to /skills/pdf: ['/skills/pdf/scripts/x.py']
  glob '*.py' scoped to /skills/pdf: ['/skills/pdf/scripts/x.py']
  glob '/skills/pdf/scripts/*.py' scoped to /skills/pdf: []
  grep with globs scripts/*.py and SKILL.md, scoped to /skills/pdf: ['/skills/pdf/SKILL.md']
  tree /skills/pdf after its manifest, limit 1: ['/skills/pdf/scripts'], next_after /skills/pdf/scripts
  tree /skills/pdf after /elsewhere/x: [('vfs.invalid', 'Invalid: the key is not in this listing')]
  read /skills/hidden/SKILL.md: vfs.not_found, path /skills/hidden, source /, data {'vfs.target': '/skills/hidden/SKILL.md'}
  read /team/skills/pdf/SKILL.md/x: vfs.wrong_kind, path /team/skills/pdf/SKILL.md, source /team, data {'kind': 'file', 'vfs.target': '/team/skills/pdf/SKILL.md/x'}
  the columns of a default stat row: ['content_hash', 'created_at', 'deleted_at', 'executable', 'kind', 'mime_type', 'path', 'render_status', 'size_bytes', 'source', 'updated_at', 'version', 'vid']
  no name, ls /skills: rows [] errors ['vfs.unauthenticated@/skills'] next_after None
  no name, stat of two manifests: rows [] errors ['vfs.unauthenticated@/skills/pdf/SKILL.md', 'vfs.unauthenticated@/skills/zz/SKILL.md'] next_after None
  no name, ls /team/skills: rows ['/team/skills/hidden(directory)', '/team/skills/pdf(directory)', '/team/skills/zed(directory)'] errors [] next_after None

a container of 2,000 units, a page of 50:
  from the start: ls answered 50 rows in 9 statements, stat answered 50 manifests in 4 statements
  from the middle: ls answered 50 rows in 5 statements, stat answered 50 manifests in 4 statements
  from the start again: ls answered 50 rows in 5 statements, stat answered 50 manifests in 4 statements
```
