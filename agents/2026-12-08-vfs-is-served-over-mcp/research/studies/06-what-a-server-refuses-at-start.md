# What a server refuses at start

The question: when a data server is configured so that anyone can reach or change its data, does it refuse to start, warn, or let its own access rules decide each request? It settles whether `serve` keeps `allow_open`, a start-time inspection that refuses to serve a tree everyone can write. Read in clones, by path and line: Redis, Jupyter Server, PostgREST, Datasette, and the MCP specification, SDKs, Inspector and reference filesystem server. Read from `raw.githubusercontent.com` on 2026-12-08, by repository path: Elasticsearch 8.17 docs, PostgreSQL, CouchDB, moby, docker/cli, MinIO, etcd, Hasura, Samba, Grafana, GitHub docs, Supabase splinter. The vendor sites (AWS, Google, Azure, Firebase, antirez.com) were refused by the network; facts from them come from a web search tool's summary of the named page and are marked "READ, search". Nothing was executed, so no claim is EXECUTED.

## The answer

No system read inspects the data's own permissions at start. The guards that exist are keyed on the server's own configuration: is authentication missing, and is the listener reachable from another host. They take three forms: a degraded default (loopback bind, a generated secret, a 401), a refusal when a required credential is absent, and a warning. Where the hazard was a permissive default in the data's permissions, as it is in vfs, the field first tried warnings and audits, saw them fail, and then changed the default for new objects. `allow_open` as drafted has no precedent, is incomplete, and under the true vfs default would fire on every fresh mount. The lean (no special rule) matches the field only where the anonymous caller starts with nothing. In vfs it starts with everything.

## 1. The corrected fact about vfs

A fresh mount is open. "A fresh mount starts at `read_write`, unless `add_mount` set another" (READ: `src/vfs/base.py:2063-2064`). "A new file system gives everyone `read_write`", and a mount added with no posture is open "even under a closed root" (READ: `documentation/reference/access-levels.md:16, 101`). A call with no authority "holds only what everyone holds" (READ: same file, line 106). So with `allow_anonymous=True` and a host that never set a posture, a request with no credentials can write and delete everything. The posture is a permissive default, not a permissive choice.

## 2. The classification

Class: (a) refuses at start, (b) warns at start, (c) degraded default, (d) nothing special, the access rules decide. Key: A is missing authentication, N is network exposure, D is what the data permits. All rows READ at the cited place unless marked.

