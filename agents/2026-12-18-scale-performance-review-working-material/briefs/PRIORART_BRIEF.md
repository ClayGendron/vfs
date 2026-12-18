# Brief: prior art for where a caller's grants live at read time — five studies of open-source code

Asked by the repository owner on 2026-12-17: "Can you do a prior art study with open source code on this too? Have
opus agents research this." You are one of five researchers. Each studies one family of open-source projects and
writes one self-contained study. You read source code at a named commit and report what it does; you build nothing
and run nothing.

## The question the studies serve

vfs (`/home/user/vfs`, read-only; read its `AGENTS.md` and `README.md` first, ten minutes) is governed data access
for AI agents: one namespace of files in a SQL database (Postgres in production, SQLite locally), every verb call
(`stat`, `read`, `ls`, `glob`, `grep`, ranked `search`, `traverse`) judged against row-level grants before anything
is returned. The facts that matter here:

- A grant is a row `(principal_id, path_prefix, level)`: a user or a group may read (or write) a path and everything
  under it. Groups nest; a closure table lists every group above each principal. A file row also carries an
  "everyone" level and an owner. There is no deny; holes come only from postures on directories.
- The reference deployment: 10,000,000 files, about 1,000,000 directories of mean depth 6, 1,000 people and their
  agents, 150,000 verb calls a day of which three in four are reads, lists, globs and greps; a rights change is a
  person's act a few times a day; 1,000,000 file writes a night. Most callers hold a handful of grants in a handful
  of groups; some hold 10,000 grants. The database may be across a network, so round trips and bytes count.
