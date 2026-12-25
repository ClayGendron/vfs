# Output of `who_is_told_of_forms_and_what_a_refused_state_says.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== a server that asks where it may, and otherwise goes on with a default
  2025-11-25: six calls at once, the even ones may be stopped: ['the default', 'the default', 'the default', 'the default', 'the default', 'the default']
    forms seen by the server: [False, False, False, False, False, False]; web addresses: [None, None, None, None, None, None]
  2026-07-28: six calls at once, the even ones may be stopped: ['a question', 'the default', 'a question', 'the default', 'a question', 'the default']
    forms seen by the server: [True, False, True, False, True, False]; web addresses: [None, None, None, None, None, None]
== a tool that acts in its second round and answers -32602, and a state the server refuses
  the tool's own error, after it acted; started again by the code alone: 4 rounds, the tool acted 2 times; error -32602, data None
  the tool's own error, after it acted; started again by the code and its data: 2 rounds, the tool acted 1 times; error -32602, data None
  a sealed state past its life; started again by the code alone: 4 rounds, the tool acted 0 times; error -32602, data {'reason': 'invalid_request_state'}
  a sealed state past its life; started again by the code and its data: 4 rounds, the tool acted 0 times; error -32602, data {'reason': 'invalid_request_state'}
```
