# What the draft draws

Run on 2026-12-25 against `0b0dbfda`, Python 3.13, with the draft as amended after round 2 of the review. Round 2 changed eight defaults and the count of bytes, which was 190,160 before it, and no other figure. The draft that round 1 read drew 4,266 lines: it had no line for the constructor of a `NamedTuple` or of a class built by `__new__`, for an overload, or for an argument of `cli`.

```text
  vfs.mcp.serve is read as vfs.mcp.serve.serve, and not as the submodule
4376 lines, 190192 bytes, widest line 810
  vfs: 179 names, 3364 lines
  vfs.embedding: 13 names, 96 lines
  vfs.mcp: 7 names, 59 lines
  vfs.permissions: 5 names, 9 lines
  vfs.ranking: 16 names, 76 lines
  vfs.rendering: 19 names, 168 lines
  vfs.rerank: 4 names, 36 lines
  vfs.storage: 72 names, 333 lines
  the rest: 195 lines
attributes with neither a type nor a value: 16 ['AsyncVirtualFileSystem.description', 'AsyncVirtualFileSystem.name', 'AsyncVirtualFileSystem.title', 'DatabaseStorage.description', 'DatabaseStorage.name', 'VFSError.result', 'HashEmbeddingProvider.dimension', 'HashEmbeddingProvider.model_id', 'LangChainEmbeddingProvider.dimension', 'LangChainEmbeddingProvider.model_id', 'Model2VecEmbeddingProvider.dimension', 'Model2VecEmbeddingProvider.model_id', 'OpenAIEmbeddingProvider.dimension', 'OpenAIEmbeddingProvider.model_id', 'MaxP.chunks_per_entry', 'RRF.k']
lines that stand twice: 0 []
```

Places of the page it draws:

```text
ByteRange(offset: int)
ByteRange(length: int)
ByteRange.length: int
ByteRange.offset: int
...
Path(value: str)
...
Rows.__getitem__(index: int) -> R (overload)
Rows.__getitem__(index: slice) -> tuple[R, ...] (overload)
...
PyJWTVerifier(*, audience: str, issuer: str, leeway: int | float | timedelta = 0, public_key: bytes) -> None (overload)
PyJWTVerifier(*, audience: str, issuer: str, leeway: int | float | timedelta = 0, public_keys: Sequence[bytes] | Mapping[str, bytes]) -> None (overload)
...
vfs serve --host = 127.0.0.1
vfs serve --port = 8000
...
cli
cli cwd: string = '/'
cli line: string (required)
cli timeout_ms: integer
...
class EntryRow(Row)
EntryRow.can_read: bool | None = None
EntryRow.can_write: bool | None = None
EntryRow.content: str | None = None
EntryRow.content_hash: ContentHash | None = None
EntryRow.created_at: datetime | None = None
EntryRow.data: bytes | None = None
EntryRow.deleted_at: datetime | None = None
EntryRow.executable: bool | None = None
EntryRow.fused_with(...) -> Self
EntryRow.fused_with(other: Self)
EntryRow.kind: ObjectKind | None = None
EntryRow.mime_type: str | None = None
EntryRow.path: Path
EntryRow.populated: frozenset[str] = frozenset()
EntryRow.range_length: int | None = None
EntryRow.range_start: int | None = None
EntryRow.range_verified: bool | None = None
EntryRow.render_status: RenderStatus | None = None
EntryRow.size_bytes: int | None = None
EntryRow.source: Source | None = None
EntryRow.updated_at: datetime | None = None
EntryRow.version: int | None = None
EntryRow.vid: Vid | None = None
EntryRow.without_bytes(...) -> Self
class ErrorKind(StrEnum)
ErrorKind.authority_budget = 'vfs.budget_exhausted.authority'
ErrorKind.backend_unavailable = 'vfs.unavailable.backend'
ErrorKind.budget_exhausted = 'vfs.budget_exhausted'
ErrorKind.busy = 'vfs.busy'
...
class Principal
Principal(sub: str)
Principal(kind: PrincipalKind = 'user')
Principal(scopes: frozenset[str] = frozenset())
Principal.is_anonymous: bool (property)
Principal.is_system: bool (property)
Principal.kind: PrincipalKind
Principal.scopes: frozenset[str]
Principal.sub: str
PrincipalKind (one of)
PrincipalKind 'anonymous'
PrincipalKind 'service'
PrincipalKind 'system'
...
VirtualFileSystem.read(...) -> Rows[EntryRow]
VirtualFileSystem.read(path: str | None = None)
VirtualFileSystem.read(paths: Sequence[str] | None = None)
VirtualFileSystem.read(*, authority: Authority | None = None)
VirtualFileSystem.read(*, columns: AbstractSet[str] | Sequence[str] | None = None)
VirtualFileSystem.read(*, range: ByteRange | tuple[int, int] | list[int] | None = None)
VirtualFileSystem.read(*, verify: bool = True)
VirtualFileSystem.read(*, version: int | None = None)
...
classmethod Authority.anonymous(...) -> Authority
Authority.in_session(...) -> Authority
Authority.in_session(folder: str)
...
async serve(...) -> None
serve(fs: AsyncVirtualFileSystem)
serve(*, actor_for_client: Callable[[str], str] | None = ...)
serve(*, allow_anonymous: bool = ...)
serve(*, allow_open: bool = ...)
serve(*, authority: Authority | None = ...)
serve(*, budgets: WireBudgets = ...)
serve(*, host: str = ...)
serve(*, port: int = ...)
serve(*, token_verifier: TokenVerifier | None = ...)
serve(*, tools: Literal['cli', 'verbs'] | Collection[str] | None = ...)
serve(*, transport: StdioTransport | HttpTransport | Literal['stdio', 'http'])
...
vfs_rights_history_subjects.revision
vfs_rights_history_subjects.ordinal
vfs_rights_history_subjects.principal_id
```
