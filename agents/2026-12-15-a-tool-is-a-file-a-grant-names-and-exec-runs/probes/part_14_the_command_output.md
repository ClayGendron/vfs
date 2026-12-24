# The output of the probe for part 14, the command

Run on 2026-12-15 on the work branch, built on `dev` at `c279eb26`, by `uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_14_what_a_glob_for_skill_manifests_answers_and_what_it_reads.py`. Python 3.13, SQLite. The exit status was 0. Run again on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`: every line was printed as below but the count of statements for a page of 5 among 2,000 other files, which was 8 and is 10, and is given as that run printed it.

## What `glob` and `read` answer

- glob 'SKILL.md' kind=file as the system: 4 statements; rows ['/home/ann/notes/deep/er/review/SKILL.md(file)', '/skills/hidden/SKILL.md(file)', '/skills/listonly/SKILL.md(file)', '/skills/pdf/SKILL.md(file)', '/skills/plain/SKILL.md(file)', '/skills/renamed/SKILL.md(file)', '/skills/wide/SKILL.md(file)', '/team/tools/zed/SKILL.md(file)'] errors [] next_after None
- glob '**/SKILL.md' kind=file as the system: 4 statements; rows ['/home/ann/notes/deep/er/review/SKILL.md(file)', '/skills/hidden/SKILL.md(file)', '/skills/listonly/SKILL.md(file)', '/skills/pdf/SKILL.md(file)', '/skills/plain/SKILL.md(file)', '/skills/renamed/SKILL.md(file)', '/skills/wide/SKILL.md(file)', '/team/tools/zed/SKILL.md(file)'] errors [] next_after None
- glob 'SKILL.md' kind=file as ann: 16 statements; rows ['/home/ann/notes/deep/er/review/SKILL.md(file)', '/skills/listonly/SKILL.md(file)', '/skills/pdf/SKILL.md(file)', '/skills/plain/SKILL.md(file)', '/skills/renamed/SKILL.md(file)', '/skills/wide/SKILL.md(file)', '/team/tools/zed/SKILL.md(file)'] errors [] next_after None
- glob '**/SKILL.md' kind=file as ann: 8 statements; rows ['/home/ann/notes/deep/er/review/SKILL.md(file)', '/skills/listonly/SKILL.md(file)', '/skills/pdf/SKILL.md(file)', '/skills/plain/SKILL.md(file)', '/skills/renamed/SKILL.md(file)', '/skills/wide/SKILL.md(file)', '/team/tools/zed/SKILL.md(file)'] errors [] next_after None
- glob scoped to /team as ann: rows ['/team/tools/zed/SKILL.md(file)'] errors [] next_after None
- glob 'skill.md' as ann: rows ['/skills/lower/skill.md(file)'] errors [] next_after None
- glob paged at limit=2 as ann: 4 pages; equal to the sorted whole: True
- read of the 7 manifests, range=(0, 8192), as ann: 8 statements
  - row /home/ann/notes/deep/er/review/SKILL.md: content is str, 69 bytes
  - row /skills/pdf/SKILL.md: content is str, 74 bytes
  - row /skills/plain/SKILL.md: content is str, 25 bytes
  - row /skills/renamed/SKILL.md: content is str, 87 bytes
  - row /skills/wide/SKILL.md: content is str, 8192 bytes
  - row /team/tools/zed/SKILL.md: content is str, 60 bytes
  - error vfs.permission_denied@/skills/listonly/SKILL.md
- read of /skills/wide/SKILL.md, range=(0, 29), which ends inside a character: 30 bytes of str

## A sketch of the listing, as ann

- /home/ann/notes/deep/er/review\tthe review skill
- /skills/pdf\tFill forms. Use for PDFs.
- not listed, /skills/plain: no frontmatter
- not listed, /skills/renamed: name 'another-name' is not the directory's
- not listed, /skills/wide: frontmatter not closed in what was read
- /team/tools/zed\tthe zed skill

## A line today

- `glob -t f SKILL.md`: status 0; stdout '/home/ann/notes/deep/er/review/SKILL.md\n/skills/listonly/SKILL.md\n/skills/pdf/SKILL.md\n/skills/plain/SKILL.md\n/skills/renamed/SKILL.md\n/skills/wide/SKILL.md\n/team/tools/zed/SKILL.md\n'; stderr ''
- `type glob`: status 0; stdout 'glob is a shell builtin\n'; stderr ''
- `skills`: status 127; stdout ''; stderr 'bash: line 1: skills: command not found\n'

## What SQLite reads for `glob SKILL.md`, by the size of the corpus

- 2,000 other `.md` files and 10 manifests; a page of 5 was 10 statements.
  - as `dev` builds the table; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - as `dev` builds the table; the name by =: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (name, path) of the live rows; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (name, path) of the live rows; the name by =: SEARCH vfs_entries USING INDEX probe_name_path (name=?)
  - with an index on (path) of the live rows named SKILL.md; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (path) of the live rows named SKILL.md; the name by =: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - the statement explained, its binds ('/', 'SKILL.md', 'file', 'md', '.md', '/.vfs', '/.vfs/', '/.vfs0', 6, 0):
    SELECT vfs_entries.content_hash, vfs_entries.created_at, vfs_entries.deleted_at, vfs_entries.executable, vfs_entries.ext, vfs_entries.kind, vfs_entries.mime_type, vfs_entries.name, vfs_entries.path, vfs_entries.render_status, vfs_entries.size_bytes, vfs_entries.source, vfs_entries.updated_at, vfs_entries.version, vfs_entries.entry_id AS entry_key FROM vfs_entries WHERE vfs_entries.path != ? AND vfs_entries.name LIKE ? ESCAPE '\' AND vfs_entries.kind = ? AND (vfs_entries.ext = ? OR vfs_entries.name = ?) AND vfs_entries.deleted_at IS NULL AND vfs_entries.path != ? AND NOT (vfs_entries.path > ? AND vfs_entries.path < ?) ORDER BY vfs_entries.path LIMIT ? OFFSET ?
- 20,000 other `.md` files and 10 manifests; a page of 5 was 2 statements.
  - as `dev` builds the table; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - as `dev` builds the table; the name by =: SEARCH vfs_entries USING INDEX ix_vfs_entries_live_children (ANY(parent_id) AND name=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (name, path) of the live rows; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (name, path) of the live rows; the name by =: SEARCH vfs_entries USING INDEX probe_name_path (name=?)
  - with an index on (path) of the live rows named SKILL.md; as issued, the name by LIKE: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
  - with an index on (path) of the live rows named SKILL.md; the name by =: SEARCH vfs_entries USING INDEX ix_vfs_entries_kind (kind=?); USE TEMP B-TREE FOR ORDER BY
