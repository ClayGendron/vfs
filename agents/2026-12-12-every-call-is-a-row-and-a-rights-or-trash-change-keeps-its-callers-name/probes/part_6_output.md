Output of `probes/part_6_how_long_a_new_writer_goes_unseen.py`, run on 2026-12-12 at `dev` `e1a5c77f`, Python 3.13.18, SQLite as the interpreter ships it and PostgreSQL 16.16 on the same machine. Each time is the median of seven places, with the least and the most.

## SQLite

- first flush, no kernel table yet: median 14.1 ms, from 11.6 to 17.1.
- first flush, tables already made: median 7.5 ms, from 6.4 to 7.6.
- a later flush, store warm: median 1.2 ms, from 0.9 to 1.3.
- record_after in a first call, store cold: median 7.1 ms, from 5.4 to 8.5.
- record_after, store warm: median 1.0 ms, from 0.8 to 1.3.
- 20,000 rows put in one step against a bound of 16,384: 3,616 dropped by the bound; 2 rows put after close: 2 more dropped.

## Postgres

- first flush, no kernel table yet: median 20.8 ms, from 18.5 to 45.6.
- first flush, tables already made: median 12.7 ms, from 11.6 to 14.8.
- a later flush, store warm: median 1.1 ms, from 0.8 to 1.8.
- record_after in a first call, store cold: median 12.6 ms, from 11.2 to 14.4.
- record_after, store warm: median 1.0 ms, from 0.7 to 1.1.
- 20,000 rows put in one step against a bound of 16,384: 3,616 dropped by the bound; 2 rows put after close: 2 more dropped.
