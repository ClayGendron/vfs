# Output of the probe of what a host tool answers a caller with no name on every route

Run on 2026-12-17 on the work branch at `62ca90b0`, Python 3.13, in memory.

## no posture set
- `shout --help`: status 0, stdout 'Print a word in capitals.\n\nUsage: shout [options]\nInput: bound to the one required argument the words leave unset, where it is text, base64, an array or an object.\n\nArguments:\n  --text  string  default "hi"\n\nInput schema:\n{"additionalProperties":false,"properties":{"text":{"default":"hi","type":"string"}},"type":"object"}\n\nOutput schema:\n{"type":"string"}\n', stderr ''
- `/bin/shout --help`: status 0, stdout 'Print a word in capitals.\n\nUsage: shout [options]\nInput: bound to the one required argument the words leave unset, where it is text, base64, an array or an object.\n\nArguments:\n  --text  string  default "hi"\n\nInput schema:\n{"additionalProperties":false,"properties":{"text":{"default":"hi","type":"string"}},"type":"object"}\n\nOutput schema:\n{"type":"string"}\n', stderr ''
- `type shout`: status 0, stdout 'shout is /bin/shout\n', stderr ''
- `command -v shout`: status 0, stdout '/bin/shout\n', stderr ''
- `which shout`: status 0, stdout '/bin/shout\n', stderr ''
- `help shout`: status 1, stdout '', stderr "bash: line 1: help: no help topics match `shout'.  Try `help' to list the builtins."
- `xargs shout </dev/null`: status 0, stdout 'HI', stderr ''
- `env shout`: status 0, stdout 'HI', stderr ''
- `exec /bin/shout` as no name: status 2, errors ['vfs.invalid']
- `exec /bin/grep` as no name: status 127, errors ['vfs.not_found']
- `exec /bin/shout` as alice: status 2, errors ['vfs.invalid']
- `exec /bin/grep` as alice: status 127, errors ['vfs.not_found']

## a posture of read at /
- `shout --help`: status 126, stdout '', stderr 'bash: line 1: shout: Permission denied'
- `/bin/shout --help`: status 126, stdout '', stderr 'bash: line 1: /bin/shout: Permission denied'
- `type shout`: status 1, stdout '', stderr 'bash: line 1: type: shout: not found'
- `command -v shout`: status 1, stdout '', stderr ''
- `which shout`: status 1, stdout '', stderr ''
- `help shout`: status 1, stdout '', stderr "bash: line 1: help: no help topics match `shout'.  Try `help' to list the builtins."
- `xargs shout </dev/null`: status 126, stdout '', stderr 'xargs: failed to run command ‘shout’: Permission denied'
- `env shout`: status 126, stdout '', stderr 'env: ‘shout’: Permission denied'
- `exec /bin/shout` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/grep` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/shout` as alice: status 126, errors ['vfs.permission_denied']
- `exec /bin/grep` as alice: status 127, errors ['vfs.not_found']

## a posture of list at /
- `shout --help`: status 126, stdout '', stderr 'bash: line 1: shout: Permission denied'
- `/bin/shout --help`: status 126, stdout '', stderr 'bash: line 1: /bin/shout: Permission denied'
- `type shout`: status 1, stdout '', stderr 'bash: line 1: type: shout: not found'
- `command -v shout`: status 1, stdout '', stderr ''
- `which shout`: status 1, stdout '', stderr ''
- `help shout`: status 1, stdout '', stderr "bash: line 1: help: no help topics match `shout'.  Try `help' to list the builtins."
- `xargs shout </dev/null`: status 126, stdout '', stderr 'xargs: failed to run command ‘shout’: Permission denied'
- `env shout`: status 126, stdout '', stderr 'env: ‘shout’: Permission denied'
- `exec /bin/shout` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/grep` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/shout` as alice: status 126, errors ['vfs.permission_denied']
- `exec /bin/grep` as alice: status 127, errors ['vfs.not_found']

## a posture of none at /
- `shout --help`: status 127, stdout '', stderr 'bash: line 1: shout: command not found'
- `/bin/shout --help`: status 127, stdout '', stderr 'bash: line 1: /bin/shout: No such file or directory'
- `type shout`: status 1, stdout '', stderr 'bash: line 1: type: shout: not found'
- `command -v shout`: status 1, stdout '', stderr ''
- `which shout`: status 1, stdout '', stderr ''
- `help shout`: status 1, stdout '', stderr "bash: line 1: help: no help topics match `shout'.  Try `help' to list the builtins."
- `xargs shout </dev/null`: status 127, stdout '', stderr 'xargs: failed to run command ‘shout’: No such file or directory'
- `env shout`: status 127, stdout '', stderr 'env: ‘shout’: No such file or directory'
- `exec /bin/shout` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/grep` as no name: status 126, errors ['vfs.unauthenticated']
- `exec /bin/shout` as alice: status 127, errors ['vfs.not_found']
- `exec /bin/grep` as alice: status 127, errors ['vfs.not_found']

