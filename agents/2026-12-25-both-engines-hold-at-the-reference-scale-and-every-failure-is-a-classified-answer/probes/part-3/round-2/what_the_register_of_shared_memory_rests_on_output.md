# What the register of shared memory rests on

EXECUTED on 2026-12-25 on the tree at `0b0dbfda`, by [the probe](what_the_register_of_shared_memory_rests_on.py). SQLite, databases in memory, with automatic garbage collection off. "In the register" is the answer of `shared_memory_name` as decision 14 has it.

```text
the gate asked before the claim: False
  the gate as each first touch began: ['open', 'shut']
  the name is held after the close: False, and after both calls ended: True
  the answers: ['Backend unavailable: the storage is closed; its host starts it again with first_touch()', 'Backend unavailable: the storage is closed; its host starts it again with first_touch()']
the gate asked before the claim: True
  the gate as each first touch began: ['open', 'shut']
  the name is held after the close: False, and after both calls ended: False
  the answers: ['Backend unavailable: the storage is closed; its host starts it again with first_touch()', 'Backend unavailable: the storage is closed; its host starts it again with first_touch()']
a storage dropped with its connection open, collected: ['ResourceWarning']
file::memory:?cache=shared&uri=true
  lives_in_one_connection False, _memory_read_as_file True, shared cache True
  in the register: file::memory:
  two storages, one after the other: 4 of 4 served, 2 of 4 served
file:named?mode=memory&cache=shared&uri=true
  lives_in_one_connection True, _memory_read_as_file False, shared cache True
  in the register: file:named
  two storages, one after the other: 4 of 4 served, 4 of 4 served
file:/plain?vfs=memdb&uri=true
  lives_in_one_connection False, _memory_read_as_file True, shared cache False
  in the register: None
  two storages, one after the other: 4 of 4 served, 4 of 4 served
file:/both?vfs=memdb&cache=shared&uri=true
  lives_in_one_connection False, _memory_read_as_file True, shared cache True
  in the register: file:/both
  two storages, one after the other: 4 of 4 served, 3 of 4 served
:memory:
  lives_in_one_connection True, _memory_read_as_file False, shared cache False
  in the register: None
  two storages, one after the other: 4 of 4 served, 4 of 4 served
/tmp/a_file.db?cache=shared&uri=true
  lives_in_one_connection False, _memory_read_as_file False, shared cache True
  in the register: None
```
