Run on 2026-12-25, `src/` as at `0b0dbfda`, by [`which_statements_a_hidden_file_adds.py`](which_statements_a_hidden_file_adds.py).

# What a hidden file adds

## SQLite

- glob: /hid/only.txt 7, /hid/absent.txt 7, /other/absent.txt 5, /hid 9
  - sent at the hidden file alone: nothing
- grep: /hid/only.txt 13, /hid/absent.txt 11, /other/absent.txt 9, /hid 14
  - sent at the hidden file alone: {'vfs_entries (path IN)': 1, 'vfs_grams_posting_list (no list)': 1}
- search: /hid/only.txt 17, /hid/absent.txt 16, /other/absent.txt 14, /hid 17
  - sent at the hidden file alone: {'vfs_lex_docs+vfs_entries (id IN)': 1}

## Postgres 16

- glob: /hid/only.txt 9, /hid/absent.txt 9, /other/absent.txt 7, /hid 11
  - sent at the hidden file alone: nothing
- grep: /hid/only.txt 15, /hid/absent.txt 13, /other/absent.txt 11, /hid 16
  - sent at the hidden file alone: {'vfs_grams_posting_list (no list)': 1, 'vfs_entries (id IN)': 1}
- search: /hid/only.txt 19, /hid/absent.txt 18, /other/absent.txt 16, /hid 19
  - sent at the hidden file alone: {'vfs_lex_docs+vfs_entries (id IN)': 1}
