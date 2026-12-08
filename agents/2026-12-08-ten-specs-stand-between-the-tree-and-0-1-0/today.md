# Where vfs stands today, 2026-12-08

Checked on `dev` at `03f24e16` (version `0.0.22`) by short scripts on `AsyncVirtualFileSystem()` and `VirtualFileSystem()` over the in-memory SQLite storage, plus one SQLite file storage. Postgres was not started; the test suite, `scripts/ci.sh` and the docs build were not run. The scripts are in `/tmp/claude-0/s/131967091495/scratchpad/roadmap/today/`.

The roadmap's state table (`context/standards/roadmap.md` §3, trued 2026-11-22) is out of date in four places, all in the product's favour: the ranged read, the stored answer for `request_key`, the hash check on read, and `run` renamed `exec` are all built now.

## The table

| # | Capability | State | Evidence |
|---|---|---|---|
| 1 | Public surface | works | `vfs.__all__` has 81 names. The `Op` literal has 26 verbs: `run` is gone and `exec` is in. There are 7 management methods and one front, `cli`. `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession` and `Session` carry the same verbs. |
| 2 | write, read, edit, mkdir, ls, tree, glob, stat | works | Each succeeded. `tree("/")` prints a box-drawn tree. Writing `/x/y.txt` with no `parents=True` returns `vfs.not_found`. |
| 3 | Ranged read | works | `read(path="/a.md", range=(6, 5))` returned `'world'`. |
| 4 | move and copy | part | Both work inside one mount. `move("/d/b.md", "/a.md")` returns `vfs.exists` and there is no `replace=`. Across mounts both return `vfs.cross_mount`. |
| 5 | delete, trash, restore | works | `delete` puts the file at `/.vfs/trash/d/b.md`, where `read` can open it, and `restore("/d/b.md")` brings the body back. |
| 6 | Versions of a replaced body | part | After three writes to `/v.md`, `vfs_versions` holds 2 rows with bodies `v1` and `v2`. Nothing public reads them: there is no `versions` verb, and `read(version=1)` raises `TypeError` (unexpected keyword). |
| 7 | Write preconditions | works | A stale `if_vid` gives `vfs.conflict`. The current one succeeds. `if_absent=True` on an existing file gives `vfs.exists`, and `append=True` appends. |
| 8 | Request key and stored answer | works | Resending with a named caller returns the same vid with a `vfs.replayed` notice. The same key with other arguments gives `vfs.invalid`. A keyed call from the anonymous caller is refused. |
| 9 | Hash check on read | works | After a raw-SQL change to `vfs_content` in a SQLite file, `read` returned `vfs.unavailable.integrity` ("body does not match its recorded hash"). |
| 10 | 10,000-entry batch | works | In memory, `write` of 10,000 entries took about 4.0 s, `read(paths=...)` about 0.4 s and `delete` about 0.8 s, all successful. |
| 11 | Listing cursor | works | `ls("/bulk", limit=100)` returned 100 rows and `next_after='/bulk/f00099.md'`. |
| 12 | grep | works | Supports regex, case mode, context and count. With `output_mode="count"` the counts are on the rows (`count=2`), but `str()` of the answer prints only the paths. |
| 13 | search, lexical | works | Answers before any index build, with `legs` reported on the `Ranking`. |
| 14 | search, vector and hybrid | works | After `rebuild`, the default `hash/blake2b-tokens-bigrams@64` embedder is used and hits are fused client-side (convex 0.5/0.5). Other providers: model2vec, OpenAI, LangChain. The fastembed default from ADR 060 is not built. |
| 15 | traverse and mkedge | works | `inbound`, `neighborhood` and `meet` each print a graph tree. Edges came only from `mkedge`; the markdown link `[mfa](mfa.md)` added none. |
| 16 | Index build (rebuild, refresh) | part | These exist only as async methods on a storage (`fs.mounts()[0].storage.rebuild()`), not on either face. `refresh` before the first `rebuild` gives `vfs.unavailable` ("run rebuild"). From the sync face there is no working path (see the findings below). |
| 17 | Authorities, postures, grants, groups, ladder | works | `Authority.of(Principal("alice"))`, `set_posture`, `grant`, `revoke`, `add_member("group:eng", ...)` and `grants` all work. The six rungs are judged: for example, bob at `contribute` may edit but `delete` gives `vfs.permission_denied`. |
| 18 | What a named caller sees | works | Under posture `none`, bob gets `vfs.not_found` on `/team/plan.md` (the path is hidden), `ls /` lists nothing for him, alice's grep finds only her granted row, and anonymous callers get `vfs.unauthenticated`. |
| 19 | History of rights changes | absent | `revoke` deletes its `vfs_grants` row. Only `granted_by`, `granted_at` and a revision counter (`vfs_principal_revisions`) remain, and no table records past grants or postures. |
| 20 | Token verification | part | `vfs.mcp` exports `TokenVerifier` and `PyJWTVerifier`, and `vfs.authority_from_token` exists, but no serving front calls them. |
| 21 | Shell language | works | Tried in `cli`: pipes, `for`, `while read`, `if`, `case`, functions, here-documents, `$((...))`, arrays, `${x^^}` and `${x:1:3}`, `>` and `>>`, `cd`, `PIPESTATUS`, `set -e`. All gave the right output. |
| 22 | Shell programs | part | Run: `cat head tail wc cut sort uniq tr tee sed grep ls find cp mv rm mkdir touch chmod basename dirname seq nl env printenv echo printf test true false`, plus `glob search traverse grant revoke grants edit mkedge rmedge`. Missing (exit 127): `awk jq xargs diff stat tree date sleep rev comm paste column file readlink realpath ln du df yes md5sum sha256sum base64 man less rg`. `help` answers "not supported". |
| 23 | Shell refusals | part | `eval`, `source`, `trap`, `exec` and `jobs` each exit 2 with `vfs.unsupported` and a reason. The 2026-11-22 ruling, that these act as bash does, is not built. |
| 24 | Running a stored program (`exec` verb, a script from `cli`) | absent | `exec("/kb/s.sh")` gives `vfs.unsupported` ("'exec' is not declared by the storage mounted here"), and no shipped storage declares it. `cli("/kb/s.sh x")` gives exit 127. `bash` is not a command. |
| 25 | Session handle | works | `fs.session(authority=bob)` returns a handle with an id like `ses_...`. Calls through it run as bob. It stores nothing. |
| 26 | Stored session, turns, read memory, rewind | absent | `session.py` says "stores nothing". The kernel store has only `vfs_kernel_meta` (`KERNEL_FORMAT_VERSION = 1`). The how-tos for sessions and rewind are headed "designed and not yet built". |
| 27 | Several mounts, routing, fan-out | works | Mounts at `/kb`, `/data` (posture `none`) and `/ro` (`permissions="read"`) work. `grep` and `search` fan out across them. `/ro` gives `vfs.read_only`, and `ls /` lists the mounts as directories. |
| 28 | Copy or move across mounts | absent | `copy("/kb/a.md", "/ro2.md")` gives `vfs.cross_mount`. |
| 29 | The `/.vfs` root and its views | part | `/.vfs/trash` and `/kb/.vfs/trash` can be listed. `ls /.vfs`, `/.vfs/jobs`, `/.vfs/bin`, `/.vfs/mounts` and `/.vfs/versions` all give `vfs.not_found`. A write beneath `/.vfs` gives `vfs.invalid`. |
| 30 | Serving: MCP, `serve()`, a `vfs` command | absent | No `serve` anywhere in `src/`. `src/vfs/mcp/` holds only `auth.py`. `pyproject.toml` has no `[project.scripts]`. |
| 31 | Action log (a row per call) | absent | No table records calls; the 28 storage tables have no log. The cost study (L0) said go. |
| 32 | Policy hook, interrupt, `pending`, `answer`, approvals | absent | `src/` has no such names. The design is in `agents/2026-11-22-a-job-is-interrupted-and-resumed/` and in `documentation/reference/planned-api/`. |
| 33 | Preview of a mutation (`plan=`) | absent | No verb takes `plan=`. |
| 34 | Durable run and resume, `/.vfs/jobs` | absent | No run ledger, and `/.vfs/jobs` gives `vfs.not_found`. |
| 35 | Host tools as files, `/.vfs/bin` | absent | No `@tool` or registry in `src/`. `paths.tool_path` exists unused. The spec is a draft under `agents/2026-11-25-...host-tool...`. |
| 36 | MCP servers as directories | absent | No MCP client in `src/`. The spec is a draft (`agents/2026-11-25-a-connected-mcp-server-is-a-directory-...`). |
| 37 | WebAssembly guests (Python, JavaScript) | absent | WebAssembly appears only in the shell machine (`crates/vfs-shell-wasm`, `shell_binding.rs`). The guest specs are drafts. |
| 38 | SQLite engine | works | A file storage at a path builds its schema on first touch. In memory is the default root. |
| 39 | Postgres engine | works, not run here | `PostgresStorage` and the asyncpg and psycopg drivers are present, and the profile is `postgresql`. The roadmap records CI green on Postgres 15 to 19. |
| 40 | Schema versioning and migration | part | `SCHEMA_FORMAT_VERSION = 32`. A database stamped 31 is refused on every verb with `vfs.unavailable.schema` ("re-provision the mount"). There is no migration path. |
| 41 | Binary files and documents | part | `write(data=)` stores the bytes. Until `rebuild`, `read` returns `content=None` with the warning "the binary awaits a rendering; run rebuild". After `rebuild`, docx renders to markdown, xlsx to a markdown table, a blank pdf to `empty`, and unknown bytes to `unsupported`. `grep` and `search` then see the rendered text. `edit` on a binary gives `vfs.wrong_kind`. |
| 42 | Sync facade and notebooks | works | `with VirtualFileSystem() as fs` works. Called inside a running loop it works and warns once (`RuntimeWarning` naming notebooks). |
| 43 | LangChain and LangGraph | part | LangChain is used only as an embedding provider (`LangChainEmbeddingProvider`). There is no tool adapter, no LangGraph checkpointer, no integration. |
| 44 | Docs site pages | part | 5 tutorials and 2 explanations are written. Of 7 how-tos, 3 (sessions, rewind, interrupts) describe an API "designed and not yet built", and the production how-to says the same of sessions and jobs. `reference/planned-api/` has 4 planned pages. The 15 `python-api` pages are 9 to 323 lines, generated from docstrings. There is no threat-model page. |
| 45 | Examples | part | Two notebooks in `examples/`. `glob_residuation.ipynb` imports private `_canonical`. Neither covers the shell, rights or an agent loop. |
| 46 | Release | part | Version `0.0.22`. The last tag is `v0.0.22`. The `publish.yml` matrix builds 5 wheels and an sdist. Its only dispatch since the rebuild (run `42326517501`, 2026-11-07) failed, and no green dispatch is recorded. `scripts/bump_version.py` can write `0.1.0a1`. |

