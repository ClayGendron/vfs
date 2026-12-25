# The README, the standing pages and the old specs say what is ruled and built

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-10-spec-review.md) is answered in the text. Nothing is built. It is part 10 of [the plan](plan.md), which writes out spec 10 of [the ten specs that stand between the tree and 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories R5 (criterion 7), R6 (criteria 2, 4 and 5) and R7 (criterion 6) of [the roadmap](../../context/standards/roadmap.md), and finding M7 of [the check of the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/check.md). It folds two older specs: [the specs that still describe MCP resources](../2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md) and [the sync session twin](../2026-11-21-the-sync-session-twin-imports-nothing-above-it/spec.md). It rests on what eight probes print and on readings of the tree. EXECUTED marks a claim that was run, READ one read in a file, and INFERRED one drawn from the two. It is one pull request, and it lands after part 6 and before part 11.

## The outcome wanted

- **A host developer** reads the README and finds that each sentence is true of the package. What is built is not called a plan. What is not built is not claimed. One paragraph says when another tool serves better.
- **A contributor** follows `CONTRIBUTING.md` on a new clone, line by line. The package builds, the checks run, and the pull request goes to `dev`.
- **A reader of a standing page** (`AGENTS.md`, the roadmap, the standards) meets no rule that a later ruling has overturned without being told so at the top of the page.
- **A reader of an old spec** learns from its first paragraph whether the work is built, on which day and by which pull request.

It is seen by the tests under Tests, by a check of every head run before and after the sweep, and by a diff in which no line of an old spec is removed.

## Builds on

- **[Part 6](part-6-one-checked-page-names-every-public-name-and-says-what-a-patch-release-may-change.md)**, specified and not built. Its decision 14 writes `documentation/reference/versioning.md`, "What a Release May Change", whose first words this part quotes. Its test `test_a_page_imports_vfs_only_from_a_listed_module` reads the README's Python blocks.
- **Part 4**, specified and not built. After it, a storage of `stat`, `ls` and `read` can be mounted, and every other verb is in a family a storage may leave out. Decision 5 says so in the README.
- **Part 7**, specified and not built. `docs/` is gone, a pytest marker `pages` exists, and `.github/workflows/pages.yml` starts on a change to `README.md`. It rewrites `testing.md`'s paragraph on the docs' examples and leaves the rest of that page to this part.
- **Part 9**, specified and not built. `SECURITY.md`, `THREAT_MODEL.md` and `documentation/reference/logging.md` exist, and decision 8 links them.
- **Part 5**, specified and not built. After it `cli` refuses an argument of the wrong type with `invalid`, as every verb does today, and decision 4 says so in the README.
- Nothing here rests on [part 8 of the search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-8-grep-reads-a-pattern-as-its-matcher-does-and-refuses-one-it-cannot.md) or on [part 3 of the plan for both engines](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/part-3-every-failure-to-reach-a-database-is-a-classified-answer-on-both-drivers.md). Until they land a few values of the right type still raise. Decision 4's sentence promises nothing about those, so it is true before and after either.
- **Part 11**, which lands after this one. It owns the README's install lines, its section "Supported engines" and the two install lines of the lint test.

If a page that the README links to by this part is not on the tree when it is built, the build waits. The plan's order puts all of them first.

## Terms

- *The head* of a page is what stands between its title and its first `##` heading.
- *A state sentence* is a dated sentence at the head that says the work is built, built in part, or closed.
- *The fold* is [the inventory of 2026-12-08](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/data/inventory.json), which sorted every work directory of that day as built, in part, unbuilt, held, superseded or a study.
- *A successor* is the later page a piece of work was built as.

## What the code does today

**The README.** It was read whole, and what a run can settle was run ([the probe's output](probes/part-10/what_the_readmes_claims_do_output.md)).

- `README.md:166-168` says of serving over MCP and of mounting a server that they "are drafted, not built". Both are built (READ, `src/vfs/mcp/serve.py`, `src/vfs/mcp_servers/`).
- `README.md:180-185` is a list of states from an earlier month. It gives 4,564 tests, names as "Next" the MCP surface, tools at paths and a version row on every mutation, which are built, and says the newest alpha is on PyPI and the `0.0.x` releases are yanked. The plan found that no alpha is on PyPI, that `0.0.22` is the newest version there, and that it is not yanked.
- `README.md:68-73` names 17 verbs. The package has 28 (EXECUTED). `versions`, `restore`, `destroy`, `rmedge`, `accept_body` and six verbs on rights are missing from the table.
- `README.md:119` says `search` fuses "lexical, vector, graph". It has two legs, the vector and the lexical (READ, `src/vfs/storage/ranking.py:1-27`).
- `README.md:126` lists an error kind `permission`. The kind is `permission_denied` (READ, `src/vfs/result_errors.py:132`). It also says "A raw exception always means a bug, never a bad input", while `add_mount` raises `TypeError` for a file system handed to it (EXECUTED), as the README itself says at line 178. Four patterns make `grep` raise as well: a repeat count too large, a count of 5,000 digits, 500 nested groups, and `(?u)(?a)a` (EXECUTED, [the output](probes/part-10/what_the_corrected_sentences_rest_on_output.md)). So does a text that holds half of a surrogate pair, given as the `query` of `search` or in the `ext` of `glob`, `grep` or `search` (EXECUTED, [the output](probes/part-10/arguments/what_a_wrong_value_for_each_argument_answers_output.md)). No value of a wrong type raises: each argument of each of the 28 verbs was given up to 15 of them, and every answer was `vfs.invalid` (EXECUTED, the same output).
- A client at `/mcp/verbs` can be offered 23 of the 28 verbs. `accept_body`, `add_member`, `destroy`, `remove_member` and `set_posture` are never among them (EXECUTED, [the output](probes/part-10/what_the_corrected_sentences_rest_on_output.md); `src/vfs/ops.py:286-297`).

**The three claims the plan left unchecked** are settled (EXECUTED).

| Claim | What a run does |
|---|---|
| `move` and a directory `copy` do not cross a mount | True. A file or directory moved, and a directory copied, answer `vfs.cross_mount`. A file copied crosses, with one record of severity `info` |
| A mount's permission map belongs to the node and not to the data | True of the map. One file system mounted a database `permissions="read"`, and a second one over the same file wrote to it |
| "Permissions are enforced at the node" | Half the truth. A grant and a posture made through the second file system were in force on the first at its next read. They are rows of the database |

**The package's summary.** `pyproject.toml:16` reads "The agentic filesystem. Safe file operations, knowledge graphs, and semantic search — unified for AI agents." The README's title is "Governed Data Access for AI Agents".

**`CONTRIBUTING.md`.** Its setup is `uv venv`, `uv pip install -e ".[all]"` and `uv pip install --group dev` (`:19-21`), which leaves out Rust, the WebAssembly target and the C compiler that the extension needs (`crates/vfs-core/Cargo.toml:28`, `docs/how-to/install.md:29`). It branches from `main` and opens the pull request against `main` (`:42-45`). It calls `scripts/ci.sh` "the full CI-parity matrix" (`:79`), and with no argument the script runs one leg, Python 3.13 (READ, `scripts/ci.sh:11-13`). It says "Assert on `Result` fields" (`:95`), a type that is gone. Its tree of `src/vfs/` lacks the shell, the programs, sessions and MCP (`:110-127`).

**The standards.** `tooling.md:7` says CI "also runs 3.12 and 3.14", where the matrix is 3.11 to 3.15 (`.github/workflows/test.yml:60`). `tooling.md:38` and `testing.md:23` speak of `src2/` and `tests2/`, which do not exist. `testing.md:28` names markers for MariaDB, SQL Server and Oracle; `pyproject.toml` registers `postgres` and `postgres_psycopg`. `testing.md:44` names `Result`. `testing.md:56` says `AGENTS.md` forbids a git worktree, and it now allows one. The docstring of `tests/conftest.py` describes the engine legs by their address variables and is true.

**The heads.** 407 files are a spec, a plan, a part, a numbered spec or an overview dated before 2026-12-25 (EXECUTED, [the output](probes/part-10/which_heads_say_what_is_built_output.md)).

| What the head says | Files |
|---|---|
| That the work is unbuilt or not reviewed | 290 |
| Nothing on whether it is built | 52 |
| A state of some kind | 65 |

The plan counted 235 heads that say unbuilt. That count reads fewer words, and it leaves out 21 pages of [spec 7's directory](../2026-12-09-a-files-history-is-complete-and-a-write-is-safe/overview.md), which are numbered specs and an overview and are built whole. Seven of the 65 say "awaiting review and CI on pull request 127", which merged on 2026-12-09 (READ).

**The resource specs.** vfs serves no MCP resource, sends no resource link and has no `vfs://` address (EXECUTED, by grep of `src/vfs`). Eleven specs say it does, and three say `step.paths` where the code says `step.reach` (`src/vfs/steps.py:230-281`). The 2026-12-11 spec lists each line.

**The sync session twin.** `src/vfs/sync_session.py` imports `VirtualFileSystem` under `TYPE_CHECKING` alone. The entry `("vfs.sync_session", "vfs.sync")` stands in `UPWARD_IMPORT_ALLOWANCE` with no reason beside it (`tests/lint/allowlist.py:20`).

## The problem

The README is the page the package index shows, and it goes into the wheel. It says that the first way in, an agent over MCP, does not exist. A reader who believes it leaves.

A new contributor cannot build the package from the page that says how. One who does opens a pull request against the wrong branch.

An old spec that says "nothing is built" sends its next reader to plan work that is done. The page [where the ten stand](../2026-12-25-the-last-three-of-the-ten-specs-are-written-out/where-the-ten-stand.md) records that "State lines cannot be trusted alone". The number of such pages grows with each pull request, because no rule says who changes the line.

## Decisions

### The README

### 1. Every sentence of the README is true on the day it lands and stays true on the day of the release

The README goes into the wheel of 0.1.0, and the version is set after this part. So it holds no count of tests, no version of vfs but the 0.1.0 of the promise quoted in decision 8, no "next", no "under review", and no word on what PyPI holds. Each of those was false within weeks (`README.md:182-185`).

The title, the line under it, the sections and the fences stay where the decisions below do not name them. The three Python fences that two tests read keep their order: the first `VirtualFileSystem(` stands in a fence with no `await`, before the first `AsyncVirtualFileSystem(` (`tests/test_sync.py:1154-1157`).

A link from the README is a whole address, `https://github.com/ClayGendron/vfs/blob/main/<path>`, as part 11 decides for its own link. PyPI draws the README and has no file of the repository to resolve a relative path against (INFERRED). The two relative links that remain, to `CONTRIBUTING.md` and `LICENSE`, become whole. No link goes to `context/` or `agents/`: two do today, at lines 174 and 177, and an archived spec is not documentation.

### 2. The opening names files and tools, and no longer rows

Line 13 ends "the files, rows, and tools the agent actually touches", and line 21 says "Mount your database as a file system". Both read as if vfs showed the tables a host already has. It keeps files in tables of its own.

- Line 13's last sentence becomes: "vfs enforces it on the data itself: the files and tools the agent actually touches."
- Line 21's second and third sentences become: "Keep your documents in a database you already run, serve them as a file system, and that training becomes your interface: there are few tool schemas to design and little to teach. And because it is a database you already run, there is no new infrastructure to stand up."

### 3. The table of verbs lists every verb a caller has, and rights get a sentence

The four families stay, as part 4's choice 2 has it.

| Family | Verbs | What they answer |
|---|---|---|
| Read | `read` · `stat` · `ls` · `tree` · `versions` | a file whole or a byte `range` of it, listings, and a file's earlier versions |
| Find | `glob` · `grep` · `search` · `traverse` | *where it sits · what it says · what it means · how it connects* |
| Mutate | `write` · `edit` · `mkdir` · `copy` · `move` · `chmod` · `delete` · `restore` · `destroy` · `mkedge` · `rmedge` · `accept_body` | changes; a `delete` goes to the trash and `restore` brings it back, until `destroy` or the end of its time there |
| Execute | `exec` | run the thing at a path with words and input |

Below it: "Six more verbs decide who may do this: `grant`, `revoke`, `grants`, `set_posture`, `add_member` and `remove_member`. `cli` runs a line of bash over the same files, as its caller."

The sentence "Every family follows the same contract — paths in, one answer out." is removed, since line 66 says the same.

A test compares the names with `ALL_OPS` (`src/vfs/ops.py:294`), so that a verb added later is missed by no one.

### 4. The paragraphs on resending, searching and errors say what the code does

- **Line 79.** "after a mutating verb runs" becomes "after a change", and this sentence is added: "Every verb that changes a file, an edge or a grant takes one, but for `chmod`, `destroy` and `accept_body`. The answer is kept for 24 hours unless the storage is given another `replay_hours`." The verbs that take a key were printed by the probe; the 24 is `src/vfs/storage/backends/database/backend.py:285`.
- **Line 119.** From "The caller never picks" the text becomes: "The caller never picks a retrieval strategy: the storage fuses what the words say with what they mean, and owns the ranking. A storage with no embedding provider answers from the words alone, and the answer says so." EXECUTED on an SQLite file: the answer carries an `unavailable` record of severity `info` that says the lexical leg alone answered. An `InMemoryStorage` has a stand-in provider and carries none (`src/vfs/storage/backends/memory.py:92`), which the sentence does not deny.
- **Line 120.** "A walk is one chunked SQL statement per hop, bounded by the nodes it reaches on every engine" becomes "A walk goes a hop at a time, in statements bounded on every engine". The number per hop differs by engine and by the width of the frontier (`src/vfs/storage/backends/database/traverse.py:24-37`).
- **Line 126.** The kinds read `not_found`, `wrong_kind`, `unsupported`, `permission_denied`, `invalid`, `cross_mount`. "A raw exception always means a bug, never a bad input" becomes "A verb answers an argument of the wrong type with `invalid` and does not raise. A call that sets a file system up, such as `add_mount`, raises `TypeError` or `ValueError` for a wrong argument." The sentence says "of the wrong type" and not "bad", because a few values of the right type still raise, and two other plans own them. It is true of every verb today, and of `cli` once part 5 has landed. The build runs [the probe of every argument](probes/part-10/arguments/what_a_wrong_value_for_each_argument_answers.py) again, and `cli(3)` with it. If a value of a wrong type raises or is not answered `vfs.invalid`, the old sentence is removed, the first of the two new ones is left out, and the description of the pull request names the value: the repair is not made here. "and is what will cross the MCP boundary as structured content" is removed: what a served tool sends is on the MCP page.

If the second half of spec 9 has not landed when this part is built, a refused database password still leaves a verb as a raw driver error (READ, [where the ten stand](../2026-12-25-the-last-three-of-the-ten-specs-are-written-out/where-the-ten-stand.md)). The sentence speaks of the type of an argument alone, so a password does not touch it. What it rests on is part 5, as said above.

### 5. The section on storage says the least a storage serves, and where each kind of permission lives

The first paragraph after "rather than *being* it" (`README.md:152`) becomes: "A storage that serves `stat`, `ls` and `read` can be mounted. Every other verb is in a small protocol family that a storage implements whole or leaves out. A node's `capabilities()` are derived from what its storage declares, so a store without ranked search is a first-class citizen, not a liar."

It does not count the families or list them. Part 4 can then add one with no change here.

The paragraph on permissions (`README.md:164`) becomes two sentences on each kind: "Permissions come in two layers. A mount carries a map (`"read"`, `"read_write"`, or one of those for each prefix), checked before anything is dispatched. It belongs to the mount: two file systems over one database do not see each other's maps. Postures, grants and groups belong to the data. They are rows of the storage, every file system over it obeys them, and a change holds from the next call." EXECUTED, both halves.

### 6. "Where this is heading" becomes a section on what serves and connects over MCP

The heading is "Over MCP, both ways". Its text is:

"`vfs.mcp.serve`, or `vfs serve` from a shell, serves a file system over the Model Context Protocol. A client at `/mcp` is offered one tool, `cli`, which runs a line of bash. A client at `/mcp/verbs` is offered the verbs an agent may use, each as a tool of its own; `destroy`, `accept_body`, `set_posture` and the two on members are never among them. Over HTTP each request runs as the caller its token names, and a file system that anyone may write to is refused at the start unless the host allows it.

The other direction works too. `add_mcp` connects an MCP server, and its tools appear as files under `/mcp/<server>/tools`: an agent lists them, reads a manual, and runs one with `exec`.

Both need the `mcp` extra. [Expose VFS over MCP](https://github.com/ClayGendron/vfs/blob/main/documentation/how-to/expose-over-mcp.md) and [Connect an MCP Server](https://github.com/ClayGendron/vfs/blob/main/documentation/how-to/connect-an-mcp-server.md) show each step."

Each link's text is the title of the page as it stands on the day. There is no fence: a server cannot be started in a block that a test runs to its end.

### 7. "When not to use vfs" is one paragraph, directly after the section on MCP

"If one agent works on one machine, on files nobody else shares, with no rule about who may read what, a checkout and `ripgrep` do the job with less. vfs earns its place when several callers share one tree with different rights, when a change must name who made it and be undone, or when the files should be searched by meaning. It is not a disk: no operating system mounts it, so a program outside vfs that opens a path does not see its files. It is not a store for large media, and it does not read the tables a database already holds."

It is the statement that R6 criterion 5 asks for. Its source is pin 6 of the retired decision record 069 (READ, `git show 3667fec2^:context/decisions/069-the-three-differentiators-and-the-ai-human-cloud-native-triad.md`), which says a checkout plus ripgrep wins where there is no sharing and no policy. The second last sentence is that record's pin 7.

Part 11's section "Supported engines" then stands between this paragraph and "Known limits", where that part puts it.

### 8. "Known limits" keeps four of its five bullets, and "Status" becomes "Releases"

- The bullet "Permissions are enforced at the node" is removed. Decision 5 says it in full, and it is no limit.
- The posture, the move and copy, and the two faces keep their bullets. The last is held word for word by `test_the_readme_says_neither_face_can_be_mounted_and_points_at_no_spec` (`tests/lint/test_code_shape.py:540`). The first sentence of the section becomes "What vfs does not do."
- The bullet on `edit` loses its link to an archived spec.

"Status" is replaced by "Releases and security":

"The [releases](https://github.com/ClayGendron/vfs/releases) say what changed. [What a Release May Change](https://github.com/ClayGendron/vfs/blob/main/documentation/reference/versioning.md) says what may be relied on: "The promise covers every line of Public Surface, and begins with 0.1.0. Anything that is not on that page may change in any release."

[SECURITY.md](https://github.com/ClayGendron/vfs/blob/main/SECURITY.md) says how to report a hole in private. [THREAT_MODEL.md](https://github.com/ClayGendron/vfs/blob/main/THREAT_MODEL.md) says what vfs defends against and what it does not. [Logging](https://github.com/ClayGendron/vfs/blob/main/documentation/reference/logging.md) lists what each logger writes and at which level.

The tests run on SQLite and on every PostgreSQL version vfs supports, and a change that leaves a counted line of the Python package untested does not pass."

The quoted words are copied from `versioning.md` as it stands on the day, and a test compares them. The last sentence says "counted" because the gate leaves out lines by a list, `pragma: no cover` among them, which 28 lines of `src/vfs` carry (READ, `pyproject.toml:204-215`). It rests on `fail_under = 100` and on `.github/workflows/test-dialects.yml`, and carries no number to grow old.

This also answers R8's criterion that the promise of security link to the threat model. The roadmap's own section keeps its text, by decision 14.

### 9. The package's summary is the README's headline

`pyproject.toml`'s `description` becomes: "Governed data access for AI agents: one namespace of everything an agent can see, search, and change." The retired decision record 075 makes the headline the PyPI summary as well (READ, its pin 1), and R6 criterion 4 asks for one headline wherever a reader lands. The version and the classifier are not touched.

`documentation/overview.md` already has the headline. The mission's "agentic filesystem" stays: the plan leaves the mission out.

### The pages for contributors

### 10. `CONTRIBUTING.md` gives the commands `AGENTS.md` gives, and sends the pull request to `dev`

Its headings stay, "Quality checks" among them, since `scripts/ci.sh:20` cites it. The paragraph on Windows and the paragraphs on downloading the programs stay as they are.

- **Prerequisites** gains three lines: "**[Rust](https://rustup.rs)**, stable: part of vfs is a Rust extension, and it is built on your machine"; "**A C compiler**, such as `gcc`, `clang` or the Visual Studio build tools: the extension compiles C code"; and "**Docker**, only to run the tests on PostgreSQL".
- **Setup** becomes, after the clone: `rustup target add wasm32-unknown-unknown`, then `uv sync --all-extras --group dev`. Then: "The extras carry the database drivers, and a plain `uv sync` removes them. After a change to a file under `crates/`, run `uv sync --all-extras --group dev --reinstall-package vfs-py`: `uv` keeps the built extension and does not notice the edit."
- **Making changes** becomes: "1. Create a branch from `dev`. 2. Write the test first and see it fail, then make the change. 3. Run the quality checks. 4. Open a pull request against `dev`." Then: "It is reviewed, squashed to one commit and merged by a maintainer. A release moves `dev` to `main`."
- **Quality checks**: the sentence at line 79 becomes "`scripts/ci.sh` runs the whole gate on Python 3.13: lint, format, types, the tests under 100% coverage, the examples and the size of the wheel. `scripts/ci.sh 3.14` runs the leg of another version. A pull request that touches the code or the tests runs all of them, so on a small machine it is enough to run the three checks above and the tests of what you changed. A change to `documentation/`, `docs-app/` or a docstring also needs `scripts/docs.sh check`, which needs [bun](https://bun.sh). A change of a page also needs `scripts/docs.sh pages`, which does not."
- **Writing tests**: line 94 names `InMemoryStorage` in place of `DatabaseStorage` over `:memory:`. Line 95 becomes "Assert on the answer's own fields (`success`, `rows`, `errors`)", with the same link to `testing.md`.
- **Project structure** becomes a list of the packages alone: `src/vfs/` (the file system, its verbs and its two faces), `src/vfs/storage/` (the storage protocols and the database storage), `src/vfs/shell/`, `src/vfs/programs/`, `src/vfs/mcp/` and `src/vfs/mcp_servers/`, `src/vfs/results/`, `crates/` (the engine and the shell's machine), `tests/`, `documentation/`, `docs-app/`. A list of files goes stale with each new one, and this one names 6 of the 52 modules directly under `src/vfs/`.
- **The design record** line becomes "How we work says how work is done. AGENTS.md holds the rules every change keeps. Specs are under `agents/`." The first two names are links, to `documentation/maintainers/how-we-work.md` and `AGENTS.md`.
- **Tooling reference**: the `uv` row's command is `uv sync --all-extras --group dev`.

`lint.yml` starts on `CONTRIBUTING.md` as well, in both of its lists of paths. The tests that hold the page are in `tests/lint`, and no workflow starts on it today (READ).

### 11. `AGENTS.md` names four audiences, and no rule of it changes

The heading becomes `## Production posture: real databases, real scale, four audiences`. The three places that cite the section cite "Production posture" (`context/standards/how-we-code.md:37`, `.claude/skills/spec_review/SKILL.md:116`, `context/reviews/README.md:200`), so none of them moves.

The second sentence becomes "Four audiences share the same storage backend and each is first-class:", and the list:

- "**Agents**, over MCP or inside a host's process, doing read → edit → write and search loops (small batches, latency-sensitive, high concurrency)."
- "**Host developers** who build an application on the Python API: a name they rely on keeps its meaning, and a wrong argument is refused in words."
- The bullet on ETL developers and data pipelines, word for word as it is, with its contract of 10,000 files.
- "**People who approve** what an agent asks to do: few calls, each made by a person, who needs the question in plain words and an answer that is kept."

The plan's choice 8 takes this side. [The ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) call it ruled. The last bullet names an audience and claims no feature: the rules of this file bind designs, and the design for that audience is spec 3's.

### 12. `tooling.md` and `testing.md` describe the tree that is there

| Place | Today | After |
|---|---|---|
| `tooling.md:7` | "CI also runs 3.12 and 3.14" | "CI runs 3.11 to 3.15" |
| `tooling.md:38` | "`src2/` and `tests2/` are excluded …; never chase errors there." | Removed |
| `tooling.md:60`, `:62`, `:79` | "The gate before a commit", "Before any commit touching" | "The gate before a pull request", "Before a work branch's pull request to `dev` that touches". One sentence is added: "On a small or shared machine the pull request's own run is the gate, as [AGENTS.md](../../AGENTS.md), "Tooling", says." |
| `testing.md:5` | "before any commit lands on `main`" | "before a pull request is merged to `dev`" |
| `testing.md:23` | "`tests2/` is archived …" | Removed |
| `testing.md:28` | "(`postgres`, `mariadb`, `mssql`, `oracle`)" | "(`postgres`, `postgres_psycopg`), and `programs(*names)` for a test that runs a downloaded program", and part 7's `pages` if it has not added it |
| `testing.md:44` | "Assert on `Result` fields directly." | "Assert on the answer's own fields directly." |
| `testing.md:56` | "never in a git worktree, which AGENTS.md forbids" | "in this checkout, since a built extension belongs to the checkout it was built in" |
| `testing.md:79` | "before any commit touching src/ or tests/" | "before a pull request that touches src/ or tests/" |

Reason: these are what R6 criterion 2 asks of the two pages, and each disagrees with `AGENTS.md` or the tree today. `tests/conftest.py`'s docstring is true and is not changed. The heading of `tooling.md` that changes is cited nowhere by name in `context/standards/`, `.claude/` or `scripts/`; the build greps for it once more.

### 13. `how-we-work.md` says who writes the state sentence, and what Maintainers holds

- Under "Where prose lives" it gains: "The pull request that builds a spec says so at its head, in one sentence that names the pull request and the day it is written. A spec that is built in part says which part, and one that is given up says what replaced it."
- Line 91's "this page, the constitution, the standards and the roadmap" becomes "this page and the others in its section". The constitution, the standards and the roadmap are under `context/` and are not published.

Without the first, the sweep below is made again in a month. The number of the pull request is known once it is open, and the sentence is its last commit. The day of the merge is not known then, so the day written is that of the commit.

Part 11's pull request follows the rule as every later one does: it marks its own head and the plan's.

### 14. The roadmap keeps its text and gains a note at its head

The note is one paragraph under the title, before the list that holds its status:

"**Superseded, <the day>.** This page is kept as the record of what was planned and is not kept true. What stands between the tree and 0.1.0 is in [the ten specs](../../agents/2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). The criteria here that later rulings overturned are listed in [section 5 of the reading of its stories](../../agents/2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/stories.md). Since that list was made, the root was laid out anew: a tool is a file under `/bin`, and not under `/.vfs/bin`. Two rulings of 2026-12-12 add what this page does not have: a deleted file is to be kept a year by default, and a principal may have a display name. Where this page and a spec under `agents/` differ, the spec holds."

Each of the three was read against its ruling and the roadmap (READ). The first is the seventh ruling of 2026-12-15, in [the plan of tools](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md), and the roadmap says `/.vfs/bin` (`context/standards/roadmap.md:781-782`). [The year in the trash](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md) is ruled and not built: the default is 90 days (`src/vfs/storage/backends/database/backend.py:283`), so the note says "is to be". The roadmap names no period for the trash and no name to display, so those two add to it and overturn nothing. wasiverse is not in the note, because section 5 of that reading already lists it.

The build checks each of the three against its ruling and against this page, and leaves out one that does not hold. The row for the roadmap in `context/standards/README.md:11` becomes "What "0.1.0 is done" meant in November 2026, domain by domain. Superseded; its first paragraph says by what."

It is the plan's choice 7. The lines of the roadmap that other parts of this plan leave to this one, for K9, X3 and X4, are covered by the note and are not edited.

### 15. What the constitution and the mission no longer match is recorded here, and neither is edited

The plan leaves their rewriting to a spec of its own. The differences read at `0b0dbfda` are:

| Page | It says | The tree has |
|---|---|---|
| Constitution 1.2 | `VFSEntry` in `src/vfs/models.py` | `Entry` in `src/vfs/models/entry.py`; no class `VFSEntry` |
| Constitution 1.2 | Seven kinds: file, directory, chunk, version, edge, tool, api | Two, `file` and `directory` (`src/vfs/paths.py:45`). Chunks, versions and edges belong to a file and have no path |
| Constitution 1.3 | `Candidate`, in `src/vfs/results.py`, as what every operation returns | A row type for each verb, on `Outcome` |
| Constitution 1.4 | A mount is an `AsyncVirtualFileSystem` inside another, at one segment | A mount is a storage, at any depth, and a file system is refused as one |
| Constitution 1.4 | A crossing raises `CrossMount` | It answers `vfs.cross_mount` |
| Mission | "the agentic filesystem", with local disk and SQL Server among its sources | "Governed data access for AI agents", on SQLite and PostgreSQL |

A later spec that amends them starts from this table. Reason for keeping it here and not in a note on the page: the constitution is what a review checks a spec against, and a note that says parts of it are stale without saying what holds would weaken the parts that are not.

### The old specs

### 16. The sweep covers every file that is a spec on the day it is made

It opens each `spec.md`, `plan.md`, `part-*.md`, `overview.md` and numbered `NN-*.md` directly inside a work directory of `agents/`. That widens the plan's list in two ways. The numbered specs and the overview of spec 7 are included, since all 21 are built. And a file is judged by what is built, not by whether it says "unbuilt": 52 say nothing either way, and at least the parts of spec 7 among them are built.

The files of 2026-12-25 are included, of all four plans of that day. The plan of this work and part 11 are listed as left alone, since part 11's pull request marks both. This part's own row is "built", by its own pull request. By the time this part lands, parts 2 to 9 of its own plan are built, and parts of the other three plans may be. An older spec that one of them folds is built through it.

### 17. A file is called built on one of three kinds of evidence, and otherwise is left alone

1. The message or description of a merged pull request, or a page in the tree that was checked against it, names the spec as built.
2. What the spec's decisions say is found in the tree: the names, tables and tests they give, or the behaviour, shown by a run.
3. A successor was built, and it names the older spec as what it is written from, converts, adapts, updates, combines, completes or implements, or rules on its choices. This alone proves nothing about the parts it does not take. So each decision and each open choice of the older spec is set beside the successor: taken, replaced by a named decision, or left. With none left the state is "built as another page". With one left the state is "built in part as another page". The row of `data/heads.json` holds the words of the successor that name the older spec, with their place, and the list of what is left.

No successor says in words that it takes an older spec's place, so no row may rest on that. All 32 of the first sort are named by theirs, and [the places and words are printed](probes/part-10/where_a_successor_names_the_spec_it_was_built_from_output.md) for the rows to start from (EXECUTED).

Two things are not evidence. That a pull request changed files in the directory is not: #126 and #143 added and edited specs they did not build. That a test named in the spec exists is not, unless the test is of the behaviour the spec adds: [the probe that counts them](probes/part-10/what_the_tree_says_of_each_unbuilt_head_output.md) finds many a named test that is older than its spec.

A file that cannot be settled by these gets no sentence and is listed as not settled. A missing sentence costs a reader a search. A false one costs the work itself.

### 18. The sentence has six forms, and stands as its own paragraph directly under the title

| State | The sentence |
|---|---|
| Built | "Built on <day>, by pull request <number>. What follows was written before that and is not changed." |
| Built in part | "Built in part on <day>, by pull request <number>: <what is>. Not built: <what is not>." |
| Built as another page | "Built on <day>, by pull request <number>, as `[<the successor>](…)`, which holds where the two differ." |
| Built in part as another page | "Built in part on <day>, by pull request <number>, as `[<the successor>](…)`, which holds where the two differ. Not built: <what is not, with a link to where it stands>." |
| Replaced or given up | "Closed on <day> without being built: <why, or what replaced it, with a link>." |
| Built before 2026-12-05 | "Built before 2026-12-08, as `[the inventory of that day](…)` records." |

Where several pages or pull requests built it, each is named, with its day. A part whose head says it was withdrawn is closed already: it gets no sentence, and it does not make its plan "in part". Four rows of the first sort are known to need the form "built in part as another page":

| Older spec | What is not built |
|---|---|
| [`exec` is the one verb](../2026-12-06-exec-is-the-one-verb-that-runs-the-thing-at-a-path/spec.md) | Its decision 4 starts a stored WebAssembly module, and `exec` of one answers 126 (EXECUTED, [the output](probes/part-10/what_the_corrected_sentences_rest_on_output.md)). That is [part 12 of the programs plan](../2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/part-12-exec-of-a-stored-webassembly-module-runs-it.md) |
| [The files one write call changed](../2026-12-12-the-files-one-write-call-changed-are-found-by-that-call/spec.md) | Its choice 3, whether a write names its caller once. [The successor](../2026-12-12-every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name/part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md) leaves it to that spec, at line 299 (READ) |
| [The wire adapter's source](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md) | Its head says it is superseded in part by the first landing, with four later landings (READ). The specs of those landings are successors too, and its resource links were built and removed |
| [A registered host tool](../2026-11-25-a-registered-host-tool-has-a-manual-in-vfs-bin-and-runs-by-name-through-run/spec.md) | Its rulings 6 and 9 and its decision 11: a tool that asks through its context, and the proof of an approval when a run resumes. [The successor](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) leaves both to the second part of spec 3, at lines 188 and 271 (READ), which is [the plan for a step that asks](../2026-12-25-a-step-that-asks-is-stored-as-a-question-and-its-work-resumes-from-that-step/plan.md) |

The day is the day the pull request merged. In the pull request that does the building, which has not merged yet, it is the day the sentence is written.

The last form exists because the history of a shallow clone begins on 2026-12-05 (EXECUTED), and a number that cannot be read is not guessed. A spec that the inventory calls built in part, and that no later pull request finished, takes it as "Built in part before 2026-12-08, as `[the inventory of that day](…)` records: <what is>. Not built: <what is not>." Where the full history is at hand and names the pull request, the first form is used.

Nothing else on the page changes, so the old text may say "nothing is built" one paragraph below. The sentence is dated and stands first, and the old one is the record of its own day. The plan asks for this: "no other line changes".

A file whose head already says truly that it is built is left alone. One that says "awaiting review" or names only a branch gets the sentence, since a reader cannot tell from it that the work is on `dev`. A file that is not built gets nothing. So does a study.

### 19. The list is made first, committed, and begins from the sort below

The build writes `data/heads.json` in this work directory before it edits a head. It has a row for every file decision 16 covers, those that get no sentence included. Each row holds the file, the state, the day, the pull request, the kind of evidence of decision 17 with its place, the successor if there is one, and what is left. A row with no sentence is "left alone", "not built" or "not settled", and gives its reason; a study and a withdrawn part are "left alone". A reviewer then checks 407 rows and more in one table, and a wrong row is put right in one place.

`data/mark_the_heads.py` writes the sentences. It reads that file and nothing else, resolves every link it adds, and writes nothing at all if one file already holds a sentence of one of the forms. With `--check` it writes nothing and compares each file with its row. It begins from [a draft that was run](probes/part-10/draft_mark_the_heads.py), which holds the forms, the fields of a row and the comparison.

The 32 rows marked "through" are each read against their successor, decision by decision, before the list is committed.

The list begins from [the first sort](probes/part-10/the_first_sort_of_the_heads_output.md), which names 226 files and lists the 181 that are left. For 151 of the 226 it gives the state, the day and the pull request; for the other 75 it has the fold's record alone. In short:

| By | Files known to be built, whole or in part |
|---|---|
| #125 and #130 | 15 specs of MCP serving and policies, the media spec in part |
| #127 | the scope spec of the shell and the directories of its eight landings; the known failures in part |
| #129 | 20 numbered specs and their overview, and 18 older specs built as them |
| #133 | the plan of the call log and parts 2 to 9, and 4 older specs |
| #135 | the plan of the session and parts 2 to 10, and 5 older specs |
| #142, #143 | the plan of tools and parts 2 to 19, parts 2 to 4 of the plan that followed it, 4 older specs and 3 side specs |
| #147 | the plan of programs and its parts 2 to 6, 9, 10, 11 and 13 |
| Before 2026-12-08 | 75 that the fold records as built or in part |

The sort is READ from pages that were checked against the tree, chiefly [where the ten stand](../2026-12-25-the-last-three-of-the-ten-specs-are-written-out/where-the-ten-stand.md), and each row is checked again under decision 17. A plan with a part that is not built is itself built in part. Those that the fold called "part" are read again, since later pull requests finished several.

Of the 181 left, most are open work and stay as they are. The build looks first at those that a pull request after 2026-12-08 may have settled in passing: the small shell fixes of #127, the programs' older designs of 2026-11-25, which #147 replaced, and the side specs of #143 and #148.

### 20. Fourteen specs also say what in them no longer holds

The eleven specs that the 2026-12-11 spec lists under "The stale lines" get, after the state sentence and in the same paragraph: "vfs serves no MCP resource, sends no resource link and has no `vfs://` address: these were built and removed within pull request 130. `[The list of stale lines](…)` names each place where this page says otherwise."

The three it lists under "the old meaning of `step.paths`" get: "Where this page says `step.paths` for every path a step acts on, the code says `step.reach`; `paths` is the caller's own argument." One of the three, [a job is interrupted and resumed](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), is not built, and gets "Checked on <day>." and then this sentence, with no state. So does any of the fourteen whose head is left alone because it already says truly what is built.

It is side (b) of that spec's first choice, and its second choice is taken as it stands: no title changes. That spec is then built, and its own head says so. Two specs that speak of a remote server's resources stay as they are, as it decides.

### 21. The sync twin's edge stays, with its reason beside it

`tests/lint/allowlist.py` gains one comment of at most two lines above the entry: `# The session names the file system it was made by in a public signature; the import is for typing alone.` The directory's head says: "Closed on <day> without being built: the edge stays, since a public constructor names its public class, and the reason is beside its entry in `tests/lint/allowlist.py`."

`test_the_constructors_and_the_context_managers_are_twins` in `tests/test_sync.py` stays, since it holds the signature that needs the edge.

### 22. The pull request's description names the two choices it confirms

It says, in its first lines, that merging it confirms the plan's choice 7, the roadmap superseded and not trued, and choice 8, four audiences in `AGENTS.md`. It gives the count of heads by state, as `--check` prints it, and the list of files not settled. The plan asks for the first two.

## Left as it is

- The README's install lines and the engines' table: part 11. Until it lands, the install line names a version that does not exist. A lint test holds that line, and one part changes both.
- The README's fences. All run today under the root `conftest.py`, and part 7 keeps that runner. One runner for the README and the pages would be tidier, and changes nothing a reader sees.
- The body of every old spec, and every study, probe and review.
- The pages of `context/` that this part does not name.

## Tests

Each is written first and seen to fail, but where marked. They are in a new file, `tests/lint/test_standing_pages.py`. Those that read the README carry part 7's marker `pages`.

- `test_the_readme_names_every_verb`: the names in the column "Verbs" of the table under "The verb surface" and in the first sentence below it are together `ALL_OPS`, with none twice. Fails today by eleven names.
- `test_the_readme_dates_nothing`: the README holds none of "yanked", "drafted, not built", "Under review", "newest alpha", and no number followed by "tests".
- `test_the_readme_links_by_whole_address_to_files_that_exist`: every link is `https://` or an anchor of the page; one that begins with the address of `blob/main/` names a file of the checkout; none leads into `context/` or `agents/`.
- `test_the_readme_quotes_the_promise_as_it_is_written`: the quoted words under "Releases and security" are in `documentation/reference/versioning.md`, once the marks of a link are taken off.
- `test_the_readme_says_when_not_to_use_vfs`: the section exists, is one paragraph, and stands after "Over MCP, both ways" and before "Known limits".
- `test_the_package_is_summed_up_by_the_headline`: `description` in `pyproject.toml` begins with the README's title after its dash, compared without case.
- `test_contributing_gives_the_commands_of_the_working_agreement`: each line of a shell block of `CONTRIBUTING.md` that begins `uv sync` or `rustup` is, its comment aside, a command of the block under "Commands" in `AGENTS.md`; the page holds no `uv pip` and no "against `main`"; every relative link leads to a file.
- `test_the_working_agreement_names_four_audiences`: the section "Production posture" of `AGENTS.md` has four bullets before "Consequences that bind design work", and one of them holds "10,000+ files".
- `test_the_roadmap_says_first_that_it_is_superseded`: the first paragraph under its title begins "**Superseded" and links to `work.md` and `stories.md`.

Existing tests:

- `test_the_readme_tells_the_truth_after_the_yank` (`tests/lint/test_code_shape.py:526`): the message of the line on `0.0.22` becomes "the README names a version of vfs, which goes stale". The line on "previous-generation API" stays. The other lines are parts 7's and 11's.
- `test_the_standards_agree_with_the_tree` (`:488`): the words refused in `tooling.md` gain `src2/`, and those in `testing.md` gain `tests2/`, `mssql` and "`Result` fields".
- `test_the_lint_workflow_covers_context` (`:480`) asks for `CONTRIBUTING.md` as well.
- `test_the_docs_name_the_two_faces`, the test of the bullet on the two faces, the test of `/.agents`, and the README's fences pass unchanged. The build runs each: the fences by `uv run pytest README.md -p no:cov -n 0`.

No test reads the heads of `agents/`. A work directory may be deleted once its work is released, and the rule of decision 13 is kept by the review. The sweep is checked once, by two commands whose output goes in the pull request.

- `git diff --numstat origin/dev -- agents`, in which every old file shows no line removed.
- `data/mark_the_heads.py` run again with `--check`. It opens every file decision 16 covers, those of 2026-12-25 included, and fails unless each file of `data/heads.json` that is to have a sentence holds exactly that sentence as the first paragraph under its title, no other file holds a sentence of one of the forms unless its row is "left alone", and every file it opened is in the list. It prints the counts by state. It is run before the sweep as well, and is seen to fail.

The draft was tried on a copy of `agents/` with a made-up list of 436 files (EXECUTED, [the output](probes/part-10/what_the_closing_check_sees_output.md)). The check failed before the sweep with 388 faults, which is every file that was to have a sentence, and passed after it with none, and no file lost a line. It failed again on a wrong number, on a sentence taken out, on a sentence the list does not give, and on a file left out of the list. The probe that counted the heads for this spec is not used for this, since its pattern does not see "Built on 2026-12-11".

Neither command can find a false mark. So the code review reads against the tree every row that is marked built in part, in any form, or built as another page, and 20 of the other rows that get a sentence, chosen by `random.Random(10).sample` over their paths in order. One false row among the 20 sends the whole list back: each row is read again before the next review. The rows read are named in the review.

## Scope

**In.** `README.md`, but for part 11's lines; `CONTRIBUTING.md`; one section of `AGENTS.md`; the `description` of `pyproject.toml`; `context/standards/roadmap.md` (one paragraph), `tooling.md`, `testing.md` and one row of `README.md` there; `documentation/maintainers/how-we-work.md` (two sentences); `tests/lint/test_standing_pages.py`, new, three tests of `tests/lint/test_code_shape.py` and one comment of `tests/lint/allowlist.py`; two lines of `.github/workflows/lint.yml`; `data/heads.json` and the script beside it, here; one paragraph at the head of each spec that is built, closed or stale.

**Out.**

| Not here | Where |
|---|---|
| `release.md`, `CHANGELOG.md`, the engines' page | Part 11 |
| `SECURITY.md`, `THREAT_MODEL.md`, the logging page | Part 9 |
| "Project stage" of `AGENTS.md` | Rewritten by a person after the release, as part 11 says |
| The constitution and the mission | A spec of its own, from the table of decision 15 |
| The head of part 11 and of the plan | The rule of decision 13, which part 11's pull request follows as every later one does: it marks its own head and the plan's |
| Any code under `src/vfs` | Nowhere; no behaviour changes |

## What the docs must say

The pages are the work, and the decisions give their text. `documentation/maintainers/how-we-work.md` is published, so the build runs `scripts/docs.sh check` as `AGENTS.md` asks, or lets the pull request run it.

## Earlier decisions this reverses

- The README's three-line opening, "the files, rows, and tools", fixed by pin 3 of the retired decision record 058. One word goes, because no table of rows can be mounted.
- "Status" as a list of what is implemented, under review and next, of the same record's pin 7, which asks that the README say what is real. The aim is kept, and the list is not.
- `CONTRIBUTING.md`'s pull request against `main`. `AGENTS.md` overturned it already.

## Not checked

- Whether each of the 226 files of the first sort is built in every decision it makes. The sort rests on pages that were checked against the tree, and a sample was read.
- Which decisions of the 32 older specs marked "through" their successors left, but for the four named in decision 18. Decision 19 has each read.
- The 181 others, but for a sample. Decision 19 sorts them.
- That the text of parts 4, 5, 6, 7, 9 and 11 lands as specified. Each sentence here that rests on one names it.
- `CONTRIBUTING.md`'s steps on a new machine. The commands are those of `AGENTS.md` and of CI, and none was run here.
- How PyPI draws a relative link, and that a whole address to `blob/main/` answers before `dev` is moved to `main`. Until the release, a link to a page new on `dev` finds nothing.
- The README's claims on Postgres. The probes ran on memory and on SQLite. The check of an argument's type stands before any storage is asked (READ, `src/vfs/params.py:1-12`), so the engine should not matter to it (INFERRED).
- The full suite was not run.

## Choices to confirm

1. **The roadmap is superseded by a note and not trued.** The plan's choice 7, on the side taken there. Merging this part confirms it.
2. **`AGENTS.md` names four audiences.** The plan's choice 8. Merging this part confirms it.
3. **Whether "rows" leaves the README's opening.** Keep the ratified line, or drop the word. Taken: drop it, since vfs does not serve a host's own tables.
4. **Whether an old spec's false first paragraph is rewritten.** Rewrite it, or put a dated sentence above it. Taken: the sentence above, which removes nothing.
5. **What becomes of a spec whose state cannot be settled.** A sentence that says so, or silence and a line in the pull request. Taken: silence, since a wrong mark costs more than a missing one.
6. **Whether the pull request that builds a spec must mark its head from now on.** Taken: yes, one sentence of `how-we-work.md`. It is a rule on how work is done, and one line to take back.
7. **Whether the package's summary changes with the README.** Taken: yes. It is shown by PyPI from the next upload, and any later release can change it.
8. **Whether what is stale in the constitution is marked on its page.** Mark it, or record it here. Taken: recorded here, and the page is untouched.
9. **How much the README promises about a refused argument.** That every bad argument is answered `invalid`, once part 8 of the search plan and part 3 of the plan for both engines have landed, or that one of the wrong type is. Taken: the wrong type alone. It is true in any order of landing, and a promise can be widened later and not narrowed.

## One line

The README claims only what the package does and says when not to use it, the contributor's page builds the package and points at `dev`, the standing pages carry the rulings, and each old spec that is built says so first, by day and pull request.