| System | Class | Trigger | Key | Source |
|---|---|---|---|---|
| Redis protected mode | c, b | Default user has no password and the peer is not loopback: the connection is refused with an explanation. One warning line at start says who is admitted | A and N | `src/networking.c:1707-1741`, `src/server.c:7755-7783`, `redis.conf:88, 105-112` |
| Redis cluster bus | a | Cluster node whose bus is not authenticated, unless waived | A | `redis.conf:1848-1857` |
| Elasticsearch bootstrap checks | a; b in development mode | Transport bound to a non-loopback address. The checks read node and system settings | N | `docs/reference/setup/bootstrap-checks.asciidoc:12-37` (8.17) |
| Elasticsearch 8.0 | c | First start generates certificates and a password | A | `docs/reference/security/configuring-stack-security.asciidoc:4-11` |
| Jupyter Server | c, b, a | A token is generated when none is set. Warnings when authentication is off or the bind is all addresses. Exit when a password is required and absent, and when run as root | A, N | `auth/identity.py:210-223, 557-579, 752-758`, `serverapp.py:1370-1400, 3136-3144` |
| CouchDB 3 | a | No admin user defined: prints an error and exits | A | `src/docs/src/whatsnew/3.0.rst:69-71` |
| MongoDB 3.6 | c | Binds localhost by default | N | READ, search |
| Docker daemon | b | TCP listener without client-certificate verification: warnings, and a 15-second sleep when not loopback | A and N | moby `daemon/command/daemon.go:1000-1035` |
| etcd | b | A log line per insecure client listener, at info level | A | `server/embed/serve.go:219-223` |
| MinIO | b | Root credentials equal the shipped defaults | A | `cmd/server-main.go:997-1001` |
| PostgreSQL | c, b | Listens on localhost. `initdb` warns when `trust` was chosen by default | N, A | `postgresql.conf.sample:62`, `src/bin/initdb/initdb.c:209-213, 2584, 3527-3533` |
| PostgREST | d | No credentials runs as `db-anon-role`. Unset, the answer is 401. Binds all IPv4 addresses by default | none | `docs/references/configuration.rst:287-302, 932-938`, `Error.hs:639-662` |
| Hasura | d | No credentials runs as the unauthorized role, where one is named | none | `docs/docs/auth/authentication/unauthenticated-access.mdx:21-38` |
| Datasette | d, c | Anonymous may view by default. Writes are denied by default. Binds 127.0.0.1 | none | `docs/authentication.rst:99-101`, `default_permissions/defaults.py:18-66`, `cli.py:368-373` |
| Samba | d | A guest is the guest account. `guest ok` defaults to no | none | `docs-xml/smbdotconf/security/guestok.xml` |
| Grafana | d | Anonymous is off by default and holds the Viewer role when on | none | `conf/defaults.ini:901-909` |
| S3 Block Public Access, GCS public access prevention, Azure `allowBlobPublicAccess` | an override at request time | An account-level switch makes public grants ineffective. The grants stay stored | D, overridden, not inspected | READ, search |
| Firebase | a prompt when the database is made | Locked mode or test mode. Test mode is open for 30 days | D, at the change | READ, search |
| Supabase | d, plus an audit | A lint lists tables the `anon` role can select with no row security | D, on demand | splinter `lints/0013_rls_disabled_in_public.sql:1-40` |
| GitHub | a prompt at the change | Changing visibility sits under "Danger Zone" | D, at the change | `content/.../setting-repository-visibility.md:125-129` |
| MCP specification 2026-07-28 | advice | Validate `Origin` (MUST), bind localhost when local (SHOULD), authenticate (SHOULD) | N, A | `docs/specification/2026-07-28/basic/transports/streamable-http.mdx:56-65` |
| MCP Python SDK | c | Host defaults to 127.0.0.1. Host and origin checks switch on for a loopback host | N | `src/mcp/server/lowlevel/server.py:744, 752-758` |
| MCP TypeScript SDK | c, b | The same, and a warning on `0.0.0.0` with no allowed hosts | N | `packages/middleware/express/src/express.ts:80-101` |
| MCP Inspector | a, b, c | Refuses an all-interfaces bind without an override. Generates a token. Warns on a non-loopback bind. Prints the auth state | N, A | `clients/web/server/resolve-bind-host.ts:68-97`, `web-server-config.ts:245-261, 295-307` |
| MCP filesystem server | a | HTTP with no allowed directory | configuration | `src/filesystem/index.ts:208-240` |

No row has class (a) with key D.

## 3. What led to each guard, and whether it worked

