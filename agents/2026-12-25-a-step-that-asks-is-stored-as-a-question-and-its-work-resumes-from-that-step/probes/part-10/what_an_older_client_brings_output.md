# What an older client brings: output

Run on 2026-12-25 at `0b0dbfda`, MCP SDK 2.3.0.

```text
2026-07-28, declared {} -> the handler reads None
2026-07-28, declared {'elicitation': {}} -> the handler reads form=None url=None
2026-07-28, declared {'elicitation': {'form': {}}} -> the handler reads form=FormElicitationCapability() url=None
2026-07-28, declared {'elicitation': {'url': {}}} -> the handler reads form=None url=UrlElicitationCapability()
2025-11-25 | protocol read: 2025-11-25 | elicitation: form=None url=None | an input_required answer: error -32603 'Handler returned an invalid result'
   a state sealed for the same call: error -32603 'Handler returned an invalid result' | handler ran: 1 | state read: plain
   a forged state: error -32602 'Invalid or expired requestState'
2025-06-18 | protocol read: 2025-06-18 | elicitation: form=None url=None | an input_required answer: error -32603 'Handler returned an invalid result'
   a state sealed for the same call: error -32603 'Handler returned an invalid result' | handler ran: 1 | state read: plain
   a forged state: error -32602 'Invalid or expired requestState'
2025-03-26 | protocol read: 2025-03-26 | elicitation: form=None url=None | an input_required answer: error -32603 'Handler returned an invalid result'
   a state sealed for the same call: error -32603 'Handler returned an invalid result' | handler ran: 1 | state read: plain
   a forged state: error -32602 'Invalid or expired requestState'
```
