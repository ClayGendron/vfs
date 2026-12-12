# The specs that still describe MCP resources, resource links and the vfs URI codec say what the server serves today

A draft, written on 2026-12-11. It is not reviewed, and nothing is built. Checked against the branch `policy-allow-deny-and-mcp-serving` at `7d3fccfa`, the head of pull request 130's Low fixes. It serves decision 4 of [the record of the Low decisions](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-the-low-designs-to-build.md), which leaves the stale specs unrewritten in that pull request and asks for this spec instead.

## The outcome wanted

A reader of a spec under `agents/` about MCP serving or the wire adapter is not told that vfs serves `resources/*`, emits resource links, or has a `vfs://` URI codec. Each line that says so is rewritten to what the code does, or the spec carries a mark at its top that it is superseded on that point, with a pointer to what holds. A test name a spec cites either exists in `tests/` or is marked as never built or removed.

## Builds on

- Commit `b48ffefd` ("apply PR review Group A fixes (F1-F3)") on the same branch deleted `src/vfs/mcp/uri.py`, `src/vfs/mcp/resources.py`, `tests/mcp/test_uri.py` and `tests/mcp/test_resources.py` (EXECUTED: `git log --diff-filter=D` on those four paths).
- Pull request 130 must land on `dev` first; this work edits documents only, on a branch off `dev` after it.

## What the code does today

- `src/vfs/mcp/` holds `__init__.py`, `__main__.py`, `adapter.py`, `auth.py`, `cli.py`, `schemas.py`, `serve.py` and `strict_base64.py`; there is no `uri.py` and no `resources.py` (EXECUTED: `ls`).
- No name `read_bounded`, `RESOURCE_READ_BYTE_BUDGET`, `LINK_BUDGET`, `vfs_uri` or `on_read_resource` appears under `src/` (EXECUTED: `grep -rn`).
- `adapter.py` still emits inline `ImageContent` and `AudioContent` under `MEDIA_BLOCK_BUDGET = 8`, `MEDIA_BLOCK_BYTE_BUDGET = 1 << 20` and `MEDIA_BYTE_BUDGET = 4 << 20` (`src/vfs/mcp/adapter.py:118-124`), and emits no `ResourceLink`.
- The inverse adapter still decodes a foreign `resource` and `resource_link` block, recording a link under the `links` extra (`src/vfs/mcp/adapter.py:1544`, `:2237-2300`). Lines of the reads-back spec that describe decoding those foreign blocks are therefore still true.
- `MEDIA_METADATA_COLUMNS` still exists (`src/vfs/mcp/schemas.py:59`).

## The problem

Twelve specs under `agents/` describe MCP serving and the wire adapter. Ten of them still say, in places, that the server serves resources, emits resource links within a 64-link budget, and translates paths through a `vfs:///` codec in `src/vfs/mcp/uri.py`. A reader planning work from those specs plans against code that does not exist, and a reviewer checking a change against them reports drift that is not drift. AGENTS.md treats a spec as the one document a piece of work has, so a stale spec misleads every later reader.

## The stale lines

Each entry gives the spec, the lines, and what is no longer true. A line number is at `7d3fccfa`.

1. [Serve answers each request under its own authority](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), 260 lines. The most affected.
   - Line 7 (outcome) and line 260 (one line): describe serving `resources/read`.
   - Line 15 (builds on): relies on landing 3 for `src/vfs/mcp/uri.py`.
   - Lines 26 and 36 (terms, facts): define and probe `read_bounded`.
   - Line 31: states `src/vfs/mcp/` holds three files and no `resources.py`; both halves are now out of date.
   - Line 41 (problem): counts resource reads among the hazards.
   - Lines 91, 101, 107, 126, 127: the middleware, stdio authority, empty-intersection rule, cache hints and handler registration name `resources/list`, `resources/templates/list`, `resources/read` and `on_read_resource`; the server registers no resource handler.
   - Line 129 onwards and decision 10 (lines 131-150): `src/vfs/mcp/resources.py`, its template `vfs:///{+path}` and its 12 MiB bounded read.
   - Decision 11 (lines 151-165): `SupportsReadBounded`, `AsyncVirtualFileSystem._read_bounded` and the storage's `read_bounded`.
   - Line 171 (cost): the per-`resources/read` cost row.
   - Lines 187, 191, 193, 194 (tests): `test_bounded_body_fetch_checks_size_and_rights_again`, `test_verb_dispatch_provenance_paging_and_client_vid` and `test_resources_discovery_errors_and_byte_budget` are absent from `tests/`; `test_wire_rights_do_not_leak_across_tenants` exists but no longer compares `resources/read`.
   - Lines 206-209 (scope): `read_bounded_row`, `DatabaseStorage.read_bounded`, `_read_bounded` and the new `resources.py`.
   - Lines 242, 252, 255: the not-checked note on Postgres `read_bounded`, choice 3 (both addresses serve resources) and choice 6 (`SupportsReadBounded` strict).
