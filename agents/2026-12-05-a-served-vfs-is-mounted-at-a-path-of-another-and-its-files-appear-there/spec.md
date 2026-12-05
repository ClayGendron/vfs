# A served vfs is mounted at a path of another, and its files appear there

A draft, written on 2026-12-05 from the ruling of that day on [the serve spec](../2026-11-25-serve-answers-each-request-under-its-own-authority-and-refuses-an-open-mount/spec.md), decision 6. It is not reviewed, and nothing is built. The facts were read on `dev` at `64179203` and in the specs named below; nothing was run. It serves no roadmap story: the roadmap has none for one vfs mounted in another. It is short on purpose: it states the facts that show the work and the choices it leaves, and it is written out in full before it is reviewed.

## The outcome wanted

A host mounts a vfs that another process serves over MCP at a path of its own file system, as it mounts a database storage. A caller then reads, lists, searches and changes the files beneath that path with the same verbs as any other mount, and a shell line that names them runs in the local kernel. Each verb reaches the remote server as one call of the tool of the same name, under a credential resolved for the caller, and the remote server judges it by its own grants.

## Builds on

- **The verbs list, ruled and not built.** A served vfs answers at two addresses: `cli` alone at `/mcp`, and the verbs and never `cli` at `/mcp/verbs` (the serve spec, decision 6, as ruled on 2026-12-05). The second address is the one this work calls. The ruling names this use as the reason for it.
- **The wire adapter's inverse, specified and not built.** `from_call_tool_result` turns a reply that carries a vfs payload back into a `Result`, with its observations, vids and errors ([the wire adapter's spec](../2026-11-25-the-wire-adapter-projects-a-result-to-mcp-blocks-within-budget/spec.md), decision 10).
- **The credential for a mounted server, specified and not built.** [A mounted server is called with the credential the host resolves for the caller](../2026-11-25-a-mounted-server-is-called-with-the-credential-the-host-resolves-for-the-caller/spec.md).
- **The storage protocol, built on `dev`.** A mount is a storage that answers the verbs it declares (`src/vfs/storage/protocol.py`).

## What the specs hold today

- **A connected MCP server is specified as a directory of its tools, resources and prompts**, not as a tree of files ([its spec](../2026-11-25-a-connected-mcp-server-is-a-directory-of-tools-resources-and-prompts/spec.md)). A served vfs connected that way would show a tool named `read` in a directory, and none of its files.
- **No spec makes a storage out of a served vfs.** A search of `agents/` and of the roadmap on 2026-12-05 found none.

## The problem

The ruling gives a served vfs a tool list and an address for a vfs that mounts it, and nothing mounts it. Without this work the verbs list has no caller of its own kind, and two deployments of vfs cannot be joined into one namespace.

## Decisions

1. **Decided 2026-12-05: a vfs that mounts a served vfs calls its verbs list, and never its `cli`.** Reason: the local kernel runs every shell line and routes each verb to the mount that owns the path, so a line sent to the remote shell would run outside the local gate, policy and log.

## Not checked

- Whether the storage protocol can be met by a remote server at all: which verbs need a transaction, a snapshot or a lock that one tool call cannot give.
- How a vid minted by the remote mount is carried through the local kernel, and whether the local kernel may mint its own over it.
- What a listing's page key, a batch of 10,000 entries and a ranked search cost through one tool call each, against the wire's budgets.
- What the remote server's refusal, timeout and 401 become as local errors.
- Nothing was run.

## Choices to confirm

1. **In 0.1.0, or after. Ruled on 2026-12-05: after 0.1.0.** The verbs list is built in 0.1.0 either way, so nothing blocks this work later.
2. **A storage of its own kind, or a use of the connected-server directory.** Taken: a storage, since the outcome is files beneath a path and not tools in a directory.
3. **Which verbs the mount offers.** Not taken: it follows the facts under Not checked.

## One line

A served vfs becomes a mount of another by a storage that sends each verb to the server's verbs list under the caller's credential, so that its files appear beneath a path and every shell line still runs in the local kernel.
