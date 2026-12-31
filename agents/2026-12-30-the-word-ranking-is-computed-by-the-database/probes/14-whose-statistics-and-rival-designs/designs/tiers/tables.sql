-- What this design keeps, made from the corpus's tables. A posting's strength is its bound under a length of 256 words, in 4,095ths,
-- and its level is one of six, numbered 2 to 7: the greatest l with strength >= edge(l). A chunk without the word has level 0, and 1 is not used,
-- so that `x or y` tells whether the word is there, and `x` alone whether it is strong.
-- tier: the levels of one word over one range of 16,000 chunks, as three strings of bits (4, 2 and 1), and the word's counts in chunk order.
-- A word in one chunk of twenty or more keeps its bits as they are (x, y, z), and a rarer one keeps them compressed (sx, sy, sz).
-- The counts stand in the row (tfs), or beside the table when the row would not fit one page (far). A count of 255 or more is in big.
create unlogged table tier (term varchar(64) collate "C" not null, range_no int not null, df int not null, x varbit, y varbit, z varbit, sx varbit, sy varbit, sz varbit, tfs bytea, far bytea, big int[]);
alter table tier alter x set storage plain, alter y set storage plain, alter z set storage plain, alter sx set storage main, alter sy set storage main, alter sz set storage main, alter tfs set storage plain, alter far set storage external;
alter table tier set (toast_tuple_target = 128);
create or replace function edges() returns int[] language sql immutable as $$ select '{0,0,2048,2867,3276,3563,3809}'::int[] $$;
create or replace function cut(l int) returns vector language sql immutable as $$ select array_fill(greatest(0, (edges())[l] * 4096 - 0.5)::real, array[16000])::vector $$;

-- lens: the lengths of 2,000 chunks, two bytes each as a half float.
create unlogged table lens (block_no int not null, dls bytea not null);
alter table lens alter dls set storage plain;
insert into lens select range_no * 8 + j, substring(b from 5 + j * 4000 for 4000) from (select range_no, halfvec_send(dls) b from ranges order by range_no offset 0) r cross join generate_series(0, 7) j;
create unique index lens_key on lens (block_no);

-- gone: which chunks of a range still count, and the words that left with the first, the first two, ... of those that do not.
create unlogged table gone (range_no int primary key, alive varbit not null, words int[] not null);
insert into gone select range_no, ~binary_quantize(v)::varbit, (select array_agg(s order by o) from (select o, sum(e - 1) over (order by o)::int s from unnest(v::real[]) with ordinality u(e, o) where e > 0) w) from (select range_no, held::vector v from dead offset 0) d;

insert into tier select term, range_no, df, case when df >= 800 then b4 end, case when df >= 800 then b2 end, case when df >= 800 then b1 end, case when df < 800 then b4 end, case when df < 800 then b2 end, case when df < 800 then b1 end,
    case when df <= 1900 then p.tfs end, case when df > 1900 then p.tfs end, p.big
  from (select term, range_no, df, held, held::vector v from heavy order by term, range_no offset 0) h
  cross join (select cut(2) c2, cut(3) c3, cut(4) c4, cut(5) c5, cut(6) c6, cut(7) c7 offset 0) c
  cross join lateral (select binary_quantize(v - c2) g2, binary_quantize(v - c3) g3, binary_quantize(v - c4) g4, binary_quantize(v - c5) g5, binary_quantize(v - c6) g6, binary_quantize(v - c7) g7 offset 0) g
  cross join lateral (select g4::varbit b4, ((g2 & ~g4) | g6)::varbit b2, ((g3 & ~g4) | (g5 & ~g6) | g7)::varbit b1 offset 0) l
  cross join lateral (select decode(string_agg(lpad(to_hex(least(tf, 255)), 2, '0'), '' order by o), 'hex') tfs, array_agg((o::int << 12) | tf order by o) filter (where tf >= 255) big
    from (select o, split_part(e, ':', 2)::float8::int & 4095 tf from unnest(string_to_array(trim('{' from split_part(held::text, '}', 1)), ',')) with ordinality u(e, o) offset 0) q) p;
