# Probe outputs against `dev` at `4cfbc4a`

Executed on 2026-12-10 in `/home/antigravity/ClayGendron/vfs` on branch `specs/policy-part-1-and-mcp-serving` (branched off `dev` at `4cfbc4a`, post PR #125 and PR #127) with `uv run python` (CPython 3.13.18, `mcp-types` 2.3.0, SQLite in-memory storage).

## 1. `probes/live_shell_post_pr127.py`

Command: `timeout 30 uv run python agents/2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/probes/live_shell_post_pr127.py` (exit 0).

```text
=== 1. Signatures & constants on dev@4cfbc4a ===
AsyncVirtualFileSystem.cli: (self, line: 'str', *, cwd: 'str' = '/', stdin: 'bytes' = b'', limits: 'Mapping[str, int] | None' = None, authority: 'Authority | None' = None) -> 'Run'
shell.host.run_cli: (fs: 'Router', line: 'str', authority: 'Authority', lines: 'RouterLines', *, limits: 'Mapping[str, int] | None' = None, cwd: 'str' = '/', stdin: 'bytes' = b'') -> 'Run'
shell.host.run_line: (fs: 'Router', line: 'str', authority: 'Authority', *, cwd: 'str' = '/', stdin: 'bytes' = b'', env: 'Sequence[tuple[str, str]]' = (('HOME', '/'), ('PATH', '/usr/bin:/bin'), ('LC_ALL', 'C.UTF-8'), ('TZ', 'UTC')), limits: 'Mapping[str, int] | None' = None, fuel: 'int | None' = None, deadline: 'Deadline | None' = None, turns: 'asyncio.Semaphore | None' = None) -> 'Run'
ShellBudgets fields: ('memory_bytes', 'loop_iterations', 'function_depth', 'nesting', 'slice', 'output_bytes', 'verb_calls', 'source_bytes', 'tokens', 'depth', 'pipeline_stages', 'fuel_slice', 'module_memory_bytes', 'fuel', 'lines')
HOST_BUDGETS: ['depth', 'fuel', 'fuel_slice', 'function_depth', 'lines', 'loop_iterations', 'memory_bytes', 'module_memory_bytes', 'nesting', 'output_bytes', 'pipeline_stages', 'slice', 'source_bytes', 'tokens', 'verb_calls']
LOWERABLE: ['depth', 'fuel', 'fuel_slice', 'function_depth', 'loop_iterations', 'memory_bytes', 'nesting', 'output_bytes', 'pipeline_stages', 'slice', 'source_bytes', 'tokens', 'verb_calls']
WALL_TIME_BUDGET: 10.0
DEADLINE_SECONDS: 30.0
_BODY columns: ['content', 'content_hash', 'data']
DEVELOPER_OPS: ['add_member', 'destroy', 'remove_member', 'set_posture']
DEVELOPER_VERBS: ('destroy', 'set_posture', 'add_member', 'remove_member', 'add_mount', 'remove_mount', 'update_mount', 'install_extensions')
PNG_68 len: 68

=== 2. Core cli verdicts & error kinds ===
[false] success=True exit=1 statuses=((1,),) kinds=[]
  stdout='' stderr=''
  mcp is_error=False text='[exit status: 1]'
[grep nomatch] success=True exit=1 statuses=((1,),) kinds=[]
  stdout='' stderr=''
  mcp is_error=False text='[exit status: 1]'
[exit 124] success=True exit=124 statuses=((124,),) kinds=[]
  stdout='' stderr=''
  mcp is_error=False text='[exit status: 124]'
[syntax error] success=False exit=2 statuses=() kinds=[('vfs.invalid.syntax', 'error', {'line': 1, 'column': 15, 'offset': 14, 'expected': ['<command>'], 'incomplete': True, 'text': 'for x in a; do', 'caret': 14})]
  stdout='' stderr='bash: line 1: syntax error: unexpected end of file\n'
  mcp is_error=True text='bash: line 1: syntax error: unexpected end of file\n\nERROR: Does not parse: syntax error: unexpected end of file — Fix the line where the caret points; the parser names what it expected there. (retry: never)\nfor x in a; do\n              ^\n[exit status: 2]'
[syntax paren] success=False exit=2 statuses=() kinds=[('vfs.invalid.syntax', 'error', {'line': 1, 'column': 6, 'offset': 5, 'expected': ['<end of command>'], 'incomplete': False, 'text': 'echo )', 'caret': 5})]
  stdout='' stderr="bash: line 1: syntax error near unexpected token `)'\n"
  mcp is_error=True text="bash: line 1: syntax error near unexpected token `)'\n\nERROR: Does not parse: syntax error near unexpected token `)' — Fix the line where the caret points; the parser names what it expected there. (retry: never)\necho )\n     ^\n[exit status: 2]"
