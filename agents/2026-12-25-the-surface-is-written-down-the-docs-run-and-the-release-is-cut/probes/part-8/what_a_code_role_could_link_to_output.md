Captured at `0b0dbfda` on 2026-12-25 by `timeout 200 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/what_a_code_role_could_link_to.py`.

## Code roles in public docstrings, by how the name is found

- by its name or its path: 149
- as a member of the class it stands in: 80
- nowhere on a page: 58

## Named and on no page

`to_payload` 4, `kind_family` 3, `~vfs.ops.WRITE_GATED_OPS` 2, `~vfs.storage.protocol.SupportsRebuild` 2, `~vfs.results.Graph` 2, `Permission` 2, `MAX_PRINCIPAL_ID_LENGTH` 2, `ATTEST_MEMBERS_SCOPE` 2, `lawful_name` 2, `SKILL_FRONTMATTER_BYTES` 2, `~vfs.models.VersionRow` 1, `vfs.shell` 1, `~vfs.results.Run` 1, `home_of` 1, `~vfs.results.Outcome` 1, `Version` 1, `~vfs.models.version.Version` 1, `KIND_CONTRACTS` 1, `~vfs.ops.KEYED_OPS` 1, `resolve_path` 1, `check_mutable_path` 1, `pathlib.PurePath.joinpath` 1, `classified` 1, `~vfs.models.EntryRow.fused_with` 1, `vfs.results.render.render_result` 1, `from_payload` 1, `caret_lines` 1, `composed_pattern` 1, `~vfs.models.Entry` 1, `TOOL_HEADS` 1, `MAX_SUBJECTS` 1, `MAX_TOKEN_BYTES` 1, `embed_batch` 1, `vfs.base` 1, `check_writable_composed` 1, `vfs.exceptions.exception_for_kind` 1, `unit_cosine` 1, `min_max` 1, `chunks_within` 1, `~vfs.rendering.seam` 1, `~vfs.rendering.registry` 1, `unit` 1, `boundary` 1, `step` 1, `owner_segment` 1

## The first line of each kernel method restated with no docstring

- `add_mount` (1): Attach ``storage`` at ``path`` as a :term:`mount`.
- `remove_mount` (1): Detach the :term:`mount` at ``path``, delete its directory, and return the mount.
- `update_mount` (1): Change the policy of the :term:`mount` at ``path`` in place.
- `mounts` (1): Return every :term:`mount` in the table, in path order.
- `open_mounts` (1): Return each :term:`mount` that may let anyone write, in path order; ``()`` when none may.
- `locate` (1): Return where ``path`` lives, as the :term:`mount` that holds it and the path inside that mount.
- `locate_edge` (1): Return where the two ends of an edge live, and whether one storage holds both.
- `capabilities` (1): Return the operations this kernel can answer, which is every capability of every :term:`mount`.
- `read` (6): Read one file (``path``) or many (``paths``); never both. Each path routes to its :term:`mount`.
- `stat` (6): Return what is stored about one :term:`entry`, or about each entry in ``paths``.
- `versions` (6): List body-start versions newest first for one file (``path``) or each file in ``paths``; never both.
- `ls` (6): List what is directly inside one directory, or inside each directory in ``paths``.
- `tree` (6): List every :term:`entry` beneath ``path``, down to ``max_depth`` levels.
- `write` (6): Write one file, or a batch of entries.
- `edit` (6): Replace text in one file, or in each file in ``paths``.
- `delete` (5): Delete the :term:`entry` at ``path``, or at each path in ``paths``. A delete can be undone.
- `restore` (5): Bring back the newest deleted :term:`entry` at a path, at that path or at ``to``.
- `destroy` (5): Remove deleted rows for good: :term:`destroy` them. A destroy cannot be undone.
- `accept_body` (6): Accept a file's stored body as found, advancing its version under the system actor.
- `mkdir` (6): Make a directory at ``path``.
- `mkedge` (6): Make typed edges between entries, or refresh the ones that exist.
- `rmedge` (6): Remove typed edges, each named exactly as it was made.
- `move` (6): Move one :term:`entry`, or each pair in ``moves``, to a new path.
- `copy` (6): Copy one :term:`entry`, or each pair in ``copies``, to a new path.
- `glob` (6): Find entries whose path matches ``pattern``. A call that leaves ``paths`` out reaches every :term:`mount`.
- `grep` (6): Search the content of files for ``pattern``. A call that leaves ``paths`` out reaches every :term:`mount`.
- `search` (6): Search for ``query`` and return one ranked list of entries.
- `traverse` (5): Walk the edges from one or more starting entries.
- `cli` (4): Run a line of bash as the caller, every file it reads, lists or writes a call of a public verb.
- `grant` (5): Give ``principal`` the level ``level`` at ``path`` and everything below it.
- `revoke` (5): Remove the grant of ``principal`` at exactly ``path``.
- `grants` (5): Return the grants that decide access at ``path``, which are the ones on it and on the paths above.
- `set_posture` (5): Set the level that everyone holds at ``path`` and below.
- `add_member` (5): Make ``member`` a direct member of ``group``, on the :term:`mount` that holds ``path``.
- `remove_member` (5): Remove the direct membership of ``member`` in ``group``, on the :term:`mount` that holds ``path``.
- `chmod` (3): Set or clear the executable bit of the file at ``path``, or of each file in ``paths``.
- `exec` (2): Run the thing at ``path`` with words and input, and return what it printed and how it exited.
- `traits` (1): NONE

methods 38, restatements 164
first lines with no full stop: []

## The index page of the Python API

- names linked: 142 of 179
- linked twice: []
- not linked: ['AcceptBodyCall', 'AcceptBodyStep', 'AddMemberCall', 'AsyncSessionAudience', 'AudienceChange', 'ChangingCall', 'ChmodCall', 'CopyCall', 'DeleteCall', 'DestroyCall', 'EditCall', 'GrantCall', 'KeyedStorageCall', 'MkdirCall', 'MkedgeCall', 'MoveCall', 'OpenMount', 'RemoveMemberCall', 'RestoreCall', 'RevokeCall', 'Rewind', 'RmedgeCall', 'SavedBlock', 'SavedStream', 'SessionAudience', 'SessionInfo', 'SessionPage', 'SessionParent', 'SessionRef', 'SetPostureCall', 'Turn', 'TurnPage', 'VersionRow', 'Versions', 'VersionsStep', 'WriteCall', 'authority_from_attestation']
