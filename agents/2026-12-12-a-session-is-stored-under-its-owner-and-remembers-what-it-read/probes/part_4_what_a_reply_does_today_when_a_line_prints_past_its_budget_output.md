# Output of `part_4_what_a_reply_does_today_when_a_line_prints_past_its_budget.py`

Run on 2026-12-13 on the branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` at `cfe2baa1`, whose `src/` and `crates/` equal `dev` at `63e83d8d`, with `uv run --no-sync python <the probe>` from the repository root, on the default in-memory file system.

```
The render budget is 32,768 characters; a handle's cli is fs.cli with its authority.

## one stream: `seq 1 20000` through a session's handle

- the Run: success=True, exit_code=0, statuses=[(0,)]
- the Run holds 108,894 characters of stdout and 0 of stderr
- stderr ends: '(empty)'
- str(run): 108,894 characters; a marker in it: False
- run.to_str(budget=32768): 32,765 characters; its marker: ['[output truncated: 76241 characters removed, 13248 rows remaining; narrow the command or redirect it to a file]']
- is stderr's last line in that text: False
- served over MCP: 32,765 characters of text; its marker lines: ['[output truncated: 76241 characters removed, 13248 rows remaining; narrow the command or redirect it to a file]']
- served over MCP: stdout in structuredContent 32,653 characters; elided warning: {'vfs.elided': {'characters': 76241, 'rows': 13248}}
- ls /tmp as the system afterwards: success=False, rows=0

## both streams: `seq 1 9000; seq 1 9000 >&2`

- the Run: success=True, exit_code=0, statuses=[(0,), (0,)]
- the Run holds 43,893 characters of stdout and 43,893 of stderr
- stderr ends: '9000'
- str(run): 87,786 characters; a marker in it: False
- run.to_str(budget=32768): 32,765 characters; its marker: ['[output truncated: 55133 characters removed, 11248 rows remaining; narrow the command or redirect it to a file]']
- is stderr's last line in that text: False
- served over MCP: 32,765 characters of text; its marker lines: ['[output truncated: 55133 characters removed, 11248 rows remaining; narrow the command or redirect it to a file]']
- served over MCP: stdout in structuredContent 32,653 characters; elided warning: {'vfs.elided': {'characters': 55133, 'rows': 11248}}
- ls /tmp as the system afterwards: success=False, rows=0

## a pipeline: `seq 1 30000 | sort -rn | grep 7`

- the Run: success=True, exit_code=0, statuses=[(0, 0, 0)]
- the Run holds 58,172 characters of stdout and 0 of stderr
- stderr ends: '(empty)'
- str(run): 58,172 characters; a marker in it: False
- run.to_str(budget=32768): 32,763 characters; its marker: ['[output truncated: 25520 characters removed, 4875 rows remaining; narrow the command or redirect it to a file]']
- is stderr's last line in that text: False
- served over MCP: 32,763 characters of text; its marker lines: ['[output truncated: 25520 characters removed, 4875 rows remaining; narrow the command or redirect it to a file]']
- served over MCP: stdout in structuredContent 32,652 characters; elided warning: {'vfs.elided': {'characters': 25520, 'rows': 4875}}
- ls /tmp as the system afterwards: success=False, rows=0

## past output_bytes: `seq 1 50000` with output_bytes lowered to 100,000

- the Run: success=False, exit_code=137, statuses=[]
- the Run holds 98,345 characters of stdout and 60 of stderr
- stderr ends: 'bash: the line stopped at its output_bytes budget of 100000'
- str(run): 98,581 characters; a marker in it: False
- run.to_str(budget=32768): 32,766 characters; its marker: ['[output truncated: 65927 characters removed, 11525 rows remaining; narrow the command or redirect it to a file]']
- is stderr's last line in that text: False
- ls /tmp as the system afterwards: success=False, rows=0

## a failing line whose stderr alone is long: `for i in $(seq 1 3); do seq 1 9000; done | wc -l; seq 1 9000 >&2; exit 3`

- the Run: success=True, exit_code=3, statuses=[(0, 0), (0,), (3,)]
- the Run holds 6 characters of stdout and 43,893 of stderr
- stderr ends: '9000'
- str(run): 43,899 characters; a marker in it: False
- run.to_str(budget=32768): 32,765 characters; its marker: ['[output truncated: 11245 characters removed, 2249 rows remaining; narrow the command or redirect it to a file]']
- is stderr's last line in that text: False
- served over MCP: 32,766 characters of text; its marker lines: ['[output truncated: 11260 characters removed, 2252 rows remaining; narrow the command or redirect it to a file]', '[exit status: 3]']
- served over MCP: stdout in structuredContent 6 characters; elided warning: {'vfs.elided': {'characters': 11260, 'rows': 2252}}
- ls /tmp as the system afterwards: success=False, rows=0

## exec through a session's handle, a tool that prints 9,000 rows

- the Run: success=True, exit_code=0, statuses=[]
- the Run holds 142,893 characters of stdout and 21 of stderr
- stderr ends: 'tool: 3 rows skipped'
- str(run): 142,914 characters; a marker in it: False
- run.to_str(budget=32768): 32,752 characters; its marker: ['[output truncated: 110229 characters removed, 6889 rows remaining]']
- is stderr's last line in that text: False
- served over MCP: 32,752 characters of text; its marker lines: ['[output truncated: 110229 characters removed, 6889 rows remaining]']
- served over MCP: stdout in structuredContent 32,685 characters; elided warning: {'vfs.elided': {'characters': 110229, 'rows': 6889}}
- ls /tmp as the system afterwards: success=False, rows=0

```
