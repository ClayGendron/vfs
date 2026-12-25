# What each verb says of a stuck mount, at `0b0dbfda`

`/fast` holds one file, `/dead` never answers a read. The probe gives up on a call after its own limit.

- ls /: NO ANSWER, nothing returned from /fast, calls on /dead=1
- ls / {'limit': 50}: NO ANSWER, nothing returned from /fast, calls on /dead=1
- ls /dead: NO ANSWER, nothing returned from /fast, calls on /dead=1
- tree /: NO ANSWER, nothing returned from /fast, calls on /dead=2
- tree / {'limit': 500}: NO ANSWER, nothing returned from /fast, calls on /dead=2
- a mount that pages itself, tree / {'limit': 500}: NO ANSWER, nothing returned from /fast, calls on /dead=2
- glob **/*.md: NO ANSWER, nothing returned from /fast, calls on /dead=1
- glob *.md {'paths': ('/fast',)}: success=True rows=['/fast/a.md'] asked=0 cancelled=0
- glob *.md {'paths': ('/dead',)}: NO ANSWER, nothing returned from /fast, calls on /dead=2
- grep hay: NO ANSWER, nothing returned from /fast, calls on /dead=1
- grep hay {'paths': ('/fast', '/dead')}: NO ANSWER, nothing returned from /fast, calls on /dead=2
- search hay: NO ANSWER, nothing returned from /fast, calls on /dead=1

## What each verb says of a stuck mount, on the trial

`/fast` holds one file, `/dead` never answers a read. The probe gives up on a call after its own limit.

- ls /, call 1: success=True rows=['/dead', '/fast'] asked=1 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- ls /, call 2: success=True rows=['/dead', '/fast'] asked=0 cancelled=0
  - vfs.unavailable.backend/warning path=/dead source=/dead 'Backend unavailable: not asked: this mount ran over its timeout on an earlier call' has retry_after_ms
- ls / {'limit': 50}, call 1: success=True rows=['/dead', '/fast'] asked=1 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- ls / {'limit': 50}, call 2: success=True rows=['/dead', '/fast'] asked=0 cancelled=0
  - vfs.unavailable.backend/warning path=/dead source=/dead 'Backend unavailable: not asked: this mount ran over its timeout on an earlier call' has retry_after_ms
- ls /dead, call 1: NO ANSWER, nothing returned from /fast, calls on /dead=1
- ls /dead, call 2: NO ANSWER, nothing returned from /fast, calls on /dead=1
- tree /, call 1: success=True rows=['/fast', '/fast/a.md', '/dead'] asked=1 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- tree /, call 2: success=True rows=['/fast', '/fast/a.md', '/dead'] asked=0 cancelled=0
  - vfs.unavailable.backend/warning path=/dead source=/dead 'Backend unavailable: not asked: this mount ran over its timeout on an earlier call' has retry_after_ms
- tree / {'limit': 500}, call 1: success=True rows=['/dead', '/fast', '/fast/a.md'] asked=1 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- tree / {'limit': 500}, call 2: success=True rows=['/dead', '/fast', '/fast/a.md'] asked=0 cancelled=0
  - vfs.unavailable.backend/warning path=/dead source=/dead 'Backend unavailable: not asked: this mount ran over its timeout on an earlier call' has retry_after_ms
- a mount that pages itself, tree / {'limit': 500}, call 1: success=True rows=['/dead', '/fast', '/fast/a.md'] asked=3 cancelled=3
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: tree was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- a mount that pages itself, tree / {'limit': 500}, call 2: success=True rows=['/dead', '/fast', '/fast/a.md'] asked=0 cancelled=0
  - vfs.unavailable.backend/warning path=/dead source=/dead 'Backend unavailable: not asked: this mount ran over its timeout on an earlier call' has retry_after_ms
- glob **/*.md, call 1: success=True rows=['/fast/a.md'] asked=2 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: glob was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- glob **/*.md, call 2: success=True rows=['/fast/a.md'] asked=1 cancelled=2
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: glob was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- glob *.md {'paths': ('/fast',)}, call 1: success=True rows=['/fast/a.md'] asked=0 cancelled=0
- glob *.md {'paths': ('/fast',)}, call 2: success=True rows=['/fast/a.md'] asked=0 cancelled=0
- glob *.md {'paths': ('/dead',)}, call 1: NO ANSWER, nothing returned from /fast, calls on /dead=1
- glob *.md {'paths': ('/dead',)}, call 2: NO ANSWER, nothing returned from /fast, calls on /dead=1
- grep hay, call 1: success=True rows=['/fast/a.md'] asked=2 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: grep was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- grep hay, call 2: success=True rows=['/fast/a.md'] asked=1 cancelled=2
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: grep was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- grep hay {'paths': ('/fast', '/dead')}, call 1: success=False rows=['/fast/a.md'] asked=3 cancelled=2
  - vfs.timeout/error path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
  - vfs.timeout/error path=/dead source=/dead 'Timed out: grep was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- grep hay {'paths': ('/fast', '/dead')}, call 2: success=False rows=['/fast/a.md'] asked=2 cancelled=3
  - vfs.timeout/error path=/dead source=/dead 'Timed out: stat was not answered within 0.5 s, the timeout of this mount, and was cancelled'
  - vfs.timeout/error path=/dead source=/dead 'Timed out: grep was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- search hay, call 1: success=True rows=['/fast/a.md'] asked=2 cancelled=1
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: search was not answered within 0.5 s, the timeout of this mount, and was cancelled'
- search hay, call 2: success=True rows=['/fast/a.md'] asked=1 cancelled=2
  - vfs.timeout/warning path=/dead source=/dead 'Timed out: search was not answered within 0.5 s, the timeout of this mount, and was cancelled'
