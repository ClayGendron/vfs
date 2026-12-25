# What each verb answers at a mount point, at `0b0dbfda`

The rows leave out `/bin`, `/dev`, `/mcp`, `/trash` and `/home`.

## 1. records that name a mount beneath a refused root (anonymous caller, closed root)
- ls /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- tree /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- glob **: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None', 'vfs.unauthenticated/error path=/closed target=None', 'vfs.unsupported/info path=/cannot target=None']
- grep x: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None', 'vfs.unauthenticated/error path=/closed target=None', 'vfs.unsupported/info path=/cannot target=None']
- search x: success=True rows=[] errors=['vfs.unauthenticated/warning path=/ target=None', 'vfs.unauthenticated/warning path=/closed target=None']

## 2. a named root of glob that is a mount point
- root is a file, ls /a: success=True rows=['/a/m:directory'] errors=[]
- root is a file, glob m beneath /a: success=True rows=['/a/m:directory'] errors=[]
- root is a file, glob m at /a/m: success=True rows=['/a/m:file'] errors=[]
- root is a file, stat /a/m: success=True rows=['/a/m:file'] errors=[]
- root is a file, locate: Location(path='/a/m', mount='/a/m', storage_name='recorder', storage_type='Double', storage_path='/', exists=True, kind='file', note=None)
- row beside a failure, ls /a: success=True rows=['/a/m:directory'] errors=['vfs.unavailable.backend/warning path=/a/m target=None']
- row beside a failure, glob m at /a/m: success=False rows=['/a/m:directory'] errors=['vfs.unavailable.backend/error path=None target=None']
- stat fails, glob m at /a/m: success=False rows=[] errors=['vfs.unavailable.backend/error path=None target=None']
- stat denied, ls /a: success=True rows=['/a/m:directory'] errors=[]
- stat denied, stat /a/m: success=False rows=[] errors=['vfs.permission_denied/error path=None target=None']
- stat denied, glob m at /a/m: success=False rows=[] errors=['vfs.permission_denied/error path=None target=None']
- both /a/m and /a named: stats of the root 2 version [('/a/m', None)]

## 3. a row in a region that failed
- glob ** at /a, the storage fails at /a and gives /a/r: success=False rows=['/:directory', '/a:directory', '/a/r:directory'] errors=['vfs.unavailable.backend/error path=/a target=None']
- glob ** the storage fails at /a and gives /a/r: success=True rows=['/a/r:directory'] errors=['vfs.unavailable.backend/warning path=/a target=None']

## 4. max_count and rows hidden beneath a mount
- glob **/*.md max_count=1: success=True rows=[] errors=[]
- glob **/*.md max_count=2: success=True rows=[] errors=[]
- glob **/*.md max_count=3: success=True rows=['/z/v1.md:file'] errors=[]
- glob **/*.md max_count=4: success=True rows=['/z/v1.md:file', '/z/v2.md:file'] errors=[]

## 5. tree: a mount whose holder failed, and a storage that lists its own root
- tree /, /box unavailable: success=True rows=['/box:directory', '/box/road/m/f.md:file'] errors=['vfs.unavailable.backend/warning path=/box target=None']
- glob **, /box unavailable: success=True rows=['/box:directory', '/box/road/m/f.md:file'] errors=['vfs.unavailable.backend/warning path=/box target=None']
- tree /, /box denied: success=True rows=['/box:directory', '/box/road/m/f.md:file'] errors=['vfs.permission_denied/warning path=/box target=None']
- glob **, /box denied: success=True rows=['/box:directory', '/box/road/m/f.md:file'] errors=['vfs.permission_denied/warning path=/box target=None']
- tree /, the storage lists its own root: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m:directory'] errors=[]
- glob m, the storage lists its own root: success=True rows=['/box/road/m:directory'] errors=[]
- tree /, the storage lists its own root as a file: success=True rows=['/box:directory', '/box/road:directory', '/box/road/m:directory', '/box/road/m:file'] errors=[]

