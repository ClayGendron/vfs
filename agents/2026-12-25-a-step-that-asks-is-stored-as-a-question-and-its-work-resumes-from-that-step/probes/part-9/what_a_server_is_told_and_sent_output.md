# Output of `what_a_server_is_told_and_sent.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== what each client declares
  2025-11-25, as vfs connects today: elicitation null; str
    error -32603: Handler returned an invalid result
  2025-11-25, with the SDK's own callback: elicitation {"form": {}, "url": {}}; str
    error -32603: Handler returned an invalid result
  2025-11-25, declared once the revision is agreed: elicitation null; str
    error -32603: Handler returned an invalid result
  2026-07-28, as vfs connects today: elicitation null; InputRequiredResult
  2026-07-28, with the SDK's own callback: elicitation {"form": {}, "url": {}}; InputRequiredResult
  2026-07-28, declared once the revision is agreed: elicitation {"form": {}}; InputRequiredResult
== rounds sent one by one, the second by another client, as after a restart
  first round: InputRequiredResult ['q1'] state round-1
  second round: InputRequiredResult state round-2
  third round: CallToolResult
  the server saw state None answers {}
  the server saw state round-1 answers {"q1": {"action": "accept", "content": {"language": "french"}}}
  the server saw state round-2 answers {"q1": {"action": "accept", "content": {"language": "french"}}}
== a server whose state is sealed by the SDK's own middleware
  the state's life, by default: 600.0 (the SDK's unit)
  answered in time: CallToolResult; the tool ran 2 rounds; the client sees the server's own state: False
  answered after its life: error -32602: Invalid or expired requestState; the tool ran 1 rounds; the client sees the server's own state: False
  answered after the server started again: error -32602: Invalid or expired requestState; the tool ran 1 rounds; the client sees the server's own state: False
  answered with other arguments: error -32602: Invalid or expired requestState; the tool ran 1 rounds; the client sees the server's own state: False
```