Counts: works 21 (one of them, Postgres, not run here), part 13, absent 12 (46 rows).

## What works well enough to release today

- The file verbs on one mount: write, read (whole or by range), edit, ls, tree, glob, stat, mkdir, move, copy, delete, the trash and restore.
- Safe writes: `if_vid`, `if_absent` and `append`; `request_key`, with the first answer stored and given back to a resend; the hash check on read.
- Scale: one call of 10,000 entries writes, reads and deletes, and listings page with `after` and `limit`.
- Finding: `grep`; ranked `search` (lexical with no setup, hybrid after `rebuild`); `traverse` over edges made with `mkedge`.
- Rights: postures, grants, groups and the six-rung ladder, judged per row. A named caller sees only what it may, and a hidden row reads as not found.
- The bash shell through `cli`: the language and about 38 builtins, with classified refusals.
- Two engines, the mount router, read-only and closed mounts, and fan-out with partial errors.
- Both faces (sync and async), and session handles that carry an authority.
- Documents: docx, xlsx, pptx and pdf rendered to text by `rebuild`, then searchable.

## What the 0.1.0 promise names that is absent or partial

### Sentence 1: governed access over SQLite or Postgres, one gate, tool calls gated at entry, a threat model

- Tool calls gated at their entry: no tool kind exists (rows 24, 35, 36), so this half of the sentence cannot yet be true.
- The tools' permission view (`rungs_at`, catalogue posture) is not built.
- The threat model (R8) has no page in `documentation/`.
- History of rights changes is absent (row 19). It is not named in the promise, but an auditor of a governed system will ask for it.
- There is no migration story (row 40). A format bump makes every existing database refuse every verb.

