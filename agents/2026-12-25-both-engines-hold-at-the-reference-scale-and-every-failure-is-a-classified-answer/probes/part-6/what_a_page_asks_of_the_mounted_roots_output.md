# What a page asks of the mounted roots, at `0b0dbfda`

## SQLite in memory
- tree {'path': '/'} limit=4: pages=45, stats of /m and /n=[45, 45], rows as the unpaged listing=True
- ls {'path': '/'} limit=2: pages=4, stats of /m and /n=[4, 4], rows as the unpaged listing=True
- ls {'path': '/'} limit=1: pages=8, stats of /m and /n=[8, 8], rows as the unpaged listing=True
- glob {'pattern': '**'} limit=4: pages=45, stats of /m and /n=[45, 45], rows as the unpaged listing=True
- glob {'pattern': '**/*.md'} limit=4: pages=15, stats of /m and /n=[0, 0], rows as the unpaged listing=True
- one stat of a mounted root, by the system: 2 statements
- one stat of a mounted root, by the anonymous caller: 5 statements

## Postgres 16
- tree {'path': '/'} limit=4: pages=45, stats of /m and /n=[45, 45], rows as the unpaged listing=True
- ls {'path': '/'} limit=2: pages=4, stats of /m and /n=[4, 4], rows as the unpaged listing=True
- ls {'path': '/'} limit=1: pages=8, stats of /m and /n=[8, 8], rows as the unpaged listing=True
- glob {'pattern': '**'} limit=4: pages=45, stats of /m and /n=[45, 45], rows as the unpaged listing=True
- glob {'pattern': '**/*.md'} limit=4: pages=15, stats of /m and /n=[0, 0], rows as the unpaged listing=True
- one stat of a mounted root, by the system: 1 statements
- one stat of a mounted root, by the anonymous caller: 5 statements

## 200 mounts in one directory: the most calls in flight on mounted storages
- ls: mount points shown=200, most in flight=200
- tree: mount points shown=200, most in flight=400
- glob: mount points shown=200, most in flight=200
