# What the draft sees after round 2, and what stands on no line

Run on 2026-12-25 against `0b0dbfda`, Python 3.13, with the draft as amended after round 2 of the review: a default that is the bare name of a constant is followed to it. Eight lines of the page changed by that, and none was added: the two lifetimes on each face, `EdgeRow.path`, `Filing(undoes=...)` and `budgets` of the two transports.

Each case edits a copy of `src/vfs`, which is both read and imported.

```text
4376 lines, 190192 bytes, widest line 810
lines that stand twice: 0 []
defaults drawn from a source that is no plain value and no name of a private mark:
    Field(0, ge=0, le=255)
    Field(default_factory=dict)
    InDegree()
    Linear()
    MappingProxyType({})
    Narrowing.NONE
    Path('/')
    Severity.error
    WireBudgets()
    frozenset()
    timedelta(days=365)
aliases that stay as written: GrantLevel = Rung Posture = GrantLevel

the constant behind log_lifetime: 2 removed, 2 added
    -AsyncVirtualFileSystem(*, log_lifetime: timedelta | None = timedelta(days=365))
    +AsyncVirtualFileSystem(*, log_lifetime: timedelta | None = timedelta(days=30))
    -VirtualFileSystem(*, log_lifetime: timedelta | None = timedelta(days=365))
    +VirtualFileSystem(*, log_lifetime: timedelta | None = timedelta(days=30))

the constant behind session_lifetime: 2 removed, 2 added
    -AsyncVirtualFileSystem(*, session_lifetime: timedelta | None = timedelta(days=365))
    +AsyncVirtualFileSystem(*, session_lifetime: timedelta | None = timedelta(days=30))
    -VirtualFileSystem(*, session_lifetime: timedelta | None = timedelta(days=365))
    +VirtualFileSystem(*, session_lifetime: timedelta | None = timedelta(days=30))

a value added to GrepOutputMode: 0 removed, 1 added
    +GrepOutputMode 'summary'

a fifth method of traverse: 0 removed, 0 added


a field with a default added to ScopeChannel: 0 removed, 2 added
    +ScopeChannel(deep: bool = True)
    +ScopeChannel.deep: bool

the keys of a TypedDict made optional: 0 removed, 0 added


a switch that takes a value: 0 removed, 0 added

```