- **Redis.** Protected mode arrived in 3.2 because instances were run "unsecure because no firewalling was used" (READ: `00-RELEASENOTES` on branch 3.2, lines 2111-2114). It followed a published attack that wrote an SSH key through an open instance in November 2015 (READ, search: antirez.com/news/96). It worked: 2,426 of 8,786 instances on Shodan answered with the denial, and 3 of 2,429 instances on 3.2 were reachable (READ, search: a slide deck by the author; secondary).
- **Elasticsearch.** The checks became refusals because the earlier warnings were missed: "users sometimes miss these log messages" (READ: `bootstrap-checks.asciidoc:4-10`). Exposed clusters were wiped for ransom in January 2017; one count was 2,515 servers in three days (READ, search: a researcher's count quoted by Loggly). 8.0 turned security on at first start (READ: `configuring-stack-security.asciidoc:4-11`; the version, READ, search).
- **MongoDB.** About 26,000 to 33,000 open databases were ransomed from December 2016, by differing counts (READ, search: ITPro, Duo, SecurityWeek). 3.6 changed the bind default to localhost (READ, search).
- **CouchDB.** Instances in "Admin Party", where every caller is an admin until one is defined, were vandalised in 2017 (READ, search: the project's notice). 3.0 refuses to start without an admin and creates databases admin-only (READ: `3.0.rst:69-71`; READ, search for the second).
- **Docker.** The warning and the sleep carry a notice that the case will become "a hard failure" (READ: `daemon.go:1005`). The removal was targeted at v27, then v28 (READ: docker/cli `docs/deprecated.md` at v26.0.2 line 53 and v28.0.0 lines 61, 249-261). moby's default branch still warns and sleeps (READ: `daemon.go:1000-1035`). A refusal that breaks running hosts has been hard to ship.
- **MCP.** The Python SDK did not enable its rebinding protection by default before 1.23.0 (READ, search: CVE-2025-66416). The Inspector's unauthenticated proxy allowed remote code execution (READ, search: CVE-2025-49596); its bind refusal and token are the response. A 2026 measurement found 3,233 of 7,973 live remote MCP servers serving tools with no authentication (READ, search: arXiv 2605.22333).

## 4. Systems with no guard, and what replaced the lack of one

- **Supabase** uses PostgREST's model: the `anon` key is public and row security is the control. New tables were granted to `anon` by default. A lint and emails to owners were added (READ: splinter lint 0013; READ, search: the 2025 security retrospective). Leaks continued: more than 170 generated applications were readable or writable without credentials (READ, search: CVE-2025-48757). In 2026 the default changed: new tables are no longer granted to `anon`, for new projects from 30 May and for all projects from 30 October, and existing tables keep their grants (READ: github.com/orgs/supabase/discussions/45329, fetched 2026-12-08).
- **Firebase** warns, emails and expires test mode. Scans still found 2,300 open databases with over 100 million records in 2018, and about 125 million records from over 900 sites in 2024 (READ, search: Appthority via SecurityWeek; The Register).
- **S3, GCS, Azure.** Bucket policies already decided each request. AWS added an account-level block in November 2018 so that an administrator could stop anyone in the account making a bucket public (READ, search: the AWS announcement). From April 2023 it is on for every new bucket (READ, search). Azure disallowed anonymous blob access by default on new accounts in 2023 (READ, search: the Azure Storage blog; the date of completion was not confirmed).
- **PostgreSQL** kept `PUBLIC` as an ordinary principal and changed one default: version 15 removed `PUBLIC`'s right to create in the `public` schema, for new databases only (READ: `release-15.sgml` on REL_15_STABLE, lines 26086-26104).
- **Datasette** kept default-allow for viewing, and added `--default-deny` in 1.0a23 (READ: `docs/changelog.rst:1015`). Writes were never allowed by default (READ: `docs/authentication.rst:101`).
- **PostgREST, Hasura, Samba, Grafana.** No regret was found. In each the anonymous principal holds nothing until the host names it or grants to it.

## 5. Guards that inspect the data's permissions

None does so at start. Three shapes exist elsewhere.

- **An override.** S3, GCS and Azure do not ask what the policies say. They overrule them on every request, so the guard is complete by construction.
- **An audit.** Supabase's lint is one catalog query over tables and privileges, run on demand and on a schedule (READ: lint 0013). Datasette serves `/-/allowed`, `/-/rules` and `/-/check`, which list what an actor may do and why (READ: `docs/authentication.rst:1238-1273`). An audit is a report, so being out of date is tolerable.
- **A prompt at the change.** Firebase and GitHub act when the permissive state is created, which is the only moment it is certainly intended or not.

A start-time inspection is none of these. It is paid on every start, and it is stale after the first `set_posture`, `grant` or `add_mount`, all of which a caller holding `read_write` can run after start (INFERRED from `base.py:2058-2074`).

## 6. The pattern, and its test

The guards that worked are keyed on two facts the server knows without reading its data: no credential is configured, and the listener is reachable from another host. They act as a default that degrades to safe, with a named switch to waive it. Where the hazard was a permissive default in the data, a warning or an audit did not hold, and the default was changed for new objects while existing objects kept their state.

Tests. Redis and Elasticsearch fit the first half. CouchDB 3 fits both: a refusal on a missing admin, and a changed default for new databases. Docker is the partial counterexample: the same key, but a warning that has not become a refusal in two major versions. Firebase and Supabase test the second half and fit: warnings and audits ran for years beside continued leaks, and Supabase then changed the default. Datasette is the counterexample to "the default must change": it kept an open default, but for reading only, in a tool whose purpose is publishing. No system contradicts the first half by inspecting data at start. PostgreSQL refusing a data directory with loose file modes is the nearest case, and it checks one file mode, not a policy (INFERRED: recalled, not read here).

## 7. vfs on the pattern

vfs already holds the two keyed guards: loopback by default (N) and a 401 without credentials (A), with `allow_anonymous` as the named switch, and a refusal to serve as the system actor (as the task states; not re-read in source). What it does not hold is a closed default. PostgREST's anonymous role, Hasura's and Samba's guest start with nothing. vfs's anonymous caller starts with `read_write` on any mount the host did not posture. That is the position of Supabase before 2026 and CouchDB before 3.0, with one difference: vfs needs two deliberate switches (`allow_anonymous=True` and a non-loopback bind) before a stranger arrives, where those needed none.

`allow_open` as drafted would add a refusal for that case. It would fire wrongly on a deliberately public wiki and on a shared scratch space, since both are postures a host chose. Under the true default it would also fire on every fresh mount on both transports, including stdio, where there is no anonymous caller at all and the only caller is the process the host started (INFERRED). A flag needed on every first run becomes ritual. It would also miss every posture set after start. Its absence risks exactly one case: anonymous admitted, posture never set.

## 8. What the field does instead

- **A startup statement of who is admitted.** Redis logs one of three sentences by password and bind (READ: `server.c:7755-7783`). Jupyter logs "All authentication is disabled" (READ: `identity.py:575-579`). The Inspector prints the auth state on every start, reasoning that a line shown only when something is wrong cannot confirm that nothing is (READ: `web-server-config.ts:295-299, 309-312`).
- **A warning on anonymous with a non-loopback bind.** The Inspector's exposure warning (READ: `web-server-config.ts:245-261`), the TypeScript SDK's (READ: `express.ts:93-101`), Jupyter's (READ: `identity.py:566-574`).
- **An audit the host runs.** Supabase's lint and Datasette's `/-/allowed`.
- **Admission that must be stated.** PostgREST admits no anonymous request until a role is named (READ: `configuration.rst:302`). CouchDB 3 does not start until an admin is defined. Both key on a missing statement, never on a permissive one.

## What this means for vfs

1. **Drop `allow_open` as drafted.** For: no system inspects data permissions at start (section 2), the check is stale after the first rights change (section 5), and under the true default it fires on every fresh mount (section 7). Against: none found.
2. **Do not treat the lean as settled by the field.** The systems that let the rules decide give the anonymous caller nothing by default (section 4). vfs gives it everything (section 1). The evidence supports "no special rule" only together with a default that is closed to the anonymous caller.
3. **Report the fresh-mount default as its own decision.** The durable fix in the field was a changed default for new objects, existing ones untouched (CouchDB 3, PostgreSQL 15, S3 2023, Supabase 2026). Whether a new mount should start closed, or closed to the anonymous caller only, changes kernel behaviour and belongs in a spec of its own, not in `serve`.
4. **Until then, tie the guard to the switch.** `allow_anonymous=True` is the one place the hazard is created. The precedent with the least cost is PostgREST's and CouchDB's: admission needs a statement. `serve` with `allow_anonymous=True` would refuse a mount whose posture the host never stated, and accept any stated posture, `read_write` included. This does not fire on a public wiki or over stdio. It is a mapping of those precedents onto vfs, not something another system does in this form (INFERRED). Whether a storage can tell a stated posture from the default without a new seam was not checked.
5. **Log who is admitted, on every start.** One line: the transport, the bind, whether anonymous callers are admitted. At warning level when anonymous is admitted, and a second warning when the bind is not loopback (section 8).
6. **Offer the audit.** A `vfs` command that lists what everyone holds on each mount, built on the existing `grants` verb, which already lists everyone as `*` (READ: `access-levels.md:69`).
7. **Residual risk, stated plainly.** With items 5 and 6 alone, a host that passes `allow_anonymous=True`, binds a routable address and never sets a posture serves a tree any stranger can erase, behind a warning. The field's record says some hosts miss warnings (sections 3 and 4). Item 4 or item 3 closes that case; items 5 and 6 only make it visible.
8. **What the documentation must say.** A new mount gives everyone `read_write`, and over HTTP "everyone" includes every token holder, and with `allow_anonymous=True` every request with no credentials. Set a posture before serving. A posture does not cross a mount. A storage that keeps no rights serves every row to every caller (READ: `src/vfs/mounts.py:429-431`). Over stdio the caller is whoever started the process.

## Not read or not checked

- antirez.com, aws.amazon.com, firebase.google.com, redis.io, the Azure, Google Cloud, MongoDB and Docker documentation sites, and the Elastic blog: refused by the network. Every "READ, search" fact is a search tool's summary of the named page, not the page.
- The Redis figures (2,426 of 8,786; 3 of 2,429) come from a secondary slide deck. Incident counts for MongoDB and Elasticsearch are single researchers' counts and differ by source. The 2017 open-bucket incidents behind S3 Block Public Access were not confirmed.
- NFS exports, the Elasticsearch and Hasura source code, MongoDB's own release notes, and Hasura's behaviour with no admin secret were not read.
- No MCP server beyond the Inspector and the reference filesystem server was checked for start-time refusals.
- Nothing was executed. The cost of the inspection `allow_open` needs, and whether vfs can tell a stated posture from the default, are study 07's to measure.

## One line

Nobody inspects the data's permissions at start: the guards that work are keyed on missing credentials and network reach, and a permissive default is fixed by changing it or by requiring a stated choice at the switch that admits anonymous callers, so `allow_open` goes and the open fresh mount is the thing to decide.
