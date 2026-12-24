# What the part 13 probe printed

Run on 2026-12-15 on the work branch, built on `dev` at `c279eb26`, Python 3.13.18, `mcp` 2.3.0, `httpx2` 2.18.1, by `uv run --no-sync python` on [the probe](part_13_a_credential_that_shows_nothing_and_a_header_sent_to_one_origin.py). The type and the carrier in the probe are sketches held by the probe; nothing in `src/` was changed. Run again on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`: every line was printed as below but the fields of an authority, which gained `session_folder` and are given as that run printed them.

```text
a credential:
  repr: 'Credential(bearer=<hidden>)'; holds the secret False
  str: 'Credential(bearer=<hidden>)'; holds the secret False
  f-string: 'Credential(bearer=<hidden>) Credential(bearer=<hidden>) Credential(bearer=<hidden>)'; holds the secret False
  vars and slots: 'None []'; holds the secret False
  dir: 'bearer found_in same_as write_header'; holds the secret False
  pickle: 'TypeError: a credential is not pickled'; holds the secret False
  json: 'TypeError: Object of type Credential is not JSON serializable'; holds the secret False
  copy and deepcopy return the same object: True
  equal to another of the same token: False; same_as: True
  found_in a text and in bytes: True True
  the bare constructor: TypeError: a credential is made by Credential.bearer
  bearer(''): ValueError; the message repeats the input False
  bearer('two words'): ValueError; the message repeats the input False
  bearer('line\nbreak'): ValueError; the message repeats the input False
  bearer('café'): ValueError; the message repeats the input False
  bearer('xxxxxxxxxxxxxxxxxxxxxxx): ValueError; the message repeats the input False
  bearer(7): ValueError; the message repeats the input False
  an error holding one, written as JSON: "PydanticSerializationError: Unable to serialize unknown type: <class '__main__.Credential'>"; holds the secret False
  a traceback printed with its locals: ' 144, in fails\n    raise RuntimeError("after the credential was made")\n    credential = Credential(bearer=<hidden>)\nRuntimeError: after the credential was made\n'; holds the secret False

a header sent to one origin:
  registered https://maps.example/mcp
    https://maps.example/mcp: sent, with the header True
    https://MAPS.example/mcp: sent, with the header True
    https://maps.example:443/mcp: sent, with the header True
    https://maps.example:8443/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    https://maps.example./mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    http://maps.example/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    https://user:pw@maps.example/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    https://other.example/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
  registered http://127.0.0.1:8000/mcp
    http://127.0.0.1:8000/mcp: sent, with the header True
    https://127.0.0.1:8000/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    http://localhost:8000/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin
    http://[::1]:8000/mcp: stopped before a byte (0 requests reached the transport): the request left the registered origin

a redirect, sent by the SDK's own helper with the carrier on the client:
  https://maps.example/mcp answered 307 to https://maps.example/mcp/: status 200; the transport saw [('https://maps.example/mcp', True), ('https://maps.example/mcp/', True)]
  https://maps.example/mcp answered 307 to https://other.example/mcp: status 307; the transport saw [('https://maps.example/mcp', True)]
  http://127.0.0.1/mcp answered 307 to https://127.0.0.1/mcp: stopped: the request left the registered origin; the transport saw [('http://127.0.0.1/mcp', True)]
  http://127.0.0.1:8000/mcp answered 307 to http://localhost:8000/mcp: status 307; the transport saw [('http://127.0.0.1:8000/mcp', True)]

the SDK's HTTP transport:
  mcp 2.3.0; httpx2 2.18.1
  streamable_http_client(url: 'str', *, http_client: 'httpx2.AsyncClient | None' = None, terminate_on_close: 'bool' = True, max_sse_event_size: 'int | None' = 1048576) -> 'AsyncGenerator[TransportStreams, None]'
  create_mcp_http_client(headers: dict[str, str] | None = None, timeout: httpx2.Timeout | None = None, auth: httpx2.Auth | None = None) -> httpx2.AsyncClient
  redirects one request may follow within its origin: ['ABC', 'MCP_DEFAULT_SSE_READ_TIMEOUT', 'MCP_DEFAULT_TIMEOUT', '_AUTH_REDIRECT_LIMIT', '_SSE_HEADERS']

what an authority holds:
  fields: ['actor', 'door', 'is_anonymous', 'is_system', 'narrowing', 'owner_subject', 'provenance', 'session_folder', 'source_identity', 'subject_names', 'subjects']
  actor 'ann'; subjects ['ann']
  the system: actor 'system'; anonymous: subjects ['anon']
```
