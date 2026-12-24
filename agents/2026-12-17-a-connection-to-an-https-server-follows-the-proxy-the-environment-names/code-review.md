# Code review 1 of lane PROXY: an https connection follows the environment's proxy

Range: `a9a566e9..41062759` (HEAD `41062759f3751bada59e469f560ed85f1bb2410b`, three commits: `17cd14f2` spec tests and scope, `efab9d9c` transport and tests, `41062759` part 13 and how-to pages). Spec: `agents/2026-12-17-a-connection-to-an-https-server-follows-the-proxy-the-environment-names/spec.md`. The builder's report was not read.

## Verdict

Lands. Both rulings are built as ruled, every test the spec names exists in `tests/mcp_servers/test_proxy.py` and fails when the behaviour it pins is removed, the observing transport sits above the route so the frame bound holds through a proxy, and no malformed or credentialed proxy address leaks its password into an error or a log record. What remains are nits about stale lines in part 13 and the spec, and a small doubled cost per connection open.

## Contract lens, decision by decision

- Decision 1 (https follows `HTTPS_PROXY`, `NO_PROXY` exempts, as the library reads them): built. `build_http_transport` reads `httpx2._utils.get_environment_proxies()`, keeps the `https://` and `all://` keys (including the `NO_PROXY` `all://` patterns as `None`), sorts them by `URLPattern` order as the library's own client sorts its mounts, and routes the first match. `NO_PROXY=*` makes the reader return `{}`, so the transport is the direct one.
- Decision 2 (http stays direct): built. `_ProxyRouter.handle_async_request` routes only `request.url.scheme == "https"`; `HTTP_PROXY` keys are never read.
- Choice 1 (no keyword; `NO_PROXY` alone): built as confirmed.
- Choice 2 (refused tunnel answers `could not be reached`, no cause): built; it falls out of `classify_connect_error`'s default leg. Confirmed by test and by probe.
- Choice 3 (proxy credential never logged or shown): built; the library moves userinfo into `Proxy-Authorization` on the CONNECT only, and nothing in vfs writes the proxy address.
- Part 13 decision 32 and choice 19: each has one added line saying the ruling. Pages `connect-an-mcp-server.md` and `take-vfs-to-production.md` say it.

Named tests, all in `tests/mcp_servers/test_proxy.py`, all present: `test_an_https_connection_sends_one_tunnel_request_and_no_header_of_the_call`, `test_an_http_connection_stays_direct_with_the_proxy_named`, `test_no_proxy_exempts_a_host`, `test_a_refused_tunnel_is_answered_as_a_server_that_cannot_be_reached`, `test_the_proxys_own_credential_is_never_logged_or_shown`, `test_the_bounds_of_a_connection_hold_through_the_proxy`, `test_the_environment_is_read_as_the_http_library_reads_it`. Part 13's `test_no_client_reaches_the_environments_proxy` is removed from `test_carrier.py`, as the spec's Tests section says. `test_owner.py`'s transport-type assertion now clears the proxy variables first, which it must, since this machine sets `HTTPS_PROXY`.

## Scale lens

Per connection open (per-caller connections included): the environment is read once and one direct `AsyncHTTPTransport` is built as before; with a proxy named, one more transport (an SSL context) is built on the first `https` request, about 6 ms of blocking work measured on this machine, and the direct one goes unused for an `https` server. Bounded and per open, not per call; a nit. No statement, batch or storage is touched. Legs are keyed by proxy address, at most one per distinct `HTTPS_PROXY`/`ALL_PROXY` value, and closed with the router.

## Test lens: mutations run in a scratch copy (`reports/PROXY/mut`, import path checked)

| Mutation in `transport.py` | Tests that fail |
|---|---|
| route `http` through the proxy too | `test_an_http_connection_stays_direct_with_the_proxy_named` |
| drop the sort of routes | `test_no_proxy_exempts_a_host`, `test_the_environment_is_read_as_the_http_library_reads_it` |
| always return the direct transport | five of seven |
| ignore `NO_PROXY` routes (`None`) | `test_no_proxy_exempts_a_host`, `test_the_environment_is_read_...` |
| keep `http://` keys as well | `test_the_environment_is_read_...` |