2. [The wire adapter emits media blocks, resource links and vfs URIs](../2026-12-10-the-wire-adapter-emits-media-blocks-resource-links-and-vfs-uris/spec.md), 222 lines. Its title and most of its body.
   - Title, line 1, and line 222 (one line): resource links and a `vfs:///` codec.
   - Line 16: reserves `links=64` in `WireBudgets`; the field does not exist.
   - Line 35 is a dated fact and stays true of its date.
   - Decision 1 (lines 48-63): `src/vfs/mcp/uri.py`, removed.
   - Decision 2 (line 64): `LINK_BUDGET` and the `links` field, absent.
   - Decision 3 table (lines 74-77): the "otherwise a `ResourceLink`" fallback; the code falls back to the placeholder alone.
   - Decision 5 (lines 89-97): emitting `ResourceLink`, absent.
   - Decision 7 (line 105): the `"links"` count in `vfs.elided`.
   - Lines 108, 116, 117: link handling on legacy revisions and on the `cli` terminal row.
   - Decision 10 consumers (lines 122-124): `serve()` in `src/vfs/mcp/resources.py`, removed.
   - Cost rows 132 and 134: link classification and `vfs_uri` encoding.
   - Lines 142, 145, 179, 182, 188, 194: exports, scope and docs naming `uri.py`, `test_uri.py` and `resources/read`.
   - Tests (lines 154-165): `test_vfs_uri_round_trips_canonical_and_special_paths`, `test_path_from_vfs_uri_rejects_malformed_and_unsafe_uris`, `test_first_fit_media_budgets_and_ten_thousand_image_batch`, `test_legacy_revisions_downgrade_audio_and_links_with_fallback_placeholders` and `test_run_terminal_row_attaches_image_or_link_only_when_shown` are absent from `tests/`.
   - Choices 3, 4 and 5 (lines 216-218): scheme case, `Graph` link exclusion and the `"links"` elision count.
   - The image and audio parts (decisions 2 to 4 for media, 6, 8, 9) still describe the code.
3. [The wire adapter projects a result to MCP blocks within budget](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), 174 lines.
   - Line 7 (outcome): a file that cannot fit "can arrive as a resource link".
   - Line 65: `WireBudgets` with a link maximum.
   - Line 89 (table): `ResourceLink` for other binaries.
   - Line 101: `src/vfs/mcp/uri.py` and `vfs_uri`.
   - Line 145: `tests/mcp/test_uri.py` and `test_resource_uri_round_trip_and_rejections`, absent.
   - Lines 153, 155: scope naming `uri.py` and `resources/read`.
   - Line 174 (one line): links.
   - Lines 123-124 describe decoding foreign `resource` and `resource_link` blocks and are still true.
4. [The wire adapter reads an MCP reply back into an answer](../2026-12-10-the-wire-adapter-reads-an-mcp-reply-back-into-an-answer/spec.md), 248 lines.
   - Lines 17-18: builds on `LINK_BUDGET = 64` and landing 3's links.
   - Lines 175, 213: `uri.py` named as unchanged or as landing 3's.
   - Lines 177, 215: `resources/read` named as the serve spec's or the connected server's.
   - Lines 195, 198: `test_native_round_trip_across_all_seven_outcome_subclasses` and `test_foreign_block_table_and_extras`, both absent from `tests/`.
   - Lines 7, 84, 118, 145-153 and 222 describe decoding foreign blocks, including `resource_link`, and are still true.
