# What the first review found, on the amended trial

## H1: a long call of a live mount, whose root answers at once, with a timeout of 1 s

- `glob` with glob stuck: ['vfs.timeout'], sent={'glob': 1, 'root stat': 1}, marked=False
  - the next caller: ls errors=[]; the same call was sent: True, ['vfs.timeout']
- `grep` with grep stuck: ['vfs.timeout'], sent={'grep': 1, 'root stat': 1}, marked=False
  - the next caller: ls errors=[]; the same call was sent: True, ['vfs.timeout']
- `search` with search stuck: ['vfs.timeout'], sent={'search': 1, 'root stat': 1}, marked=False
  - the next caller: ls errors=[]; the same call was sent: True, ['vfs.timeout']
- `tree` with tree stuck: ['vfs.timeout'], sent={'tree': 1, 'root stat': 1}, marked=False
  - the next caller: ls errors=[]; the same call was sent: True, ['vfs.timeout']
- `grep` with named stat stuck: ['vfs.timeout'], sent={'named stat': 1, 'grep': 1, 'root stat': 1}, marked=False
  - the next caller: ls errors=[]; the same call was sent: True, ['vfs.timeout']

## H1: ten greps cut by a line of 2 s over a dead mount whose timeout is 3 s

- the ten: ['vfs.timeout'], sent={'grep': 10, 'root stat': 1}, marked=False
- the check saw a line's deadline and a row ceiling: [(False, None)]
- after the check has run its timeout: marked=True, checks out=0
- the next grep: ['vfs.unavailable.backend'], sent={}

## L1 and decision 7: a mark that is due, with a timeout of 1 s

- ten greps at once, still dead, with a timeout of 3 s: ['vfs.unavailable.backend'], sent={'root stat': 1}, marked=True, checks still out=1
- one grep, the mount is well again: rows=['/fast/a.md', '/m/a.md'], [], sent={'root stat': 1, 'grep': 1}, marked=False
- its caller is cancelled while the check is out: cancelled=True, checks out=1
  - the root then answers: marked=False, the next caller [], rows=2
- a grep that runs long over a mount that is well again: ['vfs.timeout'], marked=False

## M1: two searches in one line of 30 s; `/live` takes 1.5 s, `/m` is dead, its timeout is 40 s

- the first line: exit=1, rows before and after `second`: True and False
  - stderr: 'grep: /m: warning: grep was not answered within 17.8 s, the time the line had left for it, and was cancelled\ngrep: /live: warning: grep was not answered within 0.5 s, the time the line had left for it, and was cancelled\ngrep: /m: warning: grep was not answered within 0.5 s, the time the line had left for it, and was cancelled\n'
  - records=[('/m', 'vfs.timeout'), ('/live', 'vfs.timeout'), ('/m', 'vfs.timeout')], marked=[]
- the same line after the check: exit=0, rows before and after `second`: True and True
  - stderr: 'grep: /m: warning: Input/output error\ngrep: /m: warning: Input/output error\n'
  - records=[('/m', 'vfs.unavailable.backend')], marked=['/m']

## A check that is out when the mount goes or the file system closes

- close: checks out before=1, cancelled=[True], late calls left=0, marks=0
- remove_mount: checks out before=1, cancelled=[True], late calls left=0, marks=0
- update_mount: checks out before=1, cancelled=[True], late calls left=0, marks=0

## A storage that declares no `stat`

- grep: ['vfs.timeout'], marked=False, checks out=0
- grep: ['vfs.timeout'], marked=False, checks out=0
