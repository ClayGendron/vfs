-- What the design keeps beside the corpus's own tables.
-- `words` stands beside `heavy`: a row a word and range, everything a search asks of the word there in one page.
--   A range with 1,000 postings or more holds three planes of bits: together they give each chunk a level from 0 (no such word) to 7
--   (its bound is over the sixth cut), with the counts of holders before each 1,000 positions, and half a byte of tf a posting in the order of positions.
--   A tf of 15 or more is 15 there, and stands in `large` as position * 4096 + tf.
--   A range with fewer holds the positions in order, and level * 4096 + tf beside each.
create unlogged table words (term varchar(64) collate "C", range_no int, df int not null, top real not null,
  b0 varbit, b1 varbit, b2 varbit, ranks int2[], tfs bytea, large int[], pos int2[], packed int2[], primary key (term, range_no) include (df, top));
alter table words alter b0 set storage plain, alter b1 set storage plain, alter b2 set storage plain, alter ranks set storage plain, alter tfs set storage external, alter large set storage external, alter pos set storage plain, alter packed set storage plain, set (toast_tuple_target = 8160);
-- Lengths two bytes a chunk, 960 to a row, so one length costs one small row.
create unlogged table lengths (piece int primary key, dls bytea not null);
alter table lengths alter dls set storage plain;
-- The dead numbers of a range: as bits, and as positions with the words lost up to each, for counting any run of them by two searches.
create unlogged table gone (range_no int primary key, n int not null, total_dl bigint not null, bits varbit not null, pos int2[] not null, lost int[] not null);
alter table gone alter bits set storage plain, alter pos set storage external, alter lost set storage external, set (toast_tuple_target = 8160);
-- The folders at every depth, path with its last slash. The files of one segment are numbered in path order, so what a folder holds of the base or of one pass
-- is one run of numbers, and all its runs stand together: a grant on a folder is one seek.
create unlogged table folders (path text collate "C", first_chunk int, last_chunk int not null, words_before bigint not null, words bigint not null);
alter table folders add primary key (path, first_chunk) include (last_chunk, words_before, words);
-- The files of the partial passes.
create unlogged table later (path text collate "C", first_chunk int, last_chunk int not null, words_before bigint not null, words int not null, primary key (path, first_chunk) include (last_chunk, words_before, words));

insert into words
  with cuts as materialized (select array_agg(array_fill((ceil(c * 4095) * 4096)::real, array[16000])::vector order by c) c from unnest(array[.5, .6, .7, .8, .88, .94]) c),
  zero as materialized (select array_fill(0::real, array[16000])::vector z)
  select term, range_no, df, top, (held & ~n1) | (n2 & ~n3) | (n4 & ~n5) | n6, (n1 & ~n3) | n5, n3,
    (select array_agg(bit_count(substring(held from 1 for 1000 * i))::int2 order by i) from generate_series(0, 15) i), t.tfs, t.large
    from (select h.*, binary_quantize(v) held, binary_quantize(v - c[1]) n1, binary_quantize(v - c[2]) n2, binary_quantize(v - c[3]) n3, binary_quantize(v - c[4]) n4, binary_quantize(v - c[5]) n5, binary_quantize(v - c[6]) n6
        from (select term, range_no, df, top, held::vector v from heavy where df >= 1000 offset 0) h, cuts offset 0) x,
      lateral (select decode(string_agg(to_hex(least(tf, 15)), '' order by p) || case when count(*) % 2 = 1 then '0' else '' end, 'hex') tfs, array_agg((p * 4096 + tf)::int order by p) filter (where tf >= 15) large
        from (select p, e::int & 4095 tf from unnest(v::real[]) with ordinality u(e, p) where e > 0) y) t;
insert into words (term, range_no, df, top, pos, packed)
  select term, range_no, df, top, t.pos, t.packed from heavy h, lateral (select array_agg(p::int2 order by p) pos, array_agg((width_bucket((e::int / 4096)::int, array[2048, 2457, 2867, 3276, 3604, 3850]) + 1) * 4096 + (e::int & 4095) order by p)::int2[] packed
    from (select split_part(x, ':', 1)::int p, split_part(x, ':', 2)::float8 e from string_to_table(split_part(trim(leading '{' from held::text), '}', 1), ',') x) y) t where df < 1000;
insert into lengths select range_no * 17 + (p - 1) / 960, string_agg(decode(lpad(to_hex(dl::int), 4, '0'), 'hex'), '' order by p) from ranges, unnest(dls::real[]) with ordinality u(dl, p) group by 1;
insert into gone select range_no, n, total_dl, binary_quantize(held::vector), t.pos, t.lost from dead, lateral (select array_agg(p::int2 order by p) pos, array_agg(lost::int order by p) lost
  from (select p, sum(e - 1) over (order by p) lost from unnest(held::vector::real[]) with ordinality u(e, p) where e > 0) y) t;
insert into folders select left(path, at), min(first_chunk), max(last_chunk), min(words_before), sum(words)
  from files f, segments s, lateral (select sum(length(x) + 1) over (rows unbounded preceding)::int at, lead(1) over () is not null inner_part from string_to_table(path, '/') x) d
  where inner_part and first_chunk between s.first_range * 16000 + 1 and (s.last_range + 1) * 16000 group by 1, s.segment order by 1, 2;
insert into later select path, first_chunk, last_chunk, words_before, words from files where not base order by path;