5. [The wire adapter projects a verb's structured answer within budget](../2026-12-10-the-wire-adapter-projects-a-verbs-structured-answer-within-budget/spec.md), 201 lines: lines 16, 96, 118 and 163 name landing 3 as "media blocks, links and `vfs://` codec" and `src/vfs/mcp/uri.py`; line 166 names "resource reads" as the serve spec's.
6. [The wire adapter declares the MCP tool surface](../2026-12-10-the-wire-adapter-declares-the-mcp-tool-surface-schemas-and-hints/spec.md), 220 lines: lines 151 and 182 list "resource links, and `src/vfs/mcp/uri.py`" as landing 3. Line 106 (`MEDIA_METADATA_COLUMNS`) is still true.
7. [The wire adapter projects an answer's text and a line's shown output to one reply](../2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/spec.md), 273 lines: line 59 describes landing 3 as "up to 64 resource links" and the URI codec; line 140 lists "link blocks ... and the `vfs://` codec". Line 54 is about the `mcp-types` bound and is still true.
8. [The `cli` tool runs one shell line per call](../2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/spec.md), 197 lines: lines 17 and 163 name the `vfs://` codec and `ResourceLink`; line 165 names `resources/read` as the serve spec's; line 137 cites `tests/mcp/test_wire.py::test_terminal_image_is_the_shown_file`, absent from `tests/`.
9. [A trusted subsystem names the members of a room](../2026-11-25-a-trusted-subsystem-names-the-members-of-a-room-and-the-authority-says-attested/spec.md), 158 lines: line 70 passes the authority to "every nested router call, resource read, and `call_cli`"; there is no resource read. Lines 14, 33, 65, 112 and 113 mention the serve spec and HTTP endpoints only and are still true.
10. [A bytes row renders a placeholder](../2026-11-25-a-bytes-row-renders-a-placeholder-and-leaves-the-payload-only-when-asked/spec.md), 175 lines: line 125 places "resource links, their budgets" in the wire form of a bytes row. Line 64 is still true.
11. [vfs serve and router_from_url start a server from one command](../2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/spec.md), 198 lines: lines 127 and 161 name "resource reads" and `resources/read` among what `serve()` does; lines 141 and 143 cite `test_serve_http_flags_key_files_and_python_m_delegation` and `test_sh_one_shot_repl_and_rebuild`, absent from `tests/test_cli.py`.

Two further specs mention resources and are still true: [a connected MCP server is a directory of tools, resources and prompts](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md) and [a mounted server is called with the credential the host resolves](../2026-11-25-a-mounted-server-is-called-with-the-credential-the-host-resolves-for-the-caller/spec.md). Both describe a remote server's resources, read by vfs as a client, which no removal touched.

Outside `spec.md` files, the studies, probes, reviews and backlog records under `agents/` that mention resources, links or `uri.py` are dated records of what was true or planned on their date. They are listed here as a group and not as work.

## Specs that describe the old meaning of `step.paths`

A second kind of stale line, found by [the review of the three waves](../2026-12-11-pull-request-130-is-read-from-three-angles-and-each-finding-is-checked/reviews/2026-12-11-review-of-the-three-waves-and-the-review-fixes.md), finding W2. In these specs `Step.paths` is every path a step acts on, and the caller's `paths` argument is kept on the step as `targets` on the batched path verbs and as `roots` on the scope verbs. The code at `abae2499` names them the other way: `Step.reach` is every path the step acts on, `touches()` and the policy refusal read `reach` (`src/vfs/steps.py:270`, `src/vfs/judging.py:104-105`), and `paths` is the caller's own argument on twelve step classes, `None` on a single-path form and absent on the other classes. No field is named `targets` or `roots`. A reader who writes a policy from these specs guards a folder through `step.paths` and misses a trash address's original path and a destination, which are in `reach` only (EXECUTED: probe `w02` of that review). A line number is at `abae2499`.

1. [A policy judges each step](../2026-11-22-a-policy-judges-each-step/spec.md), 689 lines. The three lines the review names, and the decision they follow.
   - Lines 446 and 448 (the policy refusal's path and data): `step.paths[0]` and `len(step.paths)`; the code reads `step.reach`.
   - Line 559 (tests): `len(step.paths) == 10_000` on a 10,000-entry write step; a `WriteStep` has no `paths` field, and the count is of `step.reach`.
   - Decision 2 (lines 130, 137, 143 to 152): the heading, the attribute table and the per-verb table define `paths` as every path the step acts on; that tuple is `reach`.
   - Lines 160, 161 and 165 (`touches` and the graph walk): `self.paths` and `paths` for what is `self.reach`.
   - Lines 181, 191 and 192 (`steps.build` and its conversion table): map the parameter row `"paths"` to the fields `targets` and `roots`; the field is `paths` on all twelve classes.
   - Line 198 (cost): the two tuples of a 10,000-entry write are named `entries` and `paths`; they are `entries` and `reach`.
   - Lines 555, 556 and 627 (tests and scope): `paths` as a base field of `Step`, and `targets` and `roots` as fields.
2. [A job is interrupted and resumed](../2026-11-22-a-job-is-interrupted-and-resumed/spec.md), 1,214 lines: line 902 takes an interrupt's paths from `step.paths`; every path the step names is `step.reach`.
3. [Each verb has one step class](../2026-12-06-each-verb-has-one-step-class-and-the-parameter-table-is-built-from-them/spec.md), 263 lines: lines 122, 125, 217, 238, 255 (choice 1) and 263 rename the eleven `paths` parameters to `targets` and `roots` so that `Step.paths` stays free for the policy spec's tuple; the tuple was renamed to `reach` instead and the parameters keep their name. Line 205 cites `test_paths_parameters_are_renamed_off_step_paths`, replaced in `tests/test_steps.py` by `test_the_paths_parameter_keeps_its_name_on_the_step`.

The published pages already say which name holds what: `documentation/reference/python-api/steps.md`, `documentation/reference/python-api/policies.md`, `documentation/reference/planned-api/policies-and-steps.md`, `documentation/how-to/interrupt-a-job-and-ask-a-person.md` and the `Step` docstring each state that a policy decides on `touches()` or `reach` and never on `paths`. These three specs are fixed by the same choice as the eleven above, choice 1 under Choices to confirm.

## Decisions

1. Each stale line is listed with what is no longer true, as above. The choice of how to fix them is left open below.
2. A test name absent from `tests/` is reported as absent, not as removed: some were renamed or never built, and the git history alone settles which.
3. Lines that describe decoding a foreign `resource` or `resource_link` block, and the two client-side specs, are left as they are, because the code still does what they say.

## Tests

None. The work edits Markdown under `agents/`. Its check is `uv run --no-sync pytest tests/lint -p no:cov -n 2`, which holds the shape of documents under `agents/`, and a grep for `uri.py`, `read_bounded`, `LINK_BUDGET`, `ResourceLink` emission and `resources/read` over the edited specs that finds only lines marked superseded or true of their date.

## Scope

In: the eleven `spec.md` files listed under The stale lines, and the three listed under Specs that describe the old meaning of `step.paths`.

Out: the code, which already serves no resources; the two client-side specs; the dated studies, probes, reviews and backlog records; `documentation/`, whose MCP page already says both endpoints serve tools only and never MCP resources (`documentation/how-to/expose-over-mcp.md:77`); no other page under `documentation/` names `resources/read`, `ResourceLink` or `vfs://` (EXECUTED: `grep -rln`).

## Not checked

- Whether each absent test name was renamed, folded into another test, or never built; only its absence from `tests/` at `7d3fccfa` was checked.
- Line numbers move when pull request 130 merges into `dev`; they are recounted before the edit.

## Choices to confirm

1. How each stale spec is fixed. Options: (a) rewrite each stale line to what the code does; (b) leave each spec's body as written and add one paragraph under its first paragraph that marks it superseded on resources, links and the URI codec, with a pointer to commit `b48ffefd` and to this spec; (c) rewrite the two specs whose subject is the removed feature (the serve spec's decisions 10 and 11, and the media-and-links spec) and mark the other nine. Side taken: (b), because it is additive, keeps the record of what was planned, and is the cheaper to reverse; (c) is the better end state if the specs are to be read as current design.
2. Whether the media-and-links spec's title changes. Options: keep the title and mark the spec, or retitle it to the media half that was built. Side taken: keep the title, since a work directory's name is cited by other specs.

## One line

Eleven specs under `agents/` still describe MCP resources, resource links, a `vfs://` codec and test names that `tests/` does not hold; each stale line is listed, and the specs are marked superseded on those points unless a ruling asks for a rewrite; three specs that still read `step.paths` as every path a step acts on, which is now `step.reach`, are listed beside them.
