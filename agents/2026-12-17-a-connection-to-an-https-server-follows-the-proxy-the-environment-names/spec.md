# A connection to an https server follows the proxy the environment names

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `be4169d3`. It is not reviewed, and nothing is built. It records one ruling of 2026-12-17 on choice 19 of [part 13](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md) of the tool plan, and what the ruling leaves to design.

## The outcome wanted

A file system that runs where outbound traffic is allowed only through a proxy reaches a connected MCP server at an `https` address with no setting of its own, as the tools beside it on the same machine do.

## Builds on

- **The client of a connected server**, built by part 11: one HTTP client for each connection, given a transport of its own (`src/vfs/mcp_servers/transport.py`).
- **The credential of a call**, built by part 13: a header on each request of a connection, a caller's own where the server is called with each caller's.

## What the code does today

- **No connection goes through a proxy the environment names.** Part 13's decision 32 states it and its fourth review ran it with `HTTPS_PROXY` set: the HTTP library mounts the environment's proxies only on a client given no transport, and the built client is given one. No keyword names a proxy either.
- **A file system behind a proxy that every outbound connection must use reaches no connected server outside its network.** It follows from the fact above; no probe was run for this draft.

## The problem

Part 13 kept every connection direct so that a header holding a credential reached no proxy as a side effect of the environment. For an `https` address that ground does not hold: a proxy asked for such an address relays a tunnel it cannot read, and the header crosses inside it. What the rule costs is every deployment whose network allows outbound traffic by a proxy alone, which can connect no outside server and is given no setting to change that.

## Decisions

1. **A connection to an `https` address goes through the proxy the environment names for it.** Ruled on 2026-12-17. `HTTPS_PROXY` is followed and `NO_PROXY` exempts a host, as the HTTP library reads them. It reverses part 13's decision 32 for `https`. Two sides were not taken: to stay direct and add a keyword by which a host names a proxy for one server, which changes nothing by surprise and leaves every deployment behind a proxy to find and set it; and to stay direct as built. Reason: curl, the HTTP libraries of Python and Go's standard client follow the environment's proxy by default, so a host expects it, and the header of an `https` request is not shown to the proxy.
2. **A connection to an `http` address stays direct.** Such an address is a server on the same machine or network, and a proxy would be shown its header.

## Choices to confirm

1. **Whether a host may turn the proxy off for one server.** The side taken: no keyword is added; `NO_PROXY` names the host, as for every other tool on the machine.
2. **What a connection answers where the proxy refuses it.** The side taken: what a server that cannot be reached answers today, with the proxy's refusal in the words where the library gives it.
3. **Whether the proxy's own credential, given in its address, is treated as a secret of the file system.** The side taken: it is never logged or shown in an error, as a server's credential is not.

## Tests

Not drafted. The first is a connection to an `https` address made with a proxy named by the environment, counted at a proxy double that records the one tunnel request it is sent and sees no header of the call, seen failing first; a second holds an `http` address to a direct connection with the same variable set.

## Scope

Not drafted. The ruling reaches `src/vfs/mcp_servers/transport.py`, part 13's decision 32, and the pages that describe connecting a server.

## Not checked

- No probe was run for this draft.
- Whether the SDK's streamable HTTP client keeps one connection through a proxy for a stream that stays open, or opens one for each request.
- A proxy that itself asks for `https`.

## One line

Ruled on 2026-12-17: a connection to an `https` MCP server follows `HTTPS_PROXY` as other tools do, since the proxy relays a tunnel it cannot read, and an `http` connection stays direct.
