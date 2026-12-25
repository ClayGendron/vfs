# What the sealing middleware does on the server `serve` builds: output

Run on 2026-12-25 at `0b0dbfda`, MCP SDK 2.3.0. The error of the first SDK client comes from the stand-in, which sends no structured answer: the question was shown and the call was made again before it.

```text
first reply: ['_meta', 'inputRequests', 'requestState', 'resultType'] | resultType: input_required
  the question on the wire: {"properties": {"approved": {"type": "boolean", "title": "Approve"}}, "required": ["approved"], "type": "object"}
  bytes of the plaintext: 88 | of the sealed state: 401 | job id readable: False
sent again, same caller: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
sent again twice: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
a state and no answer: complete handed=True can_ask=True answers=None
a state from a client that cannot ask: complete handed=True can_ask=False answers=None
other arguments: error -32602 'Invalid or expired requestState'
another tool: error -32602 'Invalid or expired requestState'
the other endpoint: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
another person: error -32602 'Invalid or expired requestState'
the same person, another client: error -32602 'Invalid or expired requestState'
a renewed token with other scopes: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
one character changed: error -32602 'Invalid or expired requestState'
  of these seven, the handler ran: 2
a week and a second later: error -32602 'Invalid or expired requestState'
an answer of no known shape: error -32602 'Invalid request parameters'
an answer under another key: complete handed=True can_ask=True answers={'other': ElicitResult(meta=None, action='accept', content={'approved': True})}
an accept with no content: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content=None)}
a room, sent again with its members: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
a room, sent again without them: error -32602 'Invalid or expired requestState'
a room, sent again with another: error -32602 'Invalid or expired requestState'
a room, sent again with a malformed list: error -32602 'Invalid or expired requestState'
another process, its own key: error -32602 'Invalid or expired requestState'
another process, a shared key second in its list: complete handed=True can_ask=True answers={'answer': ElicitResult(meta=None, action='accept', content={'approved': True})}
the SDK's client, a client that asks: protocol 2026-07-28, declares form=FormElicitationCapability() url=UrlElicitationCapability()
  call_tool: RuntimeError: Tool edit has an output schema but did not return structured content | questions shown: 1
the SDK's client, a client with no callback: protocol 2026-07-28, declares None
  call_tool: MCPError: Elicitation not supported | questions shown: 1
```