Every mutation is caught. Coverage of the new lines (457-478, 983-1027) is complete under `test_proxy.py` and `test_owner.py`.

## Ownership lens

The route lives beside `build_http_transport`, below `make_observed_transport`, which is the right owner: every observation, the frame bound and the 401 record stay in one place above the choice of route. `build_proxy_transport` is a seam the tests replace, as `build_http_transport` already is. Nothing moved into `call.py`, `catalogue.py`, `base.py` or the shell.

## Adversarial lens: probes (`reports/PROXY/probe_bad.py`)

`HTTPS_PROXY` set to `ftp://u:SECRET@h.test:1` (unknown scheme, the library raises `ValueError` inside the router), `socks5://u:SECRET@127.0.0.1:1` (no `socksio`), `http://u:SECRET@127.0.0.1:1` (nothing listening) and `http://u:SECRET@[bad` (dropped by the reader): each `add_mcp` answers `ConnectionError("maps: could not be reached")`, no cause, and the password is in neither the formatted traceback nor any record captured at `DEBUG`. A tunnel refused on a later call reaches the observing transport's `except` and is answered in doubt, unsettled, as a direct connect failure is today; consistent with the built answer.

## Refutation of own findings

The doubled SSL context was measured, not assumed (6.15 ms per `AsyncHTTPTransport()`), and is bounded per open, so it is a nit. The stale part 13 lines were read at lines 289 and 362; the lane's instruction limited part 13 to one line each on decision 32 and choice 19, so they are nits for the lead, not problems.

## Security lens

The proxy is chosen by the host's environment, never by a server or caller; a hostile server reply cannot change the route. The call's `Authorization` header goes only inside the CONNECT tunnel (checked by the double: the CONNECT head carries no `authorization`, the bytes inside carry no secret). Proxy userinfo is sent only as `Proxy-Authorization` on the CONNECT and is masked in the library's `repr`. The credentialed-connection record filter is unchanged.

## Gates run

- `vx pytest tests/mcp_servers/test_proxy.py test_owner.py test_carrier.py test_add_mcp.py -n 2`: 66 passed.
- `vx ruff check src/ tests/`: All checks passed. `vx ruff format --check src/ tests/`: 607 files already formatted. `vx ty check src/ tests/`: All checks passed.
- `vx pytest tests/lint -n 1`: 57 passed.
- Not run: the whole suite, the Postgres leg (no storage touched), `scripts/docs.sh check`.

## Problems

None.

## Nits

1. Part 13 line 289 still lists `tests/mcp_servers/test_carrier.py::test_no_client_reaches_the_environments_proxy`, which this change deletes; and line 362 ("What the docs must say") still says no connection goes through a proxy. One line each pointing at the proxy spec would keep part 13 from naming a test that no longer exists.
2. The spec's "What the code does today" and "Not checked: No probe was run for this draft" are now stale against the build (the build ran tests that answer them); the first paragraph says built, so the two sections read as of the draft.
3. `transport.py` `build_http_transport`: the direct transport is built even when every request of an `https` server will take the proxy leg; building `direct` lazily, like the legs, saves one SSL context (about 6 ms on the event loop) per connection open behind a proxy.
4. `_https_proxy_routes` reads the private `httpx2._utils` (`get_environment_proxies`, `URLPattern`) through `load_library` with an `assert` to narrow. Intended by choice 1 ("the library's own reader"), and the lock pins `httpx2` 2.18.1, but an upgrade can move a private module; `test_the_environment_is_read_as_the_http_library_reads_it` would catch it.
5. `_ProxyRouter.aclose` closes the direct transport and then each leg in a loop; an exception from one leaves the rest open. A `contextlib.AsyncExitStack` or a `try/finally` would close all.
6. `test_an_https_connection_sends_one_tunnel_request_and_no_header_of_the_call` reads only the TLS ClientHello inside the tunnel (the double is no TLS server), so "no secret inside" is true trivially; the test's force is in the CONNECT head and the count, which the mutations confirm.
