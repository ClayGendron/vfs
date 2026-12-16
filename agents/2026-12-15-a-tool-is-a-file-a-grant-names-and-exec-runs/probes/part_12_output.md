# What one `call_tool` of the locked MCP SDK sends, and what comes back

The output of [the probe](part_12_what_one_call_of_a_servers_tool_sends_and_what_comes_back.py), run on 2026-12-15 on `dev` at `c279eb26`, on Python 3.13.18 with `mcp` 2.3.0, against a server the probe builds in its own process. What the server logged on standard error is left out. Run again on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`: every line was printed as below but the line of the kernel store's format, which is given as that run printed it.

```text
python 3.13.18; mcp 2.3.0
the kernel store's format is 7, and its tables begin with ('vfs_kernel_', 'vfs_session', 'vfs_job', 'vfs_call', 'vfs_audience')
outside a kernel call, current_call() is None

what each reply holds:
  text({'query': 'paris'}): is_error False; structured {'result': 'found paris'}; content [{'type': 'text', 'text': 'found paris'}]
  place({'query': 'paris'}): is_error False; structured {'lat': 1.5, 'lon': 2.5}; content [{'type': 'text', 'text': '{\n  "lat": 1.5,\n  "lon": 2.5\n}'}]
  blocks(None): is_error False; structured {'result': [{'type': 'text', 'text': 'a map follows', 'annotations': None, '_meta': None}, {'type': 'image', 'data': 'iVBORw0KGgoAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=', 'mimeType': 'image/png', 'annotations': None, '_meta': None}, {'type': 'audio', 'data': 'iVBORw0KGgoAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=', 'mimeType': 'audio/wav', 'annotations': None, '_meta': None}, {'type': 'resource', 'resource': {'uri': 'maps://legend', 'mimeType': 'text/plain', '_meta': None, 'text': 'legend'}, 'annotations': None, '_meta': None}, {'name': 'tile', 'title': None, 'uri': 'maps://tile/3', 'description': None, 'mimeType': None, 'size': None, 'icons': None, 'annotations': None, '_meta': None, 'type': 'resource_link'}, {'type': 'text', 'text': 'and a second text', 'annotations': None, '_meta': None}]}; content [{'type': 'text', 'text': 'a map follows'}, {'type': 'image', 'data': '<44 base64 characters>', 'mimeType': 'image/png'}, {'type': 'audio', 'data': '<44 base64 characters>', 'mimeType': 'audio/wav'}, {'type': 'resource', 'resource': {'uri': 'maps://legend', 'mimeType': 'text/plain', 'text': 'legend'}}, {'name': 'tile', 'uri': 'maps://tile/3', 'type': 'resource_link'}, {'type': 'text', 'text': 'and a second text'}]
  nothing(None): is_error False; structured {'result': None}; content []

what each failure is:
  fails(None): is_error True; structured None; content [{'type': 'text', 'text': 'Error executing tool fails: no such place'}]
  crashes(None): is_error True; structured None; content [{'type': 'text', 'text': 'Error executing tool crashes'}]
  text({}): is_error True; structured None; content [{'type': 'text', 'text': 'Error executing tool text: 1 validation error for textArguments\nquery\n  Field required [type=missing, input_value={}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.14/v/missing'}]
  text({'query': 3}): is_error True; structured None; content [{'type': 'text', 'text': 'Error executing tool text: 1 validation error for textArguments\nquery\n  Input should be a valid string [type=string_type, input_value=3, input_type=int]\n    For further information visit https://errors.pydantic.dev/2.14/v/string_type'}]
  text({'query': 'x', 'extra': 1}): is_error False; structured {'result': 'found x'}; content [{'type': 'text', 'text': 'found x'}]
  absent(None): is_error True; structured None; content [{'type': 'text', 'text': 'Unknown tool: absent'}]
  slow(None): MCPError -32001 "Timed out after 0.2s waiting for 'tools/call'"

a call cancelled by its caller, then one more on the same client:
  the call was cancelled
  text({'query': 'after'}): is_error False; structured {'result': 'found after'}; content [{'type': 'text', 'text': 'found after'}]

requests sent: {'tools/call': 13, 'tools/list': 1}
times each function ran: {'text': 3, 'place': 1, 'blocks': 1, 'nothing': 1, 'fails': 1, 'crashes': 1, 'slow': 2}
```
