# Output of the probe for the root layout of part 2

Run on 2026-12-15 on the work branch at `edf6924b`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, with `uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_2_what_the_root_answers_today_at_the_names_the_layout_reserves.py`, on Python 3.13 and the default in-memory SQLite storage. `dev` moved to `29591618` the same day and reserves `/tmp` there. Run again on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`: every line was printed as below but `ls /` as ann, a named caller through no session, which no longer prints `tmp` and is given as that run printed it.

## Each reserved name, before anything is stored there

- ls / as the system: success=True, paths=['/data']
- stat /bin: success=False, errors=[('vfs.not_found', '/bin', 'Not found')], paths=[]
- stat /mcp: success=False, errors=[('vfs.not_found', '/mcp', 'Not found')], paths=[]
- stat /trash: success=False, errors=[('vfs.not_found', '/trash', 'Not found')], paths=[]
- stat /dev: success=False, errors=[('vfs.not_found', '/dev', 'Not found')], paths=[]
- stat /tmp: success=False, errors=[('vfs.not_found', '/tmp', 'Not found')], paths=[]
- stat /home: success=False, errors=[('vfs.not_found', '/home', 'Not found')], paths=[]
- stat /proc: success=False, errors=[('vfs.not_found', '/proc', 'Not found')], paths=[]

## Each reserved name, as a place to write

- write /bin/x.md with parents: success=True, paths=['/bin/x.md']
- write /mcp/x.md with parents: success=True, paths=['/mcp/x.md']
- write /trash/x.md with parents: success=True, paths=['/trash/x.md']
- write /dev/x.md with parents: success=True, paths=['/dev/x.md']
- write /tmp/x.md with parents: success=True, paths=['/tmp/x.md']
- write /home/x.md with parents: success=True, paths=['/home/x.md']
- write /proc/x.md with parents: success=True, paths=['/proc/x.md']
- ls / afterwards: success=True, paths=['/bin', '/data', '/dev', '/home', '/mcp', '/proc', '/tmp', '/trash']
- write /data/bin/x.md with parents: success=True, paths=['/data/bin/x.md']
- write /data/trash/x.md with parents: success=True, paths=['/data/trash/x.md']
- write /.vfs/x.md with parents: success=False, errors=[('vfs.invalid', '/.vfs/x.md', "Invalid: Cannot mutate beneath the reserved tree '/.vfs'")], paths=[]
- write /data/.vfs/x.md with parents: success=False, errors=[('vfs.invalid', '/data/.vfs/x.md', "Invalid: Cannot mutate beneath the reserved tree '/.vfs'")], paths=[]
- write /docs/.vfs/x.md with parents: success=True, paths=['/docs/.vfs/x.md']

wrote three files: success=True

## How a deleted file of each mount is addressed

- delete /docs/a.md: success=True, paths=['/docs/a.md']
- delete /data/c.md: success=True, paths=['/data/c.md']
- delete /data/deep/d.md: success=True, paths=['/data/deep/d.md']
- ls /.vfs/trash: success=True, paths=['/.vfs/trash/docs/a.md']
- ls /data/.vfs/trash: success=True, paths=['/data/.vfs/trash/c.md', '/data/.vfs/trash/deep/d.md']
- ls /.vfs/trash/data: success=False, errors=[('vfs.not_found', '/.vfs/trash/data', 'Not found')], paths=[]
- ls /.vfs: success=False, errors=[('vfs.not_found', '/.vfs', 'Not found')], paths=[]
- ls /data/.vfs: success=False, errors=[('vfs.not_found', '/data/.vfs', 'Not found')], paths=[]
- stat /.vfs/trash/docs/a.md: success=True, paths=['/.vfs/trash/docs/a.md']
- stat /data/.vfs/trash/c.md: success=True, paths=['/data/.vfs/trash/c.md']
- stat /.vfs/trash/data/c.md: success=False, errors=[('vfs.not_found', '/.vfs/trash/data', 'Not found')], paths=[]
- glob **/*.md scoped to None: success=True, paths=['/bin/x.md', '/dev/x.md', '/docs/.vfs/x.md', '/home/x.md', '/mcp/x.md', '/proc/x.md', '/tmp/x.md', '/trash/x.md', '/data/bin/x.md', '/data/trash/x.md']
- glob **/*.md scoped to ('/.vfs/trash',): success=True, paths=['/.vfs/trash/docs/a.md']
- glob **/*.md scoped to ('/data/.vfs/trash',): success=True, paths=['/data/.vfs/trash/c.md', '/data/.vfs/trash/deep/d.md']
- glob **/*.md scoped to ('/.vfs/trash', '/data/.vfs/trash'): success=True, paths=['/.vfs/trash/docs/a.md', '/data/.vfs/trash/c.md', '/data/.vfs/trash/deep/d.md']
- restore /data/.vfs/trash/c.md: success=True, paths=['/data/c.md']
- destroy with no path: success=True, paths=[]
- ls /.vfs/trash after it: success=True, paths=['/.vfs/trash/docs/a.md']
- ls /data/.vfs/trash after it: success=True, paths=['/data/.vfs/trash/deep/d.md']

## A mutation at a directory that holds a mount

- add_mount at /top/inner: None
- ls /top: success=True, paths=['/top/e.md', '/top/inner']
- delete /top, cascade: success=False, errors=[('vfs.busy', '/top', 'Busy: a mount point, or contains one; unmount first')], paths=[]
- stat /top/inner/f.md afterwards: success=True, paths=['/top/inner/f.md']
- stat /top/e.md afterwards: success=True, paths=['/top/e.md']

## Whether a path's length is counted inside its mount or from the root

- MAX_PATH_LENGTH=1024, MAX_STORED_PATH_LENGTH=1013
- write of a path of 1013 bytes beneath /data, 1008 inside the mount: success=True, errors=[]
- write of a path of 1014 bytes beneath /data, 1009 inside the mount: success=False, errors=[('vfs.invalid', "Invalid: Path too long to store (max 1013 bytes, reserving '/.vfs/trash')")]
- write of a path of 1018 bytes beneath /data, 1013 inside the mount: success=False, errors=[('vfs.invalid', "Invalid: Path too long to store (max 1013 bytes, reserving '/.vfs/trash')")]

## What a line knows of /dev, HOME and PATH

- `echo $HOME; echo $PATH; pwd` as ann: status=0, stdout='/\n/usr/bin:/bin\n/\n', stderr=''
- `cd ~ && pwd` as ann: status=0, stdout='/\n', stderr=''
- `echo hidden > /dev/null; echo $?` as ann: status=0, stdout='0\n', stderr=''
- `cat < /dev/stdin` as ann: status=0, stdout='given\n', stderr=''
- `cat /dev/null; echo $?` as ann: status=0, stdout='0\n', stderr=''
- `ls /dev` as ann: status=0, stdout='x.md\n', stderr=''
- `echo out > /dev/stdout; echo err > /dev/stderr` as ann: status=0, stdout='out\n', stderr='err\n'
- `ls /` as ann: status=0, stdout='bin\ndata\ndev\ndocs\nhome\nmcp\nproc\ntop\ntrash\n', stderr=''
- stat /dev/null through the face: success=False, errors=[('vfs.not_found', '/dev/null', 'Not found')], paths=[]
