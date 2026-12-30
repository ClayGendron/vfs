-- The stored shape of the whole design. A chunk's number is (range_no * 16,000 + position), position from 1.
-- Numbers follow the path order of the files inside one segment (the base, or one partial pass), and a segment starts
-- on a range of its own, so a range belongs to one segment and a word's rows of every live segment are met by one key.
create unlogged table segments (segment int primary key, first_range int not null, last_range int not null);
create unlogged table ranges (range_no int primary key, n int not null, total_dl bigint not null, dls halfvec(16000) not null);
-- The numbers that are dead for every caller: position -> the length that left with it, plus one
-- (a chunk may hold no word at all, and a sparse vector stores no zero).
create unlogged table dead (range_no int primary key, n int not null, total_dl bigint not null, held sparsevec(16000) not null);
-- A word of many postings in a segment: a row a range. A word of few: one row a segment, its numbers in two arrays.
create unlogged table heavy (term varchar(64) collate "C", range_no int, df int not null, top real not null, held sparsevec(16000) not null, primary key (term, range_no));
create unlogged table light (term varchar(64) collate "C", segment int, df int not null, chunks int[] not null, packed int[] not null, primary key (term, segment));
-- Where a file's chunks are, how many words they hold, and how many the files before it in its segment hold. A folder of
-- the base is two seeks, its chunks and its words two subtractions; what it holds of the partial passes is a range of the key.
create unlogged table files (base boolean, path text collate "C", first_chunk int, last_chunk int not null, words_before bigint not null, words int not null,
  primary key (base, path, first_chunk) include (last_chunk, words_before, words));
