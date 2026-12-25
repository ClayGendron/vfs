# What a line says of a stuck mount, at `0b0dbfda`

- `echo warm`, so that the shell has started: exit=0
- `grep -r hay /fast /dead` with 10 s: exit=124 errors=['vfs.timeout']
  - names /fast: False, says after: False
  - stderr: ''
- `grep -r hay /` with 10 s: exit=124 errors=['vfs.timeout']
  - names /fast: False, says after: False
  - stderr: ''
- `ls /` with 10 s: exit=124 errors=['vfs.timeout']
  - names /fast: False, says after: False
  - stderr: ''
- `grep -r hay / ; echo after` with 10 s: exit=124 errors=['vfs.timeout']
  - names /fast: False, says after: False
  - stderr: ''

## What a line says of a stuck mount, on the trial

- `echo warm`, so that the shell has started: exit=0
- `grep -r hay /fast /dead` with 10 s: exit=124 errors=['vfs.timeout']
  - names /fast: False, says after: False
  - stderr: ''
- `grep -r hay /` with 10 s: exit=0 errors=['vfs.timeout']
  - names /fast: True, says after: False
  - stderr: 'grep: /dead: warning: grep was not answered within 8.5 s, the time the line had left for it, and was cancelled\n'
- `ls /` with 10 s: exit=0 errors=['vfs.timeout']
  - names /fast: True, says after: False
  - stderr: ''
- `grep -r hay / ; echo after` with 10 s: exit=0 errors=['vfs.timeout']
  - names /fast: True, says after: True
  - stderr: 'grep: /dead: warning: grep was not answered within 8.9 s, the time the line had left for it, and was cancelled\n'
