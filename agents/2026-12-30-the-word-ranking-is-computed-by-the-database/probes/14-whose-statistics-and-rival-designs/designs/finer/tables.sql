-- What the design keeps beside the corpus's own tables. Every row belongs to one word and one range of 16,000 chunk
-- numbers, or to one range alone, so a partial pass adds rows for the ranges of its own segment and rewrites none of the base.

-- Where each word's bounds are cut into levels, taken from its own postings when the word is first posted, and how many
-- postings of the base stand at each level. A partial pass reads the row, and adds one for a word that has none.
create unlogged table levels (term varchar(64) collate "C" primary key, edges int[] not null, counts bigint[] not null, thin boolean not null);

-- A word in a range, for a word of many postings. Bit p-1 of the three strings together is the level (0 to 7) of the
-- chunk at position p: 0 is a chunk without the word, and level v a bound of at least edges[v]. `tfs` is one byte a
-- posting in number order, how often the word stands there; 255 says that the number is in `far` (positions, then numbers).
-- `ranks` holds how many postings stand before each thousand positions.
create unlogged table marks (term varchar(64) collate "C", range_no int, c2 bit varying not null, c1 bit varying not null, c0 bit varying not null, tfs bytea not null, far int[], ranks smallint[],
  primary key (term, range_no)) with (toast_tuple_target = 8160);
alter table marks alter c2 set storage main, alter c1 set storage main, alter c0 set storage main, alter tfs set storage external, alter far set storage main;

-- The same for a word of fewer postings a range, whose strings are mostly zeros and are kept compressed.
create unlogged table thin (term varchar(64) collate "C", range_no int, c2 bit varying not null, c1 bit varying not null, c0 bit varying not null, tfs bytea not null, far int[], primary key (term, range_no)) with (toast_tuple_target = 128);
alter table thin alter c2 set storage main, alter c1 set storage main, alter c0 set storage main, alter tfs set storage main, alter far set storage main;

-- The narrow half of the same row: how many postings, the best bound, and the best few postings whole, best first,
-- each as bound (12 bits), count (12), length (16) and position (14).
create unlogged table heads (term varchar(64) collate "C", range_no int, df int not null, top int not null, best bigint[] not null, primary key (term, range_no));

-- The words a chunk holds, two bytes each, a thousand chunks a row.
create unlogged table lens (piece int primary key, dls bytea not null) with (toast_tuple_target = 8160);
alter table lens alter dls set storage plain;

-- The dead numbers of a range as bits. Written wherever a pass writes `dead`.
create unlogged table gone (range_no int primary key, bits bit varying not null, sums int[] not null);