### Sentence 2: reached from Python, a bash shell, a Python or JavaScript guest, or MCP

- MCP: `serve()`, the verb tools, the `cli` tool and the per-request identity are all absent. Only the token verifier exists (rows 20, 30).
- The Python and JavaScript guests are absent (row 37).
- The shell is partial. `awk`, `jq`, `xargs`, `diff`, `date`, `sleep`, `stat` and `tree` are missing (row 22). `eval`, `source`, `trap`, `exec` and job control are refused, though the ruling says they should act as bash does (row 23). A stored script cannot be run (row 24). `ls -l` prints only the kind and the name.
- The index build is not on either face, and from the sync face there is no working path to it (row 16). Hybrid `search` and document rendering both depend on it.

### Sentence 3: versioned and reversible, a session that remembers reads, interrupts with preview, durable resume, one permission structure, an action log

- A replaced body's versions are stored but cannot be read back (row 6).
- The session that remembers reads and guards the next write (K10) is absent (row 26).
- The interrupt is absent (rows 32 to 34): the policy hook, `pending`, `answer`, the `plan=` preview, the durable run, resume and `/.vfs/jobs`.
- One permission structure for a file and a tool alike cannot hold while no tool exists (rows 35, 36).
- The action log, a row per call with who, what, how many rows and how long, is absent (row 31).

