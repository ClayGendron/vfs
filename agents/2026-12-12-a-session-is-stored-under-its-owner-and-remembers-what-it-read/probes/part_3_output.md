# Part 3: a name for a set of principals, as one path segment

Run on 2026-12-12 against `dev` at `e1a5c77f`, by [the probe beside this page](part_3_a_name_for_a_set_of_principals_as_one_path_segment.py). Each id was given to `check_session_id`, which holds the rule for one segment of a vfs path. The prefix `party:` stands for whatever noun is ruled.

- **one person:** `['ada']` gives `ada` (3 bytes), a lawful segment
- **two people:** `['bob', 'ann']` gives `party:ann+bob` (13 bytes), a lawful segment
- **two people and a group:** `['ann', 'bob', 'group:eng']` gives `party:ann+bob+group:eng` (23 bytes), a lawful segment
- **an e-mail address:** `['ada@example.com']` gives `ada@example.com` (15 bytes), a lawful segment
- **a plus in one name:** `['ann+bob@x.com']` gives `ann%2Bbob@x.com` (15 bytes), a lawful segment
- **the same characters as two names:** `['ann', 'bob@x.com']` gives `party:ann+bob@x.com` (19 bytes), a lawful segment
- **a slash in a name:** `['auth0/ada']` gives `auth0%2Fada` (11 bytes), a lawful segment
- **a percent in a name:** `['ann%2Bbob']` gives `ann%252Bbob` (11 bytes), a lawful segment
- **a space inside and at the end:** `['ada lovelace ']` gives `ada%20lovelace%20` (17 bytes), a lawful segment
- **a name that is a reserved segment:** `['.vfs']` gives `%2Evfs` (6 bytes), a lawful segment
- **a name of two dots:** `['..']` gives `%2E.` (4 bytes), a lawful segment
- **a name in NFC:** `['josé']` gives `josé` (5 bytes), a lawful segment
- **the same name in NFD:** `['josé']` gives `jose%CC%81` (10 bytes), a lawful segment
- **a right-to-left override in a name:** `['ada\u202egnp.exe']` gives `ada%E2%80%AEgnp.exe` (19 bytes), a lawful segment
- **a control character in a name:** `['ada\x07']` gives `ada%07` (6 bytes), a lawful segment
- **a pipe, as some identity providers send:** `['auth0|5f7c8ec7']` gives `auth0%7C5f7c8ec7` (16 bytes), a lawful segment
- **one name of 255 characters:** `1 names, the first of 255 characters` gives `aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa...` (255 bytes), a lawful segment
- **one name of 255 characters that all escape:** `1 names, the first of 255 characters` gives `=05d4ccb1cb0819337d1dec339f0ec32d` (33 bytes), a lawful segment
- **64 people with short names:** `64 names, the first of 6 characters` gives `party:=50ae3ae3f2b0a27ff837c3d50bda0e27` (39 bytes), a lawful segment
- **64 people with e-mail addresses:** `64 names, the first of 20 characters` gives `party:=b26a053e85185caea9c77927be2b6711` (39 bytes), a lawful segment
- **469 sets of one to three names from 14 hostile names:** 469 different ids, 0 clashes
- **Of those ids, not a lawful segment:** 0
