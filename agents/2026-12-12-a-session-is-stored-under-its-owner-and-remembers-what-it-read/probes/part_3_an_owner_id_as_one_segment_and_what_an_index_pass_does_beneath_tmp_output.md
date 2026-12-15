# An owner id as one segment, a dotted name as a directory, and what an index pass does beneath `/tmp`

What [the probe](part_3_an_owner_id_as_one_segment_and_what_an_index_pass_does_beneath_tmp.py) printed on 2026-12-13, against `dev` at `63e83d8d`, run with `uv run --no-sync python <the file>` on SQLite in memory. It ended with exit status 0. It changes no file of `src/`.

What it showed, in three sentences. One rule writes every owner id tried as one segment a path keeps exactly, 69,900 ids of hostile pieces gave no two alike, and each segment that is not a digest reads back to its id. A directory whose name holds a dot is a directory to `mkdir`, `write`, `ls` and `stat`, although the name alone reads as a file. On `dev` a file beneath `/tmp` is returned by `search` before any index pass and is chunked and indexed by a rebuild.

## 1 an owner id as one segment

- **a short id:** 'ann' gives `ann`, 3 bytes, a lawful segment, reads back
- **an audience:** 'audience:42' gives `audience:42`, 11 bytes, a lawful segment, reads back
- **the system:** 'system' gives `system`, 6 bytes, a lawful segment, reads back
- **an e-mail address:** 'ada@example.com' gives `ada@example.com`, 15 bytes, a lawful segment, reads back
- **a plus address:** 'ann+work@example.com' gives `ann+work@example.com`, 20 bytes, a lawful segment, reads back
- **a slash:** 'auth0/ada' gives `auth0%2Fada`, 11 bytes, a lawful segment, reads back
- **a pipe, as some identity providers send:** 'auth0|5f7c8ec7' gives `auth0%7C5f7c8ec7`, 16 bytes, a lawful segment, reads back
- **a percent:** 'ann%2Fbob' gives `ann%252Fbob`, 11 bytes, a lawful segment, reads back
- **the escape of another id:** 'auth0%2Fada' gives `auth0%252Fada`, 13 bytes, a lawful segment, reads back
- **an equals sign first:** '=abc' gives `%3Dabc`, 6 bytes, a lawful segment, reads back
- **a space inside and at the end:** 'ada lovelace ' gives `ada%20lovelace%20`, 17 bytes, a lawful segment, reads back
- **a reserved segment:** '.vfs' gives `%2Evfs`, 6 bytes, a lawful segment, reads back
- **two dots:** '..' gives `%2E.`, 4 bytes, a lawful segment, reads back
- **a name in NFC:** 'josé' gives `josé`, 5 bytes, a lawful segment, reads back
- **the same name in NFD:** 'josé' gives `jose%CC%81`, 10 bytes, a lawful segment, reads back
- **a right-to-left override:** 'ada\u202egnp.exe' gives `ada%E2%80%AEgnp.exe`, 19 bytes, a lawful segment, reads back
- **a control character:** 'ada\x07' gives `ada%07`, 6 bytes, a lawful segment, reads back
- **a combining dot after a character that escapes to D:** 'x\xaḋ' gives `x%C2%AD%CC%87`, 13 bytes, a lawful segment, reads back
- **255 kept characters:** 255 characters, 'aaaaaa'... gives `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...`, 255 bytes, a lawful segment, reads back
- **255 slashes:** 255 characters, '//////'... gives `=595e6ca3d0f666a13da6535365bf31bb147a5154...`, 65 bytes, a lawful segment, a digest
- **85 characters of three bytes:** 85 characters, '中中中中中中'... gives `中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中中...`, 255 bytes, a lawful segment, reads back
- **255 characters of four bytes:** 255 characters, '😀😀😀😀😀😀'... gives `=2f1e8352efc292038be0e4df7930791024f96f54...`, 65 bytes, a lawful segment, a digest
- **69900 ids of one to four hostile pieces:** 69100 segments, 0 clashes, 0 not lawful, 0 that read back as another id, 0 digests
- **the longest folder path:** 516 bytes of the 1024 a path may hold, which leaves 508 beneath it; a lawful path: True
- **the folder of a digest and a made id:** 101 bytes

## 2 a dotted name as a directory

- the path's name alone reads `/tmp/ada@example.com/thread-7.2` as a file
- mkdir with parents -> ok, 3 rows: /tmp is a directory, /tmp/ada@example.com is a directory, /tmp/ada@example.com/thread-7.2 is a directory
- write a file in it -> ok, 1 rows; ls -> ok, 1 rows; stat says directory
- write with parents beneath two dotted names -> ok, 1 rows: /tmp/b.c is a directory, /tmp/b.c/d.e is a directory
- a write of content at the folder's own path -> vfs.wrong_kind

## 3 an index pass beneath /tmp, on dev

- before any rebuild: chunked=False indexable=False encoded=False chunk rows=0
- search before any rebuild -> ok, 2 rows: ['/docs/a.md', '/tmp/ada@example.com/thread-7.2/out.txt']
- rebuild -> ok
- after the rebuild: chunked=True indexable=True encoded=True chunk rows=1
- search after the rebuild -> ok, 2 rows: ['/docs/a.md', '/tmp/ada@example.com/thread-7.2/out.txt']
- grep under the folder after the rebuild -> ok, 1 rows
