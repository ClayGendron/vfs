# Brief: Solo.io and its open source projects, as prior art for vfs

On 2026-12-15 the request was: "study solo.io and its open source repos and let me know what it is, how it works, and what vfs can learn from it", with a research document and an executive summary. No intention document was written; the request is the intent. Five studies ran in parallel from this brief, each against its own subject, followed by one synthesis memo in the parent directory.

## What vfs is, for a researcher who has not read it

vfs (this checkout, `/home/user/vfs`, branch `claude/zen-turing-k45e79`, equal to `origin/dev` at `c279eb26`) is governed data access for AI agents: one namespace of everything an agent can see, search and change, with permissions enforced before anything is dispatched. It is a Python package (`src/vfs`) with a required Rust extension (`crates/vfs-core`). A `VirtualFileSystem` routes a path namespace across mounted storages (SQLite, Postgres); every node speaks one verb vocabulary (`read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`, `write`, `edit`, `delete`, `mkdir`, `move`, `copy`, `chmod`, `mkedge`, `exec`); a shell grammar dispatches to the verbs; an MCP server (`src/vfs/mcp/`) exposes the verbs to agents. Its README positions it this way: "Frameworks build the agent. Control planes set the policy. Gateways check the tool call. vfs enforces it on the data itself." The scale it is designed for is in `AGENTS.md`, section "The reference deployment": 10,000,000 files, 1,000 people and their agents, about 150,000 verb calls a day, every call judged against row-level grants, on Postgres and SQLite.

## The subjects

Solo.io is a cloud-native networking company (Gloo, Istio ambient mesh) that has turned to agent infrastructure. Its open source projects relevant here, cloned as siblings of the checkout at `/home/user/<name>`, every one Apache-2.0, at the commits in [refresh.log](refresh.log):

- `agentgateway` (agentgateway/agentgateway): a Rust proxy for agent traffic: MCP, A2A and LLM calls, with authentication, authorization, rate limits and observability. Hosted by the Linux Foundation.
- `kagent` (kagent-dev/kagent): an agent framework for Kubernetes, donated to the CNCF.
- `kmcp` (kagent-dev/kmcp): tooling to build, package and deploy MCP servers on Kubernetes.
- `agentregistry` (agentregistry-dev/agentregistry): a registry of MCP servers, agents and skills.
- `kgateway` (kgateway-dev/kgateway): the Envoy-based gateway formerly called Gloo Gateway, a CNCF project, which also carries a controller for agentgateway.

## Rules every study follows

- The clones are read-only. Never modify them and never copy code from them; describe and cite by path and line at the recorded commit.
- Every claim carries a label. EXECUTED: a command ran in this session and the claim reports its output. READ: read in a file cited by path (and line where useful) or a web page cited by URL with today's date. INFERRED: reasoning from the evidence. Keep evidence and synthesis apart.
- Write in an objective, impersonal voice: no "I", "we" or "you", no person's name, no mention of an agent or a developer. State what was found.
- One line per paragraph (no hard wrapping). Start with a paragraph saying what was asked, against which commits, and what was done; then a `## Sources` section; then numbered sections; then a section "What vfs can learn", each lesson tied to the evidence above it and to a concrete vfs surface where one exists; then "What this study does not settle"; then "One line".
- Every shell command carries a timeout. Building or running the projects is allowed only if it is cheap and needs no network host outside the session's allowlist; a blocked step is skipped and named, never forced.
- Time box: about 20 minutes of work. Stop at the box and say where the study stood.
- Write the study to the path named in its prompt, and return a summary of at most 300 words: the five most important findings, each with its label, and the three lessons for vfs judged strongest.

## The studies

| Study | Subject |
|---|---|
| [01](01-agentgateway.md) | agentgateway: architecture, MCP federation, authentication, authorization, policy, observability |
| [02](02-kagent-and-kmcp.md) | kagent and kmcp: agents and MCP servers as Kubernetes resources, and how agents reach tools and data |
| [03](03-agentregistry.md) | agentregistry: the catalog of servers, agents and skills, and how it is governed |
| [04](04-solo-io-the-company-kgateway-and-the-lineage.md) | Solo.io the company, its product lineage, kgateway, the open source and enterprise split, and its positioning |
| [05](05-the-vfs-surfaces-a-gateway-would-meet.md) | the vfs tree: the surfaces that correspond to what a gateway does (MCP server, authority, rights, call log, mounts, exec) |
