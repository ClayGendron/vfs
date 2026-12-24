# A connection to an https server follows the proxy the environment names

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `be4169d3`. It is not reviewed as a spec. On 2026-12-17 it is built: `build_http_transport` in `src/vfs/mcp_servers/transport.py` routes each `https` request through the proxy the environment names for its host and every `http` request direct, beneath the observing transport, and every test under Tests passes in `tests/mcp_servers/test_proxy.py`; part 13's decision 32 and choice 19 and the pages `documentation/how-to/connect-an-mcp-server.md` and `documentation/how-to/take-vfs-to-production.md` say the ruling. The build is not yet reviewed as code. It records one ruling of 2026-12-17 on choice 19 of [part 13](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-13-a-connected-server-is-called-with-the-credential-the-hosts-resolver-returns-for-the-caller.md) of the tool plan, and what the ruling leaves to design.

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

Each side below was read against the SDK (`mcp` 2.3) and the HTTP library (`httpx2` 2.18.1) as installed on 2026-12-17.

1. **Whether a host may turn the proxy off for one server.** The side taken: no keyword is added; `NO_PROXY` names the host, as for every other tool on the machine. Confirmed: the HTTP library reads `NO_PROXY` into host patterns (a name, a suffix, an address, `*` for every host), and the transport applies them as the library's own client does, through the library's own reader and patterns.
2. **What a connection answers where the proxy refuses it.** The draft's side was what a server that cannot be reached answers today, with the proxy's refusal in the words where the library gives it. Corrected: what a server that cannot be reached answers today, `<name>: could not be reached`, with no words of the library. A connection's failure is answered in a fixed phrase with no cause (`classify_connect_error`), and a call's in the fixed details of its classification, so the library's words, which may name the proxy, are never shown, and a refused tunnel is not told apart from a server that cannot be reached.
3. **Whether the proxy's own credential, given in its address, is treated as a secret of the file system.** The side taken: it is never logged or shown in an error, as a server's credential is not. Confirmed: the HTTP library takes the user and password of the proxy's address into a `Proxy-Authorization` header sent on the tunnel request alone, its `repr` of a proxy masks the password, and the file system writes the proxy's address nowhere.

## Tests

All in `tests/mcp_servers/test_proxy.py`; each that the transport as built before this spec fails is seen failing first.

- `test_an_https_connection_sends_one_tunnel_request_and_no_header_of_the_call`: decision 1. With `HTTPS_PROXY` naming a proxy double on loopback and `NO_PROXY` empty, a server at an `https` address connected with a credential: the double counts one tunnel request, `CONNECT` to the server's host and port, answers it, and reads what crosses inside the tunnel; neither the tunnel request nor those bytes hold the credential or an `Authorization` header.
- `test_an_http_connection_stays_direct_with_the_proxy_named`: decision 2. With `HTTPS_PROXY`, `HTTP_PROXY` and `ALL_PROXY` naming the double and `NO_PROXY` empty, a server at an `http` address on loopback is connected and called: the call succeeds and the double counts nothing.
- `test_no_proxy_exempts_a_host`: choice 1. With `HTTPS_PROXY` naming the double and `NO_PROXY` naming the server's host, an `https` connection goes direct and the double counts nothing.
- `test_a_refused_tunnel_is_answered_as_a_server_that_cannot_be_reached`: choice 2. The double answers the tunnel request 403: the connection is answered `<name>: could not be reached`, with no cause and no context.
- `test_the_proxys_own_credential_is_never_logged_or_shown`: choice 3. The proxy's address carries a user and password, and every record is captured at `DEBUG`: the double receives the password in `Proxy-Authorization`, and no record, nor the error's text, `repr` or traceback, holds it.
- `test_the_bounds_of_a_connection_hold_through_the_proxy`: the memory and size bounds of the built transport. The proxy's leg of the transport is replaced by a server that answers a call with an event past the frame bound: the call is answered `budget_exhausted` and the server is reached through that leg alone, since the observing transport sits above the choice of route.
- `test_the_environment_is_read_as_the_http_library_reads_it`: the routes taken from the environment: `HTTPS_PROXY` and `ALL_PROXY` route an `https` request, `HTTP_PROXY` alone routes none, a `NO_PROXY` host or `*` exempts, an `http` request is never routed, and with no variable set the transport is the direct one, unwrapped.

Part 13's `test_no_client_reaches_the_environments_proxy`, whose claim the ruling reverses for `https`, is replaced by these tests.

## Scope

In: `src/vfs/mcp_servers/transport.py` (`build_http_transport` reads the environment's proxies for `https` and returns a transport that routes each `https` request through the proxy that applies, or the direct transport where none is named; a proxy's leg is built by `build_proxy_transport`, a seam beside it); `tests/mcp_servers/test_proxy.py`, new; `tests/mcp_servers/test_carrier.py` (the test of part 13's decision 32 is removed, replaced by the new file); part 13's decision 32 and choice 19, one line each; `documentation/how-to/connect-an-mcp-server.md` and `documentation/how-to/take-vfs-to-production.md`, where they describe connecting a server and the proxy.

Out: a keyword naming a proxy for one server (choice 1); a proxy for an `http` address (decision 2); a SOCKS proxy beyond what the HTTP library serves when its own extra is installed; `call.py`, `catalogue.py`, `base.py` and the shell, which other work changes.

## Not checked

- No probe was run for this draft.
- Whether the SDK's streamable HTTP client keeps one connection through a proxy for a stream that stays open, or opens one for each request.
- A proxy that itself asks for `https`.

## One line

Ruled on 2026-12-17: a connection to an `https` MCP server follows `HTTPS_PROXY` as other tools do, since the proxy relays a tunnel it cannot read, and an `http` connection stays direct.