## 6. a directory above a mount, to a caller who holds nothing there
- ada stat /a: success=True rows=['/a:directory'] errors=[]
- ada read /a: success=False rows=[] errors=['vfs.not_found/error path=/a target=None']
- ada stat /a/b: success=True rows=['/a/b:directory'] errors=[]
- ada read /a/b: success=False rows=[] errors=['vfs.wrong_kind/error path=/a/b target=None']
- ada stat /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/nope']
- ada read /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/nope']
- ada stat /a/real: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/real']
- ada stat /a/nope/deep: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/nope/deep']
- ada stat /a/real/x.md: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/real/x.md']
- ada stat /nope/x: success=False rows=[] errors=['vfs.not_found/error path=/nope target=/nope/x']
- ada stat /a/b/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/b/nope target=None']
- ada stat /: success=True rows=['/:directory'] errors=[]
- ada read /: success=False rows=[] errors=['vfs.wrong_kind/error path=/ target=None']
- ada read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.not_found/error path=/a target=None', 'vfs.not_found/error path=/a target=/a/nope', 'vfs.wrong_kind/error path=/a/b target=None']
- ada tree /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/nope']
- ada ls /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a target=/a/nope']
- system stat /a: success=True rows=['/a:directory'] errors=[]
- system read /a: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None']
- system stat /a/b: success=True rows=['/a/b:directory'] errors=[]
- system read /a/b: success=False rows=[] errors=['vfs.wrong_kind/error path=/a/b target=None']
- system stat /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system read /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system stat /a/real: success=True rows=['/a/real:directory'] errors=[]
- system stat /a/nope/deep: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=/a/nope/deep']
- system stat /a/real/x.md: success=True rows=['/a/real/x.md:file'] errors=[]
- system stat /nope/x: success=False rows=[] errors=['vfs.not_found/error path=/nope target=/nope/x']
- system stat /a/b/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/b/nope target=None']
- system stat /: success=True rows=['/:directory'] errors=[]
- system read /: success=False rows=[] errors=['vfs.wrong_kind/error path=/ target=None']
- system read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.wrong_kind/error path=/a target=None', 'vfs.not_found/error path=/a/nope target=None', 'vfs.wrong_kind/error path=/a/b target=None']
- system tree /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- system ls /a/nope: success=False rows=[] errors=['vfs.not_found/error path=/a/nope target=None']
- anonymous stat /a: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None']
- anonymous read /a: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None']
- anonymous stat /a/b: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b target=None']
- anonymous read /a/b: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b target=None']
- anonymous stat /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous read /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous stat /a/real: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/real target=None']
- anonymous stat /a/nope/deep: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope/deep target=None']
- anonymous stat /a/real/x.md: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/real/x.md target=None']
- anonymous stat /nope/x: success=False rows=[] errors=['vfs.unauthenticated/error path=/nope/x target=None']
- anonymous stat /a/b/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/b/nope target=None']
- anonymous stat /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- anonymous read /: success=False rows=[] errors=['vfs.unauthenticated/error path=/ target=None']
- anonymous read [/a, /a/b, /a/nope]: success=False rows=[] errors=['vfs.unauthenticated/error path=/a target=None', 'vfs.unauthenticated/error path=/a/nope target=None', 'vfs.unauthenticated/error path=/a/b target=None']
- anonymous tree /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']
- anonymous ls /a/nope: success=False rows=[] errors=['vfs.unauthenticated/error path=/a/nope target=None']

## 7. a directory above a mount that another file system replaced with a file
- ls /: success=True rows=['/a:file'] errors=[]
- ls /a: success=True rows=['/a:file', '/a/m:directory'] errors=[]
- tree /: success=True rows=['/a:file', '/a/m:directory'] errors=[]
- tree /a: success=True rows=['/a:file', '/a/m:directory'] errors=[]
- glob /*: success=True rows=['/a:directory'] errors=[]
- stat /a: success=True rows=['/a:file'] errors=[]
- read /a: success=True rows=['/a:file'] errors=[]
- locate /a: Location(path='/a', mount='/', storage_name='memory', storage_type='InMemoryStorage', storage_path='/a', exists=True, kind='file', note=None)

## 8. /home and a caller's own home, which no storage may hold yet
- ada stat /home: success=True errors=[]
- ada read /home: success=False errors=[('vfs.not_found', '/home')]
- ada stat /home/ada: success=True errors=[]
- ada read /home/ada: success=False errors=[('vfs.not_found', '/home')]
- ada stat /home/ada/nope: success=False errors=[('vfs.not_found', '/home')]
- ada read /home/ada/nope: success=False errors=[('vfs.not_found', '/home')]

## 9. a storage removed and closed while a glob holds it
- stat of the closed storage: False [('vfs.unavailable.backend', 'Backend unavailable: the storage is closed; its host starts it again with first_touch()')]

## 10. a storage that wraps the file system it is mounted in, called at most 60 times
- stat: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- ls: entered the storage 16 times, ended: ['vfs.budget_exhausted']
- read: entered the storage 61 times, ended: stopped by the probe
- write: entered the storage 61 times, ended: stopped by the probe
- delete: entered the storage 61 times, ended: stopped by the probe
- locate: entered the storage 61 times, ended: stopped by the probe