create unique index tier_key on tier (term, range_no) include (df);

-- levels: how many chunks of a segment hold the word at each level.
create unlogged table levels (term varchar(64) collate "C", segment int, held bigint[] not null, primary key (term, segment));
insert into levels select term, segment, array[sum(bit_count(~x & ~y & z)), sum(bit_count(~x & y & ~z)), sum(bit_count(~x & y & z)), sum(bit_count(x & ~y & ~z)), sum(bit_count(x & ~y & z)), sum(bit_count(x & y & ~z)), sum(bit_count(x & y & z))]
  from (select term, range_no, coalesce(x, sx) x, coalesce(y, sy) y, coalesce(z, sz) z from tier offset 0) t join segments on range_no between first_range and last_range group by 1, 2;

-- strong: the strongest postings of a word in a segment, strongest first, in rows of 16, 48, 192, 768, 3,072 and 12,288: chunk, and length * 4096 + count.
create unlogged table strong (term varchar(64) collate "C", segment int, part int, top int not null, least int not null, postings int not null, chunks int[] not null, held int[] not null, primary key (term, segment, part));
insert into strong select term, segment, part, max(b), min(b), count(*), array_agg(chunk order by b desc, chunk), array_agg(dl * 4096 + tf order by b desc, chunk) from (
    select term, segment, chunk, b, tf, (select (((h & 1023) | 1024) * power(2::float8, (h >> 10) - 25))::int from lens l, lateral (select get_byte(dls, 2 * ((chunk - 1) % 2000)) * 256 + get_byte(dls, 2 * ((chunk - 1) % 2000) + 1) h) y where block_no = (chunk - 1) / 2000) dl,
      case when n <= 16 then 0 when n <= 64 then 1 when n <= 256 then 2 when n <= 1024 then 3 when n <= 4096 then 4 else 5 end part
    from (select h.term, s.segment, h.range_no * 16000 + split_part(e, ':', 1)::int chunk, split_part(e, ':', 2)::float8::int >> 12 b, split_part(e, ':', 2)::float8::int & 4095 tf, w.most,
          row_number() over (partition by h.term, s.segment order by split_part(e, ':', 2)::float8::int >> 12 desc, h.range_no * 16000 + split_part(e, ':', 1)::int) n
        from (select term, segment, greatest(64, least(16384, df / 8)) most, df from (select term, segment, (select sum(q) from unnest(held) q) df from levels) a where df >= 256) w
          join segments s using (segment) join heavy h on h.term = w.term and h.range_no between s.first_range and s.last_range
          cross join lateral unnest(string_to_array(trim('{' from split_part(h.held::text, '}', 1)), ',')) e
        where split_part(e, ':', 2)::float8 >= 2867 * 4096) p
    where n <= most) q group by 1, 2, 3;

-- spots: where the files under a folder stand, a row a segment. Their numbers are one interval, because a segment is numbered in path order.
create unlogged table spots (path text collate "C" not null, segment int not null, first_chunk int not null, last_chunk int not null, words_before bigint not null, words_to bigint not null);
insert into spots select left(d.path, p.at), d.segment, min(d.f), max(d.t), min(d.b), max(d.e) from (
    select x.path, s.segment, min(x.first_chunk) f, max(x.last_chunk) t, min(x.words_before) b, max(x.words_before + x.words) e
      from (select left(path, length(path) - position('/' in reverse(path)) + 1) path, first_chunk, last_chunk, words_before, words from files offset 0) x
        join segments s on (x.first_chunk - 1) / 16000 between s.first_range and s.last_range group by 1, 2) d
  cross join lateral (select n at from generate_series(1, length(d.path)) n where substr(d.path, n, 1) = '/') p group by 1, 2 order by 1, 2;
create unique index spots_key on spots (path, segment) include (first_chunk, last_chunk, words_before, words_to);
