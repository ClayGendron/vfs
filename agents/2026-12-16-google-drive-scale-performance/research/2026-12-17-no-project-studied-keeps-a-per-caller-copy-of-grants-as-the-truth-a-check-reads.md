# No project studied keeps a per-caller copy of grants as the truth a check reads; they store a grant once, check from the object's side, list from the grant's roots, and cache by revision

This memo answers a question asked on 2026-12-17: what do open-source projects do where vfs must choose how a statement learns what its caller may see? It was written the same day, on the branch `perf/arch-1-grant-materialization`, while the redesign of the stored-grants change was being measured in spikes. Five studies ran in parallel, each inside a 75-minute box, and read 23 projects' source at the commits listed in [the clone record](studies/2026-12-17-where-a-callers-grants-live-at-read-time/clones.txt); nothing was built or run, and no code was copied. The studies are in [the studies folder](studies/2026-12-17-where-a-callers-grants-live-at-read-time/). The spec that uses this memo is [the redesign's](../specs/grants-read-through-the-closure.md). A memo decides nothing; a spec decides.

Every claim carries a label. READ means the claim was read in a file a study cites by path and line at its recorded commit; the study is named. EXECUTED means a command ran and the claim reports its output. INFERRED means reasoning from the two. A citation checked again against the clone when this memo was written is marked "checked".

## The answer in one paragraph

Across relationship stores, source-code hosts, file-sharing products, SQL applications and search engines, a grant is stored once, for the principal it was given to, and a group change writes one row. The projects that also keep a per-user table treat it as a cache for listing that may lag, and the largest of them stopped reading it for the single-object check in October 2026. A check is driven from the object's ancestors and tested against the caller's principals, so its cost follows the depth of the tree and not the caller's groups. A listing is driven from the roots the caller's grants name, read as subtree ranges with no per-row check. Caches are keyed by a revision, so a rights change invalidates nothing. Ranked search under a filter counts the visible set first and ranks exactly when it is small. Nothing read contradicts reading grants where they are; the warnings are about how the statement is written.

## Sources

- [Study 1](studies/2026-12-17-where-a-callers-grants-live-at-read-time/01-relationship-stores.md): SpiceDB, OpenFGA, Ory Keto (Apache-2.0), Permify (AGPL-3.0).
- [Study 2](studies/2026-12-17-where-a-callers-grants-live-at-read-time/02-per-user-materialization.md): GitLab (MIT outside `ee/`), Gitea (MIT), the Sourcegraph public snapshot of August 2024 (source-available).
- [Study 3](studies/2026-12-17-where-a-callers-grants-live-at-read-time/03-file-sharing-products.md): Nextcloud server (AGPL-3.0), the Alfresco community repository (LGPL-3.0), ownCloud oCIS with its vendored reva (Apache-2.0). Seafile was skipped for time.
- [Study 4](studies/2026-12-17-where-a-callers-grants-live-at-read-time/04-row-filters-through-membership.md): PostgreSQL (PostgreSQL licence), Supabase's documentation (Apache-2.0), Discourse (GPL-2.0-or-later), django-guardian (BSD-2-Clause), Hasura (Apache-2.0 and MIT).
- [Study 5](studies/2026-12-17-where-a-callers-grants-live-at-read-time/05-ranked-search-under-a-filter.md): pgvector (PostgreSQL licence), OpenSearch k-NN and security, Lucene, Qdrant (Apache-2.0), Weaviate (BSD-3-Clause outside `wl/`, which was not read), Elasticsearch (the files read are Elastic License 2.0). Vespa was skipped for time.
- vfs at `8ec2fb58`: `src/vfs/storage/backends/database/search.py`, `dialects.py`.
- Every clone is a shallow clone of its default branch, so no study read a project's change history beyond changelog files, code comments and, for GitLab, commit messages.

## 1. A grant is stored once, and a per-user table is a cache for lists

- READ (study 1): SpiceDB, OpenFGA, Keto and Permify each store a grant, a membership and a parent link as one row of one tuple table, indexed by object and by subject. Nested groups and folder parents are walked at read time under a depth limit: 50 in SpiceDB (`docs/spicedb.md:609`, checked), 25 in OpenFGA (`pkg/server/config/config.go:28`, checked), 5 in Keto, 100 in Permify. None keeps a per-user copy.
- READ (study 2): GitLab's `Authz::UserProjectGrants` answers "may this user see this project" from the membership rows, walking the project's ancestor groups and probing a membership index once per ancestor (`app/models/authz/user_project_grants.rb`, checked for the class and its purpose). Its per-user table `project_authorizations` remains for lists, search and bulk lookups, which may lag a change.
- READ (study 2): the writer of that table is in its third generation: events written by triggers in the change's own transaction into a partitioned queue, workers that lease with `SKIP LOCKED`, debouncing, a limit of four leases a group, advisory locks per user and per project, a sampling verifier for drift, and an hourly safety net. Code comments give the sizes it met: 47,000 projects for one user, 201,000 ids for one group move.
- READ (study 2): Gitea's `access` table is rewritten inside the request, and its lists already join team membership at read time. Sourcegraph's per-user table mirrors permissions whose truth is on a remote code host.
- READ (study 3): Nextcloud's per-user mount table is updated inline for 3 seconds after a group change (`update_cutoff_time`, checked), and the remaining members are flagged for recomputation at their next session. A 2025 migration emptied the table. Alfresco stamps an ACL id on every node; a change of inheritance walks the descendants for 10 seconds, marks the rest pending, and a job at midnight finishes them, and until then they are judged by the old ACL.

