# Output of `what_two_locking_reads_let_through.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16.


## today, the mount lock

| Call beside the held delete of 500 files under /bulk/a | While held | Its answer in the end |
|---|---|---|
| apart: delete | waits | ok |
| apart: restore | waits | ok |
| apart: destroy | waits | ok |
| apart: move | waits | ok |
| apart: copy | waits | ok |
| same directory: delete | waits | ok |
| same directory: restore | waits | ok |
| same directory: write a new file | returned | ok |
| above: move /bulk/b | waits | ok |
| above: move /bulk/a | waits | ok |
| a target: edit | returned | ok |
| a target: move | waits | ['vfs.not_found'] |
| a target: read | returned | ok |
| mkedge from /bulk | returned | ok |
| mkedge to a target | returned | ok |

The backends that waited:
- 12780 behind [12714]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12781 behind [12780, 12784, 12782, 12783]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12782 behind [12780, 12784]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12783 behind [12780, 12784, 12782]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12784 behind [12780]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12786 behind [12780, 12784, 12782, 12783, 12781, 12790, 12789, 12792, 12793]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12789 behind [12780, 12784, 12782, 12783, 12781, 12790]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12790 behind [12780, 12784, 12782, 12783, 12781]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12792 behind [12780, 12784, 12782, 12783, 12781, 12790, 12789]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE
- 12793 behind [12780, 12784, 12782, 12783, 12781, 12790, 12789, 12792]: SELECT vfs_p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lo ... _p_6e3c2968.vfs_lock.id FROM vfs_p_6e3c2968.vfs_lock WHERE vfs_p_6e3c2968.vfs_lock.id = $1::INTEGER FOR UPDATE

The held delete: success=False, attempts that reached its claim window: 1

## the mount lock gone, anchors FOR KEY SHARE then roots FOR UPDATE, mkedge FOR KEY SHARE

| Call beside the held delete of 500 files under /bulk/a | While held | Its answer in the end |
|---|---|---|
| apart: delete | returned | ok |
| apart: restore | returned | ok |
| apart: destroy | returned | ok |
| apart: move | returned | ok |
| apart: copy | returned | ok |
| same directory: delete | returned | ok |
| same directory: restore | returned | ok |
| same directory: write a new file | returned | ok |
| above: move /bulk/b | returned | ok |
| above: move /bulk/a | waits | ok |
| a target: edit | waits | ['vfs.not_found'] |
| a target: move | waits | ['vfs.not_found'] |
| a target: read | returned | ok |
| mkedge from /bulk | returned | ok |
| mkedge to a target | waits | ['vfs.not_found'] |

The backends that waited:
- 13105 behind [12976]: SELECT vfs_p_8878d5ec.vfs_entries.entry_id, vfs_p_8878d5ec.v ...  vfs_p_8878d5ec.vfs_entries.path IN ($1::VARCHAR) AND vfs_p_8878d5ec.vfs_entries.deleted_at IS NULL FOR UPDATE
- 13106 behind [12976]: SELECT vfs_p_8878d5ec.vfs_entries.entry_id FROM vfs_p_8878d5 ... VARCHAR) AND vfs_p_8878d5ec.vfs_entries.deleted_at IS NULL ORDER BY vfs_p_8878d5ec.vfs_entries.path FOR UPDATE
- 13108 behind [12976]: SELECT vfs_p_8878d5ec.vfs_entries.path, vfs_p_8878d5ec.vfs_e ... CHAR) AND vfs_p_8878d5ec.vfs_entries.deleted_at IS NULL ORDER BY vfs_p_8878d5ec.vfs_entries.path FOR KEY SHARE
- 13113 behind [12976]: SELECT vfs_p_8878d5ec.vfs_entries.entry_id FROM vfs_p_8878d5 ... VARCHAR) AND vfs_p_8878d5ec.vfs_entries.deleted_at IS NULL ORDER BY vfs_p_8878d5ec.vfs_entries.path FOR UPDATE

The held delete: success=True, attempts that reached its claim window: 1