[refused eval] success=False exit=2 statuses=() kinds=[('vfs.unsupported', 'error', {'line': 1, 'column': 1, 'offset': 0, 'construct': 'eval', 'reason': 'dynamic evaluation: a line is parsed whole before it runs', 'text': 'eval echo hi', 'caret': 0})]
  stdout='' stderr='bash: line 1: eval: dynamic evaluation: a line is parsed whole before it runs\n'
  mcp is_error=True text='bash: line 1: eval: dynamic evaluation: a line is parsed whole before it runs\n\nERROR: Unsupported: eval: dynamic evaluation: a line is parsed whole before it runs — This mount does not support the verb; target a mount that does. (retry: never)\neval echo hi\n^\n[exit status: 2]'
[destroy literal] success=True exit=127 statuses=((127,),) kinds=[('vfs.unrecognized', 'warning', None)]
  stdout='' stderr="bash: line 1: destroy: command not found; destroy is a developer's verb, left off the tools a line is given\n"
  mcp is_error=False text="bash: line 1: destroy: command not found; destroy is a developer's verb, left off the tools a line is given\n\nWARNING: Unrecognized verb: destroy: command not found; destroy is a developer's verb, left off the tools a line is given — Check the verb name against this server's advertised tools. (retry: never)\n[exit status: 127]"
[destroy expanded] success=True exit=127 statuses=((0,), (127,)) kinds=[('vfs.unrecognized', 'warning', None)]
  stdout='' stderr="bash: line 1: destroy: command not found; destroy is a developer's verb, left off the tools a line is given\n"
  mcp is_error=False text="bash: line 1: destroy: command not found; destroy is a developer's verb, left off the tools a line is given\n\nWARNING: Unrecognized verb: destroy: command not found; destroy is a developer's verb, left off the tools a line is given — Check the verb name against this server's advertised tools. (retry: never)\n[exit status: 127]"
[destroy function] success=True exit=0 statuses=((0,),) kinds=[]
  stdout='local_fn\n' stderr=''
  mcp is_error=False text='local_fn\n'
[sweep literal] success=True exit=127 statuses=((127,),) kinds=[]
  stdout='' stderr='bash: line 1: sweep: command not found\n'
  mcp is_error=False text='bash: line 1: sweep: command not found\n[exit status: 127]'
[missing pipe] success=True exit=0 statuses=((1, 0),) kinds=[('vfs.not_found', 'warning', None)]
  stdout='0\n' stderr='cat: /notes/nope: No such file or directory\n'
  mcp is_error=False text='0\ncat: /notes/nope: No such file or directory\n\nWARNING /notes/nope: Not found — Check the path with ls or glob, or create the entry first. (retry: never)'

=== 3. Fresh state & relative cwd ===
call1: /notes call2: '/\nFOO=unset\n' rel_cwd: 'hello world\n'

=== 4. Binary cat, pipe to wc -c, and unauthorized cat ===
cat pixel.png: success=True exit=0 reads=[('/notes/pixel.png', frozenset({'content_hash', 'data', 'content'}))] stdout_first4='PNG' len=67 errors=0
cat pixel.png | wc -c: success=True exit=0 reads=[('/notes/pixel.png', frozenset({'content_hash', 'data', 'content'}))] stdout='68\n'
unauth cat: success=True exit=1 stdout='' stderr='cat: /secret/hidden.png: No such file or directory\n' kinds=['vfs.not_found']
missing cat: success=True exit=1 stdout='' stderr='cat: /secret/does_not_exist.png: No such file or directory\n' kinds=['vfs.not_found']

=== 5. rm routes to delete and keeps file restorable ===
rm: success=True exit=0 delete_calls=1 destroy_calls=0 restored=True

