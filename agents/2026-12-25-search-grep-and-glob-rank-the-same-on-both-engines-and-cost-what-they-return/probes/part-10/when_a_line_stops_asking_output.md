# When a line stops asking

## 1. What `dev` holds today

- `grep -rn marks /d | head -1`: printed '/d/00/f00000.md:1:x marks 0', status 0, {'bodies read': 2000, 'grep calls': 1, 'rows held': 2000}
- `grep -rq marks /d`: printed '', status 0, {'bodies read': 2000, 'grep calls': 1, 'rows held': 2000}
- `grep -rn marks /d | wc -l`: printed '2000', status 0, {'bodies read': 2000, 'grep calls': 1, 'rows held': 2000}

## 2. A program that answers a page at a time

First page 100 files, later pages 1000, lines of their own bytes:

- `find | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 2, 'rows': 1100, 'dropped': 1}
- `find | head -150 | tail -1`: printed '/d/01/f00149.md', status 0, {'pages': 3, 'rows': 2000, 'dropped': 1}
- `find | wc -l`: printed '2000', status 0, {'pages': 3, 'rows': 2000}
- `find | sort | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 3, 'rows': 2000}
- `find >/d/out; wc -l </d/out`: printed '2001', status 0, {'pages': 3, 'rows': 2001}
- `find | while read -r a; do echo one; break; done`: printed 'one', status 0, {'pages': 2, 'rows': 1100, 'dropped': 1}
- `find | true`: printed '', status 0, {'pages': 1, 'rows': 100, 'dropped': 1}

First page 1000 files, later pages 1000, lines of their own bytes:

- `find | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 2, 'rows': 2000, 'dropped': 1}
- `find | head -150 | tail -1`: printed '/d/01/f00149.md', status 0, {'pages': 2, 'rows': 2000, 'dropped': 1}
- `find | wc -l`: printed '2000', status 0, {'pages': 2, 'rows': 2000}
- `find | sort | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 2, 'rows': 2000}
- `find >/d/out; wc -l </d/out`: printed '2001', status 0, {'pages': 3, 'rows': 2001}
- `find | while read -r a; do echo one; break; done`: printed 'one', status 0, {'pages': 2, 'rows': 2000, 'dropped': 1}
- `find | true`: printed '', status 0, {'pages': 1, 'rows': 1000, 'dropped': 1}

First page 100 files, later pages 1000, lines of 1000 bytes:

- `find | head -1`: printed '/d/00/f00000.md.........', status 0, {'pages': 2, 'rows': 1100, 'dropped': 1}
- `find | head -150 | tail -1`: printed '/d/01/f00149.md.........', status 0, {'pages': 2, 'rows': 1100, 'dropped': 1}
- `find | wc -l`: printed '2000', status 0, {'pages': 3, 'rows': 2000}
- `find | sort | head -1`: printed '/d/00/f00000.md.........', status 0, {'pages': 3, 'rows': 2000}
- `find >/d/out; wc -l </d/out`: printed '2001', status 0, {'pages': 3, 'rows': 2001}
- `find | while read -r a; do echo one; break; done`: printed 'one', status 0, {'pages': 1, 'rows': 100, 'dropped': 1}
- `find | true`: printed '', status 0, {'pages': 1, 'rows': 100, 'dropped': 1}

First page 10 files, later pages 10, lines of their own bytes:

- `find | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 2, 'rows': 20, 'dropped': 1}
- `find | head -150 | tail -1`: printed '/d/01/f00149.md', status 0, {'pages': 16, 'rows': 160, 'dropped': 1}
- `find | wc -l`: printed '2000', status 0, {'pages': 200, 'rows': 2000}
- `find | sort | head -1`: printed '/d/00/f00000.md', status 0, {'pages': 200, 'rows': 2000}
- `find >/d/out; wc -l </d/out`: printed '2001', status 0, {'pages': 201, 'rows': 2001}
- `find | while read -r a; do echo one; break; done`: printed 'one', status 0, {'pages': 2, 'rows': 20, 'dropped': 1}
- `find | true`: printed '', status 0, {'pages': 1, 'rows': 10, 'dropped': 1}

## 3. The library's `ls -R`, which waits until its reader asks

- `ls -R /d | head -1`: printed '/d:', status 0, {'ls calls': 1}
- `ls -R /d | head -30 | tail -1`: printed 'f00006.md', status 0, {'ls calls': 2}
- `ls -R /d | wc -l`: printed '2061', status 0, {'ls calls': 21}
