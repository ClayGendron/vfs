# What the amended draft sees, and which constructors it leaves undrawn

Run on 2026-12-25 against `0b0dbfda`, Python 3.13.

Each case edits a copy of `src/vfs`, which is both read and imported. The copy has the sixteen annotations of decision 5. On that copy `ty check`, `ruff check` and `ruff format --check` pass and the docs export writes its 179 names.

```text
4376 lines, 190160 bytes, widest line 810
attributes with neither a type nor a value: 16 ['AsyncVirtualFileSystem.description', 'AsyncVirtualFileSystem.name', 'AsyncVirtualFileSystem.title', 'DatabaseStorage.description', 'DatabaseStorage.name', 'VFSError.result', 'HashEmbeddingProvider.dimension', 'HashEmbeddingProvider.model_id', 'LangChainEmbeddingProvider.dimension', 'LangChainEmbeddingProvider.model_id', 'Model2VecEmbeddingProvider.dimension', 'Model2VecEmbeddingProvider.model_id', 'OpenAIEmbeddingProvider.dimension', 'OpenAIEmbeddingProvider.model_id', 'MaxP.chunks_per_entry', 'RRF.k']
lines that stand twice: 0 []
with the sixteen annotated: attributes with neither a type nor a value: 0 []
    +AsyncVirtualFileSystem.description: str | None
    +AsyncVirtualFileSystem.name: str | None
    +AsyncVirtualFileSystem.title: str | None
    +DatabaseStorage.description: str
    +DatabaseStorage.name: str
    +VFSError.result: Outcome | None
    +HashEmbeddingProvider.dimension: int
    +HashEmbeddingProvider.model_id: str
    +LangChainEmbeddingProvider.dimension: int
    +LangChainEmbeddingProvider.model_id: str
    +Model2VecEmbeddingProvider.dimension: int
    +Model2VecEmbeddingProvider.model_id: str
    +OpenAIEmbeddingProvider.dimension: int
    +OpenAIEmbeddingProvider.model_id: str
    +MaxP.chunks_per_entry: int | None
    +RRF.k: int

two fields of a NamedTuple swapped, ByteRange: 1 removed, 1 added
    +ByteRange(length: int)
    -ByteRange(length: int)

the argument of a __new__ renamed, Path: 1 removed, 1 added
    -Path(value: str)
    +Path(text: str)

an overload's answer changed, Rows[...] by slice: 1 removed, 1 added
    -Rows.__getitem__(index: slice) -> tuple[R, ...] (overload)
    +Rows.__getitem__(index: slice) -> list[R] (overload)

an argument of the cli tool renamed: 1 removed, 1 added
    +cli deadline_ms: integer
    -cli timeout_ms: integer

an argument of the cli tool made required: 1 removed, 1 added
    -cli timeout_ms: integer
    +cli timeout_ms: integer (required)

a default that only the help states: 1 removed, 1 added
    -vfs serve --port = 8000
    +vfs serve --port = 9000

a type of an attribute: 1 removed, 1 added
    -RRF.k: int
    +RRF.k: float

a value added to TRAIT_VALUES: 1 removed, 1 added
    -TRAIT_VALUES: Final[dict[str, frozenset[str]]] = {'grep_tier': frozenset({'indexed', 'scan'}), 'grep_staleness': frozenset({'none', 'overlay'}), 'search_signals': frozenset({'lexical', 'vec
    +TRAIT_VALUES: Final[dict[str, frozenset[str]]] = {'grep_tier': frozenset({'indexed', 'scan'}), 'grep_staleness': frozenset({'none', 'overlay'}), 'search_signals': frozenset({'lexical', 'vec

an argument widened: 1 removed, 1 added
    -PyJWTVerifier(*, audience: str, issuer: str, leeway: int | float | timedelta = 0, public_key: bytes) -> None (overload)
    +PyJWTVerifier(*, audience: str, issuer: str, leeway: int | float | timedelta = 0, public_key: bytes | str) -> None (overload)

listed classes whose running constructor takes arguments and that have no constructor line of their own:
  ITS OWN, UNDRAWN: 5: Authority, ErrorKind, Narrowing, RetryClass, Severity
  protocol: 32: CredentialStore, StorageBackend, EmbeddingProvider, TokenVerifier, Fusion, Renderer, Reranker, StorageBackend, SupportsAcceptBody, SupportsAdmits, SupportsClose, SupportsExec
  pydantic model: 31: Change, Edge, EdgeChange, EdgeRow, EmbeddingReport, Entry, EntryRow, Grant, Grants, Graph, GrepHit, GrepLine
  takes it from vfs.exceptions.VFSError: 5: MountError, NotFoundError, UnauthenticatedError, ValidationError, WriteConflictError

what serve uses when they are left out: host 127.0.0.1, port 8000, leeway 0.0
```
