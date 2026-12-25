# A line that changes what it reads

24 files beneath `D`, which is `/d/a`, pages of 4.

`find /d -type f | while read -r f; do mv "$f" "$f.bak"; done` (mv, the same folder):

- on `dev`: status 0, 24 files, 0 changed twice, 0 lines printed
- pages alone: status 0, 24 files, 7 changed twice, 0 lines printed, 8 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 24 files, 0 changed twice, 0 lines printed, 6 glob calls, 5 of them at a change

`find /d -type f | while read -r f; do cp "$f" "$f.bak"; done` (cp, the same folder):

- on `dev`: status 0, 48 files, 0 changed twice, 0 lines printed
- pages alone: status 0, 55 files, 7 changed twice, 0 lines printed, 8 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 48 files, 0 changed twice, 0 lines printed, 6 glob calls, 5 of them at a change

`find /d -type f | while read -r f; do mv "$f" "/d/z/${f##*/}.bak"; done` (mv, a later folder):

- on `dev`: status 0, 24 files, 0 changed twice, 0 lines printed
- pages alone: status 0, 24 files, 24 changed twice, 0 lines printed, 14 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 24 files, 0 changed twice, 0 lines printed, 6 glob calls, 5 of them at a change

`find /d -type f | while read -r f; do [ -e $D/f20 ] && mv $D/f20 $D/e20; echo "$f"; done` (mv of a file still ahead):

- on `dev`: status 0, 24 files, 0 changed twice, 24 lines printed
- pages alone: status 0, 24 files, 0 changed twice, 23 lines printed, 6 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 24 files, 0 changed twice, 24 lines printed, 6 glob calls, 5 of them at a change

`find /d -type f | while read -r f; do cp "$f" "/bk/${f##*/}"; done` (cp, another folder):

- on `dev`: status 0, 24 files and 24 in /bk, 0 changed twice, 0 lines printed
- pages alone: status 0, 24 files and 24 in /bk, 0 changed twice, 0 lines printed, 6 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 24 files and 24 in /bk, 0 changed twice, 0 lines printed, 6 glob calls, 0 of them at a change

`find /d -type f | while read -r f; do echo "$f"; done > /out` (written elsewhere):

- on `dev`: status 0, 24 files, 0 changed twice, 0 lines printed
- pages alone: status 0, 24 files, 0 changed twice, 0 lines printed, 6 glob calls, 0 of them at a change
- pages, read to their end before a change: status 0, 24 files, 0 changed twice, 0 lines printed, 6 glob calls, 0 of them at a change
