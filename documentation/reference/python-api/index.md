# Python API

Every name that `import vfs` makes public, grouped by what it is for. Each one links to the page that documents it.

## File Systems

- [`AsyncVirtualFileSystem`](async-virtual-file-system.md#vfs.AsyncVirtualFileSystem): the file system, with calls you `await`.
- [`VirtualFileSystem`](virtual-file-system.md#vfs.VirtualFileSystem): the same file system, with plain calls.

## Sessions

- [`AsyncSession`](sessions.md#vfs.AsyncSession): one caller and one file system, with calls you `await`.
- [`Session`](sessions.md#vfs.Session): the same, with plain calls.
- [`SessionLabel`](sessions.md#vfs.SessionLabel): the owner id, session id, and active turn of a call made through a session.
- [`session_temp_path`](sessions.md#vfs.session_temp_path): the path of a session's folder under `/tmp`, from its owner id and id.

## Steps

- [`Step`](steps.md#vfs.Step): base class of every typed verb step shown to a policy.
- [`Mutation`](steps.md#vfs.Mutation): base class of the 16 write-gated verb steps (`WRITE_GATED_OPS`, including `ChmodStep`).
- [`Line`](steps.md#vfs.Line): the shell line (`text` and `cwd`) that invoked a step.
- [`ReadStep`](steps.md#vfs.ReadStep), [`WriteStep`](steps.md#vfs.WriteStep), [`EditStep`](steps.md#vfs.EditStep), [`DeleteStep`](steps.md#vfs.DeleteStep), [`RestoreStep`](steps.md#vfs.RestoreStep), [`DestroyStep`](steps.md#vfs.DestroyStep), [`StatStep`](steps.md#vfs.StatStep), [`MkdirStep`](steps.md#vfs.MkdirStep), [`MkedgeStep`](steps.md#vfs.MkedgeStep), [`RmedgeStep`](steps.md#vfs.RmedgeStep), [`MoveStep`](steps.md#vfs.MoveStep), [`CopyStep`](steps.md#vfs.CopyStep), [`ChmodStep`](steps.md#vfs.ChmodStep), [`LsStep`](steps.md#vfs.LsStep), [`TreeStep`](steps.md#vfs.TreeStep), [`GlobStep`](steps.md#vfs.GlobStep), [`GrepStep`](steps.md#vfs.GrepStep), [`SearchStep`](steps.md#vfs.SearchStep), [`TraverseStep`](steps.md#vfs.TraverseStep), [`ExecStep`](steps.md#vfs.ExecStep), [`GrantStep`](steps.md#vfs.GrantStep), [`RevokeStep`](steps.md#vfs.RevokeStep), [`GrantsStep`](steps.md#vfs.GrantsStep), [`SetPostureStep`](steps.md#vfs.SetPostureStep), [`AddMemberStep`](steps.md#vfs.AddMemberStep), [`RemoveMemberStep`](steps.md#vfs.RemoveMemberStep): the 26 frozen verb step classes.

## Policies

- [`policy`](policies.md#vfs.policy): decorator that marks an `async` function as a policy.
- [`Policy`](policies.md#vfs.Policy): a validated host policy registered on a file system.
- [`Decision`](policies.md#vfs.Decision): what a policy returns — `Decision.allow()` or `Decision.deny(reason)`.

## Tools

- [`tool`](tools.md#vfs.tool): decorator that marks a function or callable object as a host tool.
- [`Tool`](tools.md#vfs.Tool): a frozen descriptor registered on a file system through `add_tool`.
- [`ToolError`](tools.md#vfs.ToolError): domain failure raised by a tool and reported on standard error with exit status `1`.
- [`ToolContext`](tools.md#vfs.ToolContext): per-call synchronous context handed to a plain `def` tool, carrying the file system's verbs as its caller.
- [`AsyncToolContext`](tools.md#vfs.AsyncToolContext): per-call asynchronous context handed to an `async def` tool, carrying the file system's verbs as its caller.

## Skills

- [`manifest_head`](skills.md#vfs.manifest_head): the `name` and `description` of a skill's manifest, where its text is well-formed.
- [`ManifestHead`](skills.md#vfs.ManifestHead): the `name` and `description` a manifest holds.
- [`manifest_faults`](skills.md#vfs.manifest_faults): every rule a manifest's text breaks.
- [`ManifestFault`](skills.md#vfs.ManifestFault): one rule a manifest breaks, the field it is in, and the words that say it.

## Credentials

- [`Credential`](credentials.md#vfs.Credential): a secret a connected server is called with, in one header, which shows nothing of itself.
- [`CredentialRequest`](credentials.md#vfs.CredentialRequest): what a credential store is asked with: the server, its resource and the caller's authority.
- [`CredentialStore`](credentials.md#vfs.CredentialStore): the protocol of a host's own store, asked for the credential of one caller on one server.

## Entries and Paths

- [`Entry`](entry.md#vfs.Entry): the full record of one file or directory.
- [`EntryRow`](results.md#vfs.EntryRow): what a `read`, `stat`, `ls`, `tree` or `glob` returns about one entry.
- [`Change`](results.md#vfs.Change): an entry a verb changed, and what the change was.
- [`ChangeStatus`](results.md#vfs.ChangeStatus): what a changing verb did to an entry.
- [`EdgeChange`](results.md#vfs.EdgeChange): an edge a verb made or removed.
- [`GrepHit`](results.md#vfs.GrepHit): what a `grep` returns about one entry it matched.
- [`GrepLine`](results.md#vfs.GrepLine): one line a `grep` matched, with the lines of context around it.
- [`SearchHit`](results.md#vfs.SearchHit): what a `search` returns about one entry it ranked.
- [`SearchRegion`](results.md#vfs.SearchRegion): one ranked region of an entry that a `search` found.
- [`Node`](results.md#vfs.Node): one entry a `traverse` reached, and how far the walk went to reach it.
- [`EdgeRow`](results.md#vfs.EdgeRow): one edge a `traverse` found, named by its source, type and target.
- [`Edge`](entry.md#vfs.Edge): a typed link from one entry to another.
- [`ObjectKind`](entry.md#vfs.ObjectKind): what an entry is, a file or a directory.
- [`Source`](entry.md#vfs.Source): what an entry's body was written as, text or bytes.
- [`ContentHash`](entry.md#vfs.ContentHash): the SHA-256 of a body.
- [`Vid`](entry.md#vfs.Vid): the short value on a row that names one entry at one version.
- [`ABSENT`](entry.md#vfs.ABSENT): the mark, given where a vid is given, that requires nothing at the path.
- [`RenderStatus`](entry.md#vfs.RenderStatus): how the rendering of a binary body into text ended.
- [`Path`](path.md#vfs.Path): a path that has been checked and is safe to route.

## Operations

- [`Op`](operations.md#vfs.Op): the name of one operation.
- [`EditOperation`](operations.md#vfs.EditOperation): one change that `edit` makes.
- [`TwoPathOperation`](operations.md#vfs.TwoPathOperation): one pair of paths for `move` or `copy`.
- [`CaseMode`](operations.md#vfs.CaseMode): how `grep` treats letter case.
- [`GrepOutputMode`](operations.md#vfs.GrepOutputMode): what `grep` returns.
- [`AuthoredProvenance`](operations.md#vfs.AuthoredProvenance): who `mkedge` says made its edges.
- [`ByteRange`](operations.md#vfs.ByteRange): the part of a body that a ranged `read` asks for.

## Results

- [`Outcome`](results.md#vfs.Outcome): the envelope every answer shares.
- [`Rows`](results.md#vfs.Rows): an answer of rows.
- [`Ranking`](results.md#vfs.Ranking): the answer of a `search`, its hits best first.
- [`Row`](results.md#vfs.Row): what every row of an answer holds.
- [`Graph`](results.md#vfs.Graph): the answer of a `traverse`, its nodes and its edges apart.
- [`Grants`](results.md#vfs.Grants): the answer of a rights verb, such as `grant` or `add_member`.
- [`Grant`](results.md#vfs.Grant): one grant, the level one person or group holds at a path.
- [`Membership`](results.md#vfs.Membership): one member of one group.
- [`RelabelReport`](results.md#vfs.RelabelReport): what a posture change rewrote on the entries beneath it.
- [`Maintenance`](results.md#vfs.Maintenance): the answer of a storage backend's index pass.
- [`RenderingReport`](results.md#vfs.RenderingReport): what an index pass rendered to text.
- [`EmbeddingReport`](results.md#vfs.EmbeddingReport): what an index pass embedded, and with which model.
- [`RetentionReport`](results.md#vfs.RetentionReport): what a rebuild's trash retention pass removed, and when it ran.
- [`ResultError`](results.md#vfs.ResultError): one failure carried on an answer.
- [`Run`](results.md#vfs.Run): what a line of the shell, or the thing at a path, printed and exited with.
- [`ErrorKind`](results.md#vfs.ErrorKind): what went wrong.
- [`Severity`](results.md#vfs.Severity): how much to trust the rest of the result.
- [`RetryClass`](results.md#vfs.RetryClass): whether trying again can help.

## Identity

- [`Authority`](authority.md#vfs.Authority): who a call is made for, and how that was proven.
- [`Principal`](authority.md#vfs.Principal): one verified identity.
- [`PrincipalKind`](authority.md#vfs.PrincipalKind): what a principal is, such as a person or a service.
- [`Provenance`](authority.md#vfs.Provenance): how an authority was proven.
- [`Narrowing`](authority.md#vfs.Narrowing): what a session has given up.
- [`authority_from_token`](authority.md#vfs.authority_from_token): the authority a verified bearer token proves.

## Permissions

- [`PermissionMap`](permissions.md#vfs.PermissionMap): a default permission with overrides by directory.
- [`PermissionsPayload`](permissions.md#vfs.PermissionsPayload): the JSON form of a `PermissionMap`.
- [`permissions`](permissions.md#vfs.permissions): the module that enforces permissions.
- [`Rung`](permissions.md#vfs.Rung): one level of access.
- [`GrantLevel`](permissions.md#vfs.GrantLevel): the level a grant gives one person or group.
- [`Posture`](permissions.md#vfs.Posture): the level a mount gives everyone.

## Mounts

- [`Mount`](mounts.md#vfs.Mount): one storage backend attached at one path.
- [`MountPayload`](mounts.md#vfs.MountPayload): the JSON form of a `Mount`.
- [`Location`](mounts.md#vfs.Location): the mount that holds a path.
- [`EdgeLocation`](mounts.md#vfs.EdgeLocation): the mounts that hold the two ends of an edge.

## Storage

- [`SQLiteStorage`](storage.md#vfs.SQLiteStorage): a storage backend in SQLite, for a demo or a local application.
- [`PostgresStorage`](storage.md#vfs.PostgresStorage): a storage backend in Postgres, for a shared deployment.
- [`InMemoryStorage`](storage.md#vfs.InMemoryStorage): a storage backend in a private in-memory database.
- [`DatabaseStorage`](storage.md#vfs.DatabaseStorage): the storage backend the others are built on, which serves any SQLAlchemy URL.
- [`StorageBackend`](storage.md#vfs.StorageBackend): what every storage backend has.
- [`ResolvedPair`](storage.md#vfs.ResolvedPair): the two checked paths a backend gets for a move or a copy.
- [`ScopeChannel`](storage.md#vfs.ScopeChannel): the scope of a search, as a backend gets it.
- [`RecordPlace`](storage.md#vfs.RecordPlace): the database a root storage names for the file system's records.
- [`VidMint`](storage.md#vfs.VidMint): what a storage backend makes its vids with.
- [`FolderLeft`](storage.md#vfs.FolderLeft): what one slice of a session folder's purge left standing.
- [`ToolText`](storage.md#vfs.ToolText): a tool's entry for a root storage to write, its path and its manual's text.
- [`StoredTool`](storage.md#vfs.StoredTool): what a root storage holds at a tool's path, read without its body.
- [`Filing`](storage.md#vfs.Filing): where a change through a session is recorded, and the check that the session still stands.
- [`SessionChange`](storage.md#vfs.SessionChange): one row of what a session changed on a mount, with what the entry was before.
- [`ChangeWhat`](storage.md#vfs.ChangeWhat): the words a row of a session's changes says what was done in.
- [`ChangePage`](storage.md#vfs.ChangePage): one page of what a session changed on a mount, newest first.
- [`ChangeCursor`](storage.md#vfs.ChangeCursor): where the next page of a session's changes begins.
- [`EntryNow`](storage.md#vfs.EntryNow): where one entry a session changed stands now, as a rewind's plan reads it.
- [`PathNow`](storage.md#vfs.PathNow): the live entry at one path, as a rewind's plan reads it.
- [`Beneath`](storage.md#vfs.Beneath): one entry that goes with a directory when it is deleted.
- [`VersionReadTarget`](storage.md#vfs.VersionReadTarget): one body a storage is asked for, by its path and an earlier version.
- [`Rungs`](storage.md#vfs.Rungs): the highest rung a caller holds at each of many paths, answered by `rungs_at`.

## Search

- [`ranking`](ranking.md#vfs.ranking): the module that says how a storage backend ranks.
- [`rerank`](ranking.md#vfs.rerank): the module that reorders the results of several mounts.
- [`embedding`](embedding.md#vfs.embedding): the module of embedding providers.

## Rendering

- [`rendering`](rendering.md#vfs.rendering): the module that renders files that are not text.

## Errors

- [`VFSError`](errors.md#vfs.VFSError): the base class of every error VFS raises.
- [`MountError`](errors.md#vfs.MountError): adding or removing a mount failed.
- [`NotFoundError`](errors.md#vfs.NotFoundError): a path does not exist or is not the expected kind.
- [`UnauthenticatedError`](errors.md#vfs.UnauthenticatedError): the caller has not said who it is.
- [`ValidationError`](errors.md#vfs.ValidationError): an argument, a pattern or the configuration is invalid.
- [`WriteConflictError`](errors.md#vfs.WriteConflictError): a write was rejected.