- Three designs are on the table for how a statement learns what the caller may see:
  1. **Bound list.** The application resolves the caller's grants, caches them, and binds the whole list into each
     statement (today's base: a caller with 10,000 grants sends 660 KB per `grep`).
  2. **Per-caller copy.** A background writer copies each heavy caller's merged grants into per-caller rows keyed
     by a stamp; statements join those rows. Built and reviewed: correct, but one grant to a group rewrites every
     member's copy (100 members of 1,000 grants each: 600,000 rows, 286 MB of WAL), and three of its plans flipped
     with the planner's statistics.
  3. **Grants read where they are.** Statements join the grants table directly through the group closure at read
     time. A group grant writes one row; nothing to rewrite, queue or sweep. This is the direction approved, now
     being measured in spikes. Its known risk: a caller in many groups pays a seek per group per row, and an entry
     under several overlapping grants must be counted once.
- The sub-questions a design must answer: (a) filter direction: given candidate rows, which may the caller see, at
  a bounded cost per row; (b) enumerate direction: list or count everything the caller may see under a path,
  driven from the grants; (c) "roads": a directory on the way to a granted path is listable; (d) how the caller's
  principals reach the statement (joined in SQL or bound as ids); (e) what is cached in the application and how a
  rights change invalidates it, with no stale window if possible; (f) what a rights change costs, above all a
  change to a large group; (g) how ranked and vector search stay bounded under a per-caller filter.

What is wanted from prior art is not a survey of features. It is **mechanism and experience**: the schema, the
indexes, the statement shapes, what is precomputed and when it is rewritten, what a group change fans out to, how
staleness is bounded, and what the project's own documents, comments and change history say went wrong or was
redesigned. A finding of the form "project X does Y, at file F, and its docs or history say Z about the cost" is
worth ten of "project X supports groups".

## The five studies

| Study | File to write | Family | Clone these (each is yours alone) |
|---|---|---|---|
| 1 | `01-relationship-stores.md` | Zanzibar-style stores: grants stored once, checked and listed at read time | `authzed/spicedb`, `openfga/openfga`, `ory/keto`, `Permify/permify` (GitHub) |
| 2 | `02-per-user-materialization.md` | Products that precompute a per-user access table | `gitlab-org/gitlab` (gitlab.com; sparse), `go-gitea/gitea`, `sourcegraph/sourcegraph-public-snapshot` (GitHub) |
| 3 | `03-file-sharing-products.md` | File and document stores with a folder hierarchy and shares | `nextcloud/server`, `Alfresco/alfresco-community-repo`, `owncloud/ocis`, `haiwen/seahub` with `haiwen/seafile-server` if time (GitHub) |
| 4 | `04-row-filters-through-membership.md` | Row filtering in SQL through group membership, and what planners do with it | `postgres/postgres` (row-level security: `src/backend/rewrite/rowsecurity.c`, the planner's security quals and leakproof rules, `doc/src/sgml/ddl.sgml`), `supabase/supabase` (sparse: its RLS performance guidance under `apps/docs`), `discourse/discourse`, `django-guardian/django-guardian`, `hasura/graphql-engine` if time |
| 5 | `05-ranked-search-under-a-filter.md` | Ranked and vector search under a per-caller filter | `pgvector/pgvector` (0.8 iterative scans and its filtering guidance), `opensearch-project/security` and `opensearch-project/k-NN`, `apache/lucene` (filtered KNN), `qdrant/qdrant`, `weaviate/weaviate`, `vespa-engine/vespa` if time, `elastic/elasticsearch` (document-level security with kNN; sparse) |

Questions each study answers for its family, in addition to (a) to (g) above where they apply:

- **Study 1.** How is "may subject S see object O" answered against a SQL datastore, and how is "list every object
  S may see" answered (SpiceDB `LookupResources`, OpenFGA `ListObjects`, Keto expand)? Are nested groups walked at
  read time or flattened ahead (and what does each project say about a Leopard-style index or a materialized
  view of permissions)? How is a folder hierarchy (a document inherits from its parent folder) expressed, and what
  does a check under a deep hierarchy cost in datastore reads? What is cached, with what consistency model, and
  what bounds a stale answer? What limits and warnings do the projects publish (depth, fan-out, list sizes)?
- **Study 2.** What exactly is in the per-user table, what triggers a rewrite, what does a change to a large
  group fan out to, how is it queued, deduplicated and bounded, and what happens to reads while it is behind?
  What do the projects' own docs, issues referenced in code, comments and commit history say about the cost,
  the incidents and the redesigns (for example GitLab's move from recalculating to diffing, its "authorizations
  refresh" workers and their lease; Gitea's `access` table recalculation; Sourcegraph's permission syncing and
  its `user_repo_permissions` table)? Would they choose it again, as far as the record shows?
- **Study 3.** How does a share to a user and to a group reach a file-listing query: joined at read time, copied
  per recipient, or stamped on the file or folder row (an ACL id that children inherit)? What happens when a
  folder's permission changes with a million descendants (Alfresco's shared and defining ACLs and its
  asynchronous ACL propagation; Nextcloud's `oc_share` rows, group shares and per-user sub-shares, and how its
  file cache and mounts answer "what can this user see"; oCIS's spaces and grants)? How do they list "shared
  with me" and how do they search under shares?
- **Study 4.** When a row filter is `EXISTS (SELECT 1 FROM grants JOIN membership ...)` or `id IN (SELECT ...)`,
  what does the Postgres planner do with it and what are the documented ways it goes wrong (security barriers,
  leakproof functions keeping quals from being pushed down, initplans against per-row subplans, hashed subplans,
  generic plans, the advice to wrap a function call in a scalar subquery, to index the membership column, to
  put the caller's side first)? What statement shapes do applications that filter by group membership at read
  time actually ship (Discourse's secure categories, django-guardian's `get_objects_for_user`, Hasura's compiled
  permissions), and what do their docs or history say about callers in many groups?
- **Study 5.** How does each engine keep an approximate-nearest-neighbour or lexical top-k search bounded when a
  per-caller filter admits a tiny or a huge share of the corpus (pre-filter, post-filter with over-fetch,
  iterative scan, filter-aware graph traversal such as ACORN or Qdrant's filterable HNSW, per-tenant
  partitions)? How does the caller's access list reach the search (terms on the document, a bitset, a join), and
  what does a search cost in filter evaluations? What does pgvector 0.8 itself recommend for a filtered query
  with a join to an access table, and what are its stated limits?

## How to work

- **Time box: 75 minutes.** State it in your opening paragraph, and where it ran out, what was skipped. A blocked
  step (a clone refused, a repository gone private, a file not found) is skipped and named, never forced.
- **Clones.** Clone each repository as a sibling of the vfs checkout: `/home/user/<repo-name>`. Use a shallow
  clone of the default branch (`git clone --depth 1 <url> /home/user/<name>`); for a very large repository
  (GitLab, Elasticsearch, Supabase, Vespa) use `--depth 1 --filter=blob:none --sparse` and
  `git sparse-checkout set <the directories you need>`, and keep any clone under about 2 GB. One clone at a time.
  The network allows github.com and gitlab.com; other hosts are refused, so read documentation from the
  repositories themselves, not from project web sites. Record for each clone the default branch (`git remote
  show origin` or `origin/HEAD`), the commit and its date.
- **Licence, immediately after cloning.** Read the licence file(s) and record the licence in your study. A
  copyleft or source-available licence is fine to study. If a clone carries no licence or the terms are unclear,
  delete the clone, say so, and study that project only through what its public repository documents permit.
- **Read-only, and never copied.** Never modify a clone. Never copy code from one, whatever its licence: describe
  in your own words, and cite `path:line` at the commit. A short identifier (a table name, a function name, a
  setting) may be quoted; a block of code may not.
- **A quiet machine.** Another engineer is measuring on this machine. Do not build, compile, install, run tests,
  start a database or a container, or run anything from a clone. `git`, `grep`, `rg`, `ls`, `sed -n` and reading
  are the whole toolset; prefix clones with `nice -n 19`. Every shell command gets a timeout of about twice your
  estimate.
- **Label every claim.** READ: read in a file cited by path and line at the recorded commit. EXECUTED: a command
  ran here and the claim reports its output (a count from `grep`, a `git log` line). INFERRED: your reasoning from
  the two. Knowledge from memory that you could not find in a file is labelled INFERRED and says "from memory,
  not found in the clone". Keep synthesis apart from evidence.
- **Where to write.** Only `/tmp/claude-0/s/369549116152/scratchpad/agents/priorart/`: your study file as named in
  the table, and `NN-clones.txt` (one line per clone: name, URL, default branch, commit, commit date, licence).
  Write nothing into `/home/user/vfs` or any worktree. Do not commit anything anywhere. Do not start subagents.

## The study file

Markdown, one line per paragraph (no hard wraps inside a paragraph), objective and impersonal: no person's name,
no "I", "we" or "you", no mention of an agent, a researcher's process or a developer. Shape:

1. A title that states the finding, not the topic.
2. An opening paragraph: the question asked and when, what was studied (projects, commits, licences) and in how
   much time, and what was skipped.
3. `## Sources`: each clone by name, URL, default branch, commit, date and licence.
4. `## The answer in one paragraph`.
5. One numbered section per project: what is stored (tables or indexes, with their keys), what is precomputed and
   when it is rewritten, the statement or algorithm for the filter direction and for the enumerate direction, how
   groups and hierarchy are handled, what is cached and how it is invalidated, what a large group change costs,
   and what the project's own record says about cost, incidents and redesigns. Every claim labelled and cited.
6. `## What this says about the three designs`: for each of bound list, per-caller copy, and grants read where
   they are, what this family's code and record support or warn against, and any fourth design the family uses
   that vfs has not considered (say exactly what it would mean for vfs's tables). Labelled INFERRED.
7. `## What this study does not settle`: each item names the experiment or reading that would settle it.
8. `## One line`.

Aim for 1,500 to 3,000 words. Depth on two or three projects beats a thin pass over five.

## Report back (your final message)

Ten to fifteen sentences for the session lead: the three findings that most bear on vfs's choice, each with its
project and citation; any fourth design found; anything that contradicts the approved direction (grants read
where they are); what was skipped; and the path of your study file.