## 2. A check is driven from the object's ancestors

- READ (study 2): GitLab's comment on its check says the per-ancestor probe keeps the cost independent of how many memberships the user holds elsewhere.
- READ (study 3): oCIS walks the grants on the node and looks each up in a hash of the caller's groups, and its comment says this is for users in hundreds or thousands of groups (`reva/v2/pkg/storage/utils/decomposedfs/node/node.go`).
- READ (study 4): django-guardian added a grants index led by the object late, because every existing index was led by the principal.

## 3. A listing is driven from the roots the grants name

- READ (study 3): Nextcloud runs a search as one statement whose permission clause is an `OR` with one disjunct per mount, each a storage and a path prefix. The caller's group ids are bound, in chunks of 1,000, only into the query over the share table, never into a query over files. oCIS queries its index once per reachable root with at most 20 workers and merges.
- READ (study 1): SpiceDB rewrote its "list every resource a subject may see" twice and caps a request at 1,000 resources; OpenFGA caps at 1,000 results or 3 seconds. Both walk one hop per folder and per group.

## 4. How the statement is written on PostgreSQL

- READ (study 4): a subquery in a row-level-security policy is never pulled up into a semi-join, so the planner cannot start from the caller's grants; and an operator that is not leakproof (`LIKE`, a regular expression) cannot use an index ahead of a policy.
- READ (study 4): Supabase's guidance is to compute the caller's side once per statement, as an uncorrelated set or a wrapped function that runs as an initplan (`row-level-security.mdx:607`, checked), to index the compared column, and it names about 1,000 items as the size past which another approach may be needed. PostgreSQL hashes an uncorrelated `IN` only when the set fits `hash_mem` and rescans it for each row otherwise.
- READ (study 4): Discourse resolves a short list of category ids per request and binds it; none of the applications read has nested groups, a path hierarchy or a caller with 10,000 grants.

## 5. A cache keyed by revision is never invalidated

- READ (study 1): SpiceDB and Permify put the snapshot revision in every cache key. OpenFGA invalidates from its changelog instead, and its documentation lists two stale-read races it accepts.
- READ (study 5): Elasticsearch keys its per-segment set of visible documents by the role query, so a rights change is a new key and old entries age out.

## 6. Ranked search counts the visible set first

- READ (study 5): Lucene, Elasticsearch, OpenSearch, Qdrant and Weaviate each turn the filter into a set, count it, rank exactly below a threshold, walk the graph capped by the count above it, and rerun exactly when the walk comes back short.
- READ (study 5): pgvector does not see the filter. The predicate runs on each row the index hands up, the cost estimate ignores it, and the iterative scan stops at `hnsw.max_scan_tuples` and returns fewer rows than asked without an error (`README.md:892`, checked).
- READ (`search.py`, the docstring of `_vector_leg`): vfs reads by the index only for a caller with no visibility clause; under a partial view each statement computes the distance only on rows a clause admits, which is an exact ranking of what the caller sees. The short answer does not arise for a partial caller today.

## 7. What this says about the three designs

All INFERRED.

- **The bound list** is what the SQL applications ship, for lists of tens of ids. No project read binds 10,000.
- **The per-caller copy** exists in three products, each for a reason vfs does not have (a truth held elsewhere) or with a record of lag, queues and redesign. Its cheapest form, GitLab's, costs a transactional queue, leases and a verifier.
- **Grants read where they are** is what every relationship store does and what GitLab moved its check to. Two shapes recur and fit vfs's path prefixes: the check probes the entry's ancestor prefixes (about 6, at most about 15) against the caller's principals, which suggests measuring a grants index led by the prefix; the listing collapses the caller's prefixes to roots and reads ranges, which counts each entry once and gives the roads as the roots' ancestors. The weak case is 10,000 grants that do not collapse.
- **A cache keyed by revision**, read in the statement's snapshot, would hold what is resolved per caller (the principals, perhaps the collapsed roots) with no stale window and no sweep. vfs already stamps principals with revisions.
- **A label on the row** (an ACL id, or principal tokens on the document) moves the cost to the write side and to a hierarchy change; Alfresco's record is a midnight job.
- **Ranked search**: path-ordered chunk ordinals, which the third change of this stack builds, would make a prefix grant one range of ordinals, the form the search engines' counted sets take.

## What this memo does not settle

- Whether a grants index led by the prefix beats the existing one led by the principal for the check: the redesign's spikes measure both at 1 to 200 groups.
- Whether an uncorrelated set of 10,000 grant prefixes stays hashed within `hash_mem`, and what the plan is when it does not: an `EXPLAIN (ANALYZE, BUFFERS)` at 1,000 and 10,000 grants under default memory settings.
- What a listing costs when 10,000 grants do not collapse: the same spikes, with single-file grants.
- Whether a counted visible set with an exact path below a threshold serves vfs's vector leg in fewer statements than one per clause: an experiment at 1,000,000 and 10,000,000 chunks for callers who see 0.1% to 100%, which belongs to the search work, not to this change.
- The change history behind each record: the clones are shallow, and GitLab's is the only history read, through commit messages.

## One line

Store the grant once, check from the file's ancestors, list from the grant's roots, cache by revision, and keep any per-caller table out of the path that decides access.
