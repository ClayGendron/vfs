# What `serve` on `dev` refuses at its start, and what `/mcp/verbs` lists

The output of [the probe](part_10_what_serve_refuses_today_and_what_the_verbs_endpoint_lists.py), run on 2026-12-15 on `dev` at `c279eb26`, on a SQLite file system in memory.

```text
what open_mounts reports, and whether a caller with no name holds contribute at the tool's path:
  a default file system: holds contribute True; open_mounts [('/', (('/', 'read_write'),), None)]
  root read: holds contribute False; open_mounts []
  root read, the head contribute: holds contribute True; open_mounts [('/', (('/.vfs/bin', 'contribute'),), None)]
  root read, the tool contribute: holds contribute True; open_mounts [('/', (('/.vfs/bin/publish', 'contribute'),), None)]
  root read, the tool add: holds contribute False; open_mounts [('/', (('/.vfs/bin/publish', 'add'),), None)]
  root read, the meta root read_write: holds contribute True; open_mounts [('/', (('/.vfs', 'read_write'),), None)]
  root contribute, the head read: holds contribute False; open_mounts [('/', (('/', 'contribute'),), None)]
  root none, the tool read: holds contribute False; open_mounts []

the verbs endpoint:
  exec in AGENT_OPS: True; exec in capabilities: False
  listed today: exec False, of 22 tools
  listed with exec in the capabilities: exec True, of 23 tools
  exec takes: ['args', 'arguments', 'cwd', 'env', 'path', 'stdin']; required ['path']
  exec stdin: {'type': ['string', 'null'], 'contentEncoding': 'base64', 'description': "the input; None leaves it unconnected and b'' connects it empty"}
  exec annotations: title=None read_only_hint=False destructive_hint=True idempotent_hint=None open_world_hint=True
```
