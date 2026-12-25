# What part_1_what_sqlite_answers_today.py printed

Run on 2026-12-25 against `dev` at `0b0dbfda`, by [the probe beside this page](part_1_what_sqlite_answers_today.py), on SQLite, in memory and in temporary files.

```text
## a grant's time and revision
grant  tz UTC revision 1
grants tz None revision None
write fields with a time: {'created_at': None, 'updated_at': None, 'deleted_at': None}
stat updated_at tz None
## a name that holds an unpaired surrogate
write answered False ['vfs.invalid']
read answered False ['vfs.invalid']
write body answered False ['vfs.invalid']
glob answered False ['vfs.invalid']
grep answered False ['vfs.invalid']
grant answered False ['vfs.invalid']
## statements a batch sends, by verb and size
50 {'write': (15, True), 'copy': (711, True), 'move': (612, True), 'chmod': (7, True), 'delete': (12, True), 'restore': (13, True), 'mkdirs': (11, True)}
100 {'write': (15, True), 'copy': (1411, True), 'move': (1212, True), 'chmod': (7, True), 'delete': (12, True), 'restore': (13, True), 'mkdirs': (11, True)}
200 {'write': (15, True), 'copy': (2811, True), 'move': (2412, True), 'chmod': (7, True), 'delete': (12, True), 'restore': (13, True), 'mkdirs': (11, True)}
## a mount in an attached schema
write True
main page_size 16384
main cache_size -262144
main mmap_size 2147418112
main journal_mode wal
tenant page_size 4096
tenant cache_size -2000
tenant mmap_size 2147418112
tenant journal_mode wal
## two storages on one shared-memory database
first write 0 True [] 
first write 1 False ['vfs.unavailable'] Unavailable: First touch failed: database schema is locked: main
eight at once: [True, False, True, False, True, False, True, False]
## a stuck mount, and the stats of a drained tree
ls / gave no answer within the probe's bound
tree drained in 34 pages; stats of the two mounted roots: [34, 34]
## a named caller's tree beside deleted rows at one path (SQLite progress ticks of 100 steps)
open tree deleted since the last line 0 rows 1 ticks 4
open ls deleted since the last line 0 rows 1 ticks 1
open tree deleted since the last line 300 rows 1 ticks 362
open ls deleted since the last line 300 rows 1 ticks 4
open tree deleted since the last line 600 rows 1 ticks 1066
open ls deleted since the last line 600 rows 1 ticks 5
closed tree deleted since the last line 0 rows 1 ticks 804
closed ls deleted since the last line 0 rows 1 ticks 6
closed tree deleted since the last line 300 rows 1 ticks 1070
closed ls deleted since the last line 300 rows 1 ticks 4
closed tree deleted since the last line 600 rows 1 ticks 1596
closed ls deleted since the last line 600 rows 1 ticks 4
```
