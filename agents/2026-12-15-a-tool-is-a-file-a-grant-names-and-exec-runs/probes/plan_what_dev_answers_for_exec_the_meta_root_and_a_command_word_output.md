# Output of `plan_what_dev_answers_for_exec_the_meta_root_and_a_command_word.py`

Run on 2026-12-15 on the branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `a609be6d`, whose `src/` and `crates/` equal `dev` at `c279eb26`, with `uv run --no-sync python <the probe>` from the repository root, on the default in-memory file system. Every section but the last was also run at `ebe16525`, whose `src/` and `crates/` equal `dev` at `f1693f56`, and gave the same output in every line.

```
## The set-up: a directory ann may write, a script with the executable bit, and one deleted file

- mkdir /work as the system: success=True, rows=[('/work', 'directory')]
- grant ann read_write at /work: success=True
- write /work/s.sh as ann: success=True, rows=[('/work/s.sh', 'file')]
- write /work/s.py as ann: success=True, rows=[('/work/s.py', 'file')]
- chmod /work/s.sh executable as ann: success=True, rows=[('/work/s.sh', 'file')]
- write /work/gone.txt as ann: success=True, rows=[('/work/gone.txt', 'file')]
- delete /work/gone.txt as ann: success=True, rows=[('/work/gone.txt', 'file')]

## What is listed at the root, at `/.vfs` and beneath it

- ls / as the system: success=True, rows=[('/work', 'directory')]
- ls /.vfs as the system: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/trash as the system: success=True, rows=[('/.vfs/trash/work/gone.txt', 'file')]
- ls /.vfs/bin as the system: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/mcp as the system: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/skills as the system: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.agents as the system: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs as the system: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs/bin as the system: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs/bin/word_count as the system: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.agents as the system: success=False, kinds=['vfs.not_found'], rows=[]
- ls / as ann: success=True, rows=[('/work', 'directory')]
- ls /.vfs as ann: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/trash as ann: success=True, rows=[('/.vfs/trash/work/gone.txt', 'file')]
- ls /.vfs/bin as ann: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/mcp as ann: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.vfs/skills as ann: success=False, kinds=['vfs.not_found'], rows=[]
- ls /.agents as ann: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs as ann: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs/bin as ann: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.vfs/bin/word_count as ann: success=False, kinds=['vfs.not_found'], rows=[]
- stat /.agents as ann: success=False, kinds=['vfs.not_found'], rows=[]

## What a write beneath `/.vfs` and a write beneath `/.agents` are told, as the system

- write /.vfs/bin/word_count: success=False, kinds=['vfs.invalid'], rows=[]
- write /.vfs/mcp/maps/tools/geocode: success=False, kinds=['vfs.invalid'], rows=[]
- write /.agents/tools/word_count/TOOL.md: success=False, kinds=['vfs.not_found'], rows=[]

## What `exec` answers where no storage serves it

- exec /.vfs/bin/word_count as ann: success=False, kinds=['vfs.unsupported'], exit_code=126, stdout='', stderr=''
- exec /.vfs/bin/word_count as the system: success=False, kinds=['vfs.unsupported'], exit_code=126, stdout='', stderr=''
- exec /work/s.sh (stored, executable) as ann: success=False, kinds=['vfs.unsupported'], exit_code=126, stdout='', stderr=''
- exec /work/missing as ann: success=False, kinds=['vfs.unsupported'], exit_code=126, stdout='', stderr=''
- exec with words and an object together: success=False, kinds=['vfs.invalid'], exit_code=2, stdout='', stderr=''
- the policy was shown 0 ExecStep(s) for those calls

## Who a storage that serves `exec` admits, mounted at `/legacy` with the root posture `none`

- exec /legacy/paint as bob, who holds no grant: success=True, exit_code=0, stdout='ran\n', stderr=''
- exec /legacy/paint as a caller with no name: success=True, exit_code=0, stdout='ran\n', stderr=''
- the storage was sent 2 call(s); the first: path='/paint', args=('--x', '1'), stdin=b'in', cwd='/'
- the policy was shown 2 ExecStep(s)

## What a line does with a command word, as ann in `/work`

- `echo $PATH`: exit_code=0, stdout='/usr/bin:/bin\n', stderr=''
- `type grep; command -v grep; which grep`: exit_code=1, stdout='grep is a shell builtin\ngrep\n', stderr=''
- `type word_count`: exit_code=1, stdout='', stderr='bash: line 1: type: word_count: not found\n'
- `word_count 'two words'`: exit_code=127, stdout='', stderr='bash: line 1: word_count: command not found\n'
- `./s.sh`: exit_code=127, stdout='', stderr='bash: line 1: ./s.sh: No such file or directory\n'
- `/work/s.sh`: exit_code=127, stdout='', stderr='bash: line 1: /work/s.sh: No such file or directory\n'
- `bash s.sh`: exit_code=127, stdout='', stderr='bash: line 1: bash: command not found\n'
- `sh s.sh`: exit_code=127, stdout='', stderr='bash: line 1: sh: command not found\n'
- `python3 s.py`: exit_code=127, stdout='', stderr='bash: line 1: python3: command not found; vfs runs no interpreter inside a line\n'
- `PATH=/work:$PATH; s.sh`: exit_code=127, stdout='', stderr='bash: line 1: s.sh: command not found\n'
- `hash; hash -t grep`: exit_code=0, stdout='', stderr=''
- `help exec | head -n 2`: exit_code=0, stdout='Usage: exec [-cl] [-a name] [command [argument ...]] [redirection ...]\nRefused by this shell: process replacement has no meaning inside one call.\n', stderr=''
- `ls -l /work/s.sh`: exit_code=0, stdout='-rwxrwxrwx file      /work/s.sh\n', stderr=''

## Which verbs the list served at `/mcp/verbs` holds for a storage that serves `exec` and for one that does not

- capabilities read, stat, ls, exec: ['exec', 'ls', 'read', 'stat']
- capabilities read, stat, ls: ['ls', 'read', 'stat']

## Which names of the tool work exist

- exported from vfs: []
- not exported from vfs: ['tool', 'Tool', 'ToolError', 'ToolContext', 'AsyncToolContext', 'Credential', 'CredentialResolver']
- methods the router has: []
- methods the router lacks: ['add_tool', 'remove_tool', 'add_mcp', 'remove_mcp']
- the root storage has holds: True, admits: True, holds_all: False

## What a caller holds at `/.vfs/bin/publish`, a path with no row, on a file system of its own

- on a default file system: ann=read_write, bob=read_write, no name=read_write
- after set_posture / none (success=True): ann=none, bob=none, no name=none
- after set_posture /.vfs/bin read (success=True): ann=read, bob=read, no name=read
- after grant ann contribute at the tool's path (success=True): ann=contribute, bob=read, no name=read
```