## Found broken or surprising when run

- **The sync face has no way to build the index, and the obvious workaround hangs forever.** The call was `with VirtualFileSystem(storage=st) as fs: fs.write(...); asyncio.run(st.rebuild())` with `st = InMemoryStorage()`. A faulthandler dump after 15 s showed the main thread in `run_until_complete` and the facade's loop idle in `select`. Neither face has a `rebuild` or `refresh` method, and the tutorials never mention `rebuild`.
- **`ls /.vfs` gives `vfs.not_found`, while `ls /.vfs/trash` works.** The README draws `/.vfs/` as a directory that exists.
- **A misleading message for a stored script.** `cli("/kb/s.sh x")`, on a file written with `executable=True`, prints `bash: line 1: /kb/s.sh: No such file or directory` and exits 127. The file exists; what is missing is a way to run it.
- **`exec` can never succeed.** It is a routed verb listed in the README's verb table, but every shipped storage answers `vfs.unsupported`. `chmod`/`executable=True` sets a bit that nothing reads.
- **The default hash embedder adds unrelated hits once `rebuild` has run.** `search("authentication logins")` over three short docs returned all three and ranked `/kb/vacation.md` second, though it shares no word with the query. Before `rebuild` the same store returned only the matching file.
- **Writing a document does not render it.** `read(path="/p.docx")` right after the write returns `content=None`, empty `data`, and a warning "awaits a rendering; run rebuild". The bytes come back only with `columns=frozenset({"data"})`.
- **`cli("cat /p.docx")` prints the raw zip bytes as lossy text** (U+FFFD in `stdout`), even after the document is rendered.
- **`ls -l` prints only the kind and the name.** `cli("ls -l /docs")` gives `'file      a.md\n...'`, with no size, date or owner.
- **`grants` and `grant` disagree on the same row.** `grants("/team")` lists `granted_at` as a naive datetime with `revision=None`. The `grant` answer for the same row carries a UTC-aware time and `revision=4`. The open work directory `agents/2026-12-07-a-time-on-an-answer-carries-its-zone-on-every-engine` may cover the time zone; the revision difference is separate.
- **`str()` of a grep count answer drops the counts.** `str(await fs.grep("MFA", output_mode="count"))` prints `/a.md`, though the row has `count=2`.
- **The README is out of date.** Its install line is `pip install "vfs-py>=0.1.0a1,<0.2"`, a version that is not published (the last tag is `v0.0.22`). Its "Status" section cites 4,564 tests and lists "tools at paths" and "a version row on every mutation" as next; the version rows now exist.
- **The storage engine refuses an outside transaction.** `async with InMemoryStorage().engine.begin()` and `engine.connect()` beside the kernel both raise `sqlite3.OperationalError: cannot start a transaction within a transaction`. The README says the engine is for listeners only, so this is documented, but it makes an in-memory store impossible to inspect from outside.
