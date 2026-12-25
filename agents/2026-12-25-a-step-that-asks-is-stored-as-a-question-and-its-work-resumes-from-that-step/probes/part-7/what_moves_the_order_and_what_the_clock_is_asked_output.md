# Output of `what_moves_the_order_and_what_the_clock_is_asked.py`

Captured on 2026-12-25 at `0b0dbfda`, with `uv run python`, on SQLite in memory.

## The order of requests under three slices of fuel

- slice 200000: 20 requests, order as at 10,000,000: False, output equal: True
- slice 10000000: 20 requests, order as at 10,000,000: True, output equal: True
- slice 100000000: 20 requests, order as at 10,000,000: False, output equal: True

- slice 200000: 11 requests, order as at 10,000,000: False, output equal: True
- slice 10000000: 11 requests, order as at 10,000,000: True, output equal: True
- slice 100000000: 11 requests, order as at 10,000,000: False, output equal: True

## The clock

- ('value', 'clock')
- ('execute', 'the whole bound')
- ('value', 'clock')
- ('value', 'clock')
- ('execute', 'the whole bound')
- ('value', 'clock')
- ('value', 'clock')
- ('execute', 'less than the bound')
- ('value', 'clock')

## A step a policy denies, inside a line

- `echo x > /shut/a`: 1, `bash: line 1: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `cat /shut/a`: 1, `cat: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `cp /w/a /shut/b`: 1, `cp: cannot stat '/shut/b': Permission denied`, kept ['vfs.permission_denied.policy']
- `mv /w/a /shut/b`: 1, `mv: cannot stat '/shut/b': Permission denied`, kept ['vfs.permission_denied.policy']
- `rm /shut/a`: 1, `rm: cannot remove '/shut/a': Permission denied`, kept ['vfs.permission_denied.policy']
- `mkdir /shut/d`: 1, `mkdir: cannot create directory ‘/shut/d’: Permission denied`, kept ['vfs.permission_denied.policy']
- `touch /shut/n`: 1, `touch: cannot touch '/shut/n': Permission denied`, kept ['vfs.permission_denied.policy']
- `echo x | tee /shut/a`: 1, `tee: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `ls /shut`: 2, `ls: cannot access '/shut': Permission denied`, kept ['vfs.permission_denied.policy']
- `sed -i s/o/0/ /shut/a`: 2, `sed: can't read /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `chmod +x /shut/a`: 1, `chmod: changing permissions of '/shut/a': Operation not permitted`, kept ['vfs.permission_denied.policy']
- `edit /shut/a one two`: 1, `edit: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `cd /shut`: 1, `bash: line 1: cd: /shut: Permission denied`, kept ['vfs.permission_denied.policy']
- `bash /shut/a`: 126, `bash: line 1: bash: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
- `/shut/a`: 126, `bash: line 1: /shut/a: Permission denied`, kept ['vfs.permission_denied.policy']