=== 6. Deadlines & deadline_ms gap ===
fs.cli(limits=deadline_ms): success=False exit=2 err=[('vfs.invalid', 'Invalid: no such budget, or no count: deadline_ms; the budgets are depth, fuel, fuel_slice, function_depth, loop_iterations, memory_bytes, nesting, output_bytes, pipeline_stages, slice, source_bytes, tokens, verb_calls')]
run_line(expired): success=False exit=124 err=[('vfs.timeout', "Timed out: the line's deadline passed")]
run_line(sleep 5, 50ms): success=False exit=124 err=[('vfs.timeout', "Timed out: the line's deadline passed")]
run_line(queued, 20ms): success=False exit=124 err=[('vfs.timeout', "Timed out: the line's deadline passed")]
```

## 2. `probes/wire_cli_and_revisions.py`

Command: `timeout 30 uv run python agents/2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/probes/wire_cli_and_revisions.py` (exit 0).

```text
=== 1. Input validation matrix ===
  REJECT non-dict             -> exit=2 kind=vfs.invalid msg=Invalid: arguments must be a JSON object
  REJECT missing line         -> exit=2 kind=vfs.invalid msg=Invalid: missing required argument: line
  REJECT null line            -> exit=2 kind=vfs.invalid msg=Invalid: line must be a valid Unicode string
  REJECT int line             -> exit=2 kind=vfs.invalid msg=Invalid: line must be a valid Unicode string
  REJECT surrogate line       -> exit=2 kind=vfs.invalid msg=Invalid: line must be a valid Unicode string
  REJECT extra command        -> exit=2 kind=vfs.invalid msg=Invalid: unknown argument(s): command
  REJECT extra argv           -> exit=2 kind=vfs.invalid msg=Invalid: unknown argument(s): argv
  REJECT extra authority      -> exit=2 kind=vfs.invalid msg=Invalid: unknown argument(s): authority
  REJECT extra workdir        -> exit=2 kind=vfs.invalid msg=Invalid: unknown argument(s): workdir
  REJECT extra session        -> exit=2 kind=vfs.invalid msg=Invalid: unknown argument(s): session
  REJECT null cwd             -> exit=2 kind=vfs.invalid msg=Invalid: cwd must be a valid Unicode string
  REJECT bad cwd control      -> exit=2 kind=vfs.invalid msg=Invalid: invalid cwd: Path contains null bytes
  REJECT null timeout         -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  REJECT bool timeout True    -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  REJECT bool timeout False   -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  REJECT float timeout        -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  REJECT zero timeout         -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  REJECT negative timeout     -> exit=2 kind=vfs.invalid msg=Invalid: timeout_ms must be a positive integer
  ACCEPT empty line           -> cwd='/' timeout_ms_type=NoneType
  ACCEPT multiline            -> cwd='/' timeout_ms_type=NoneType
  ACCEPT relative cwd         -> cwd='/notes' timeout_ms_type=NoneType
  ACCEPT huge timeout         -> cwd='/' timeout_ms_type=int

=== 2. Integer deadline tightening ===
  All 8 tightening cases exact (including 10**1000 without float overflow).

=== 3. 5-revision serialization via mcp_types ===
  revision 2024-11-05: all 5 replies validated cleanly
  revision 2025-03-26: all 5 replies validated cleanly
  revision 2025-06-18: all 5 replies validated cleanly
  revision 2025-11-25: all 5 replies validated cleanly
  revision 2026-07-28: all 5 replies validated cleanly

=== 4. Inspect syntax error wire text on dev@4cfbc4a ===
  syntax_2 wire text:
bash: line 1: syntax error near unexpected token `)'

ERROR: Does not parse: syntax error near unexpected token `)' — Fix the line where the caret points; the parser names what it expected there. (retry: never)
echo )
     ^
[exit status: 2]
  syntax_2 structured errors: [{'kind': 'vfs.invalid.syntax', 'message': "Does not parse: syntax error near unexpected token `)'", 'severity': 'error', 'data': {'line': 1, 'column': 6, 'offset': 5, 'expected': ['<end of command>'], 'incomplete': False, 'text': 'echo )', 'caret': 5}, 'retryable': False}]

=== 5. Tool descriptor & terminal ImageContent across all 5 revisions ===
  All 5 revisions validated tools/list (cli) and [TextContent, ImageContent] reply.
```

## 3. `probes/terminal_capture_prototype.py`

Command: `timeout 30 uv run python agents/2026-11-25-the-cli-tool-runs-one-shell-line-per-call-at-the-wire/probes/terminal_capture_prototype.py` (exit 0).

```text
=== 1. Exact 68-byte limit (post-open replacement immunity) ===
  read_count=1 version=1 vid=22b465da9a5aef316fcf len(data)=68
  mime_type='image/png' size_bytes=68 rendered_stdout='prefix line\n[binary /notes/pixel.png image/png 68B v1]\n'
=== 2. 67-byte limit (metadata-only fallback) ===
  read_count=1 data=None populated=['content', 'content_hash', 'kind', 'mime_type', 'path', 'size_bytes', 'source', 'version', 'vid']
  rendered_stdout='[binary /notes/pixel2.png image/png 68B v1]\n'
=== 3. Non-terminal span fallback ===
  captured=None fallback_tail='B`trailing'
=== 4. Text file retains plain stdout ===
  source='text' captured=None out='hello\n'
```
