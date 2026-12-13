# What a move or a restore with `to` into or out of `/tmp` leaves in the index

What [the probe](part_3_what_a_move_into_or_out_of_tmp_leaves_in_the_index.py) printed on 2026-12-13, run with `uv run --no-sync python <the file>` against `src/` at `63e83d8d`, on SQLite in memory and on Postgres 16 with pgvector 0.8.1 in the schema `amend_part_3`, which it dropped. It was run again the same day after the second review, with `/docs/report.md` holding one markdown link to `/docs/target.md` and each row's extracted `links` out-edges counted, and with the stamp decided also deleting those out-edges of a row moved into `/tmp`; the lines below are that run's. It ended with exit status 0 in 7 seconds. Both engines ran with the hashing embedder, so `rebuild` writes a vector for each chunk row and `search` runs its vector leg, which ranks every chunk that has a vector whatever the word; a path in a search's answer below is there by either leg. The prototype stands in for decision 16 by three patches of the probe's own process: the chunk pass sorts a row beneath `/tmp` as a body the index does not take, the scan side of `search` drops a row beneath `/tmp`, and the stamp is one transaction sent right after the verb commits.

What it showed, in six sentences. On `dev` a file moved or restored with `to` into `/tmp/ann/s1` keeps `chunked`, `indexable`, `encoded`, its chunk row with its vector and its lexical document through a second rebuild, and `search` returns it, on both engines. With the stamp the review proposed, a row moved in is out of every index after the next pass, but a row moved or restored out of `/tmp` is stamped `indexable` and `encoded` by the next rebuild with no chunk row and no lexical document, so no search ever returns it: the chunk pass skips a row whose `chunk_source_hash` and `chunk_generation` still match, and the row was stamped with them while it was beneath `/tmp`. With the stamp decided, which also clears the fingerprint, the link stamps and `indexed_epoch` in both directions, a row moved in has no chunk row, no vector and no lexical document after the next pass, and a row moved out has its chunk row, its vector and its lexical document and is returned. Between the move and the next pass, the moved-in row's lexical document still stands in the published epoch, and no search returned the row: the lexical leg reads only `encoded` rows, the vector leg found no chunk row, and the scan side's term left it out. A row moved into `/tmp` kept its one extracted out-edge through the move and the next rebuild on `dev` and with the review's stamp; with the stamp decided it had none from the move's stamp on. Both engines printed the same lines.

### SQLite in memory, dev as it is

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search quokkaword: ['/tmp/ann/s1/cut.txt', '/docs/old.md', '/docs/report.md', '/docs/target.md', '/tmp/ann/s1/kept.txt']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- search okapiword before the next pass: ['/tmp/ann/s1/report.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/old.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword after it: ['/tmp/ann/s1/report.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md']
- search wombatword after it: ['/tmp/ann/s1/old.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/report.md']
- search quokkaword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md', '/tmp/ann/s1/report.md']
- search numbatword after it: ['/docs/kept.txt', '/docs/cut.txt', '/docs/target.md', '/tmp/ann/s1/old.md', '/tmp/ann/s1/report.md']

### SQLite in memory, the review's stamp

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search quokkaword: ['/docs/old.md', '/docs/report.md', '/docs/target.md']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=False indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- search okapiword before the next pass: ['/docs/target.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 1
- /tmp/ann/s1/old.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search okapiword after it: ['/docs/target.md']
- search wombatword after it: ['/docs/target.md']
- search quokkaword after it: ['/docs/target.md']
- search numbatword after it: ['/docs/target.md']

### SQLite in memory, the stamp decided

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search quokkaword: ['/docs/old.md', '/docs/report.md', '/docs/target.md']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=False indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword before the next pass: ['/docs/target.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /tmp/ann/s1/old.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search wombatword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search quokkaword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search numbatword after it: ['/docs/kept.txt', '/docs/cut.txt', '/docs/target.md']

### Postgres 16, dev as it is

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search quokkaword: ['/tmp/ann/s1/cut.txt', '/docs/old.md', '/docs/report.md', '/docs/target.md', '/tmp/ann/s1/kept.txt']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- search okapiword before the next pass: ['/tmp/ann/s1/report.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/old.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword after it: ['/tmp/ann/s1/report.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md']
- search wombatword after it: ['/tmp/ann/s1/old.md', '/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/report.md']
- search quokkaword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md', '/tmp/ann/s1/old.md', '/tmp/ann/s1/report.md']
- search numbatword after it: ['/docs/kept.txt', '/docs/cut.txt', '/docs/target.md', '/tmp/ann/s1/old.md', '/tmp/ann/s1/report.md']

### Postgres 16, the review's stamp

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search quokkaword: ['/docs/old.md', '/docs/report.md', '/docs/target.md']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=False indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- search okapiword before the next pass: ['/docs/target.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 1
- /tmp/ann/s1/old.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search okapiword after it: ['/docs/target.md']
- search wombatword after it: ['/docs/target.md']
- search quokkaword after it: ['/docs/target.md']
- search numbatword after it: ['/docs/target.md']

### Postgres 16, the stamp decided

- first rebuild: True
- /docs/report.md after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 1
- /tmp/ann/s1/cut.txt after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- search quokkaword: ['/docs/old.md', '/docs/report.md', '/docs/target.md']
- move /docs/report.md into /tmp/ann/s1: True
- move /tmp/ann/s1/cut.txt out to /docs: True
- restore /docs/old.md with to into /tmp/ann/s1: True
- restore /tmp/ann/s1/kept.txt with to out to /docs: True
- /tmp/ann/s1/report.md before the next pass: chunked=False indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword before the next pass: ['/docs/target.md']
- second rebuild: True
- /tmp/ann/s1/report.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /tmp/ann/s1/old.md after it: chunked=True indexable=False encoded=False, chunk rows 0 (0 with a vector), lexical docs in the published epoch 0, extracted out-edges 0
- /docs/cut.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- /docs/kept.txt after it: chunked=True indexable=True encoded=True, chunk rows 1 (1 with a vector), lexical docs in the published epoch 1, extracted out-edges 0
- search okapiword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search wombatword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search quokkaword after it: ['/docs/cut.txt', '/docs/kept.txt', '/docs/target.md']
- search numbatword after it: ['/docs/kept.txt', '/docs/cut.txt', '/docs/target.md']
