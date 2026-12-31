-- A run of bytes cut into rows of 8,000, so a row fills a page. Every list below stands somewhere in it, named by its place in the run.
-- Rows are added and never changed: a pass writes its own after the last one, and the nightly rebuild writes a new run.
create unlogged table store (page int primary key, data bytea not null);
alter table store alter column data set storage plain;
-- A word in one segment. A word of 128 postings or fewer stands here whole. Of a longer one: where its lists are, the first chunk
-- of every 4,096 postings, the bounds of its best list; and, for a word of thousands, how many postings each tier has in each stripe.
create unlogged table words (term varchar(64) collate "C", segment int, df int not null, head bytea not null, tiers bytea, strong bytea, primary key (term, segment));
alter table words alter column head set storage external, alter column tiers set storage external, alter column strong set storage external;
-- Where the chunks of a folder are in one segment: first, last, the words before them, the words through them.
create unlogged table folders (path text collate "C", segment int, place bytea not null, primary key (path, segment) include (place));
-- One row, replaced by each pass: the segments with their lengths' places, the classes of length, and the lists of dead numbers.
create unlogged table info (one int primary key, info bytea not null);

create function k_open(p_terms text[], p_all boolean, p_folders text[], p_files text[], p_lo text[], p_hi text[], p_strong boolean,
  out stats bytea, out info bytea, out heads bytea, out places bytea, out spans bigint[], out befores bigint[], out counts bigint[])
language plpgsql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_hashjoin = off set enable_mergejoin = off set enable_memoize = off set plan_cache_mode = force_generic_plan
as $f$
begin
  stats := (select int8send(s.chunks) || int8send(s.words) from corpus_statistics s)
    || (select string_agg(int8send(coalesce((select c.df from corpus_words c where c.term = q.t), 0)), '' order by q.o) from unnest(p_terms) with ordinality q(t, o));
  info := (select i.info from info i where i.one = 1);
  heads := (select string_agg(int4send(q.o::int) || int4send(w.segment) || int4send(length(w.head)) || int4send(length(w.tiers)) || w.head || w.tiers, '')
    from unnest(p_terms) with ordinality q(t, o) cross join lateral (select segment, head, case when p_all then coalesce(case when p_strong then strong else words.tiers end, '') else ''::bytea end tiers from words where term = q.t offset 0) w);
  if p_all then return; end if;
  if cardinality(p_folders) > 0 then places := (select string_agg(f.place, '') from folders f where f.path = any (p_folders)); end if;
  if cardinality(p_files) + cardinality(p_lo) > 0 then
    select array_agg(x.a::bigint << 32 | x.b), array_agg(x.w), array_agg(x.n) into spans, befores, counts from (
        select first_chunk a, last_chunk b, words_before w, words::bigint n from files where base and path = any (p_files)
        union all select first_chunk, last_chunk, words_before, words from files where not base and path = any (p_files)
        union all select a.first_chunk, b.last_chunk, a.words_before, b.words_before + b.words - a.words_before from unnest(p_lo, p_hi) g(lo, hi),
          lateral (select first_chunk, words_before from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 1) a,
          lateral (select last_chunk, words_before, words from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) b
        union all select x.* from unnest(p_lo, p_hi) g(lo, hi), lateral (select first_chunk, last_chunk, words_before, words from files where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x) x;
  end if;
end $f$;

-- The bytes asked for, in the order asked: a row of the store once, then its slices. p_first says where a row's slices begin.
create function k_read(p_page int[], p_first int[], p_off int[], p_len int[], p_a int, p_b int) returns bytea
language plpgsql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_hashjoin = off set enable_mergejoin = off set enable_memoize = off set plan_cache_mode = force_generic_plan
as $f$
begin
  return (select string_agg(x.d, '') from generate_series(p_a, p_b) i cross join lateral (
    select case when p_first[i + 1] = p_first[i] + 1 then substr(s.data, p_off[p_first[i]], p_len[p_first[i]])
      else (select string_agg(substr(s.data, p_off[j], p_len[j]), '') from generate_series(p_first[i], p_first[i + 1] - 1) j) end d
    from store s where s.page = p_page[i] offset 0) x);
end $f$;

-- How many postings each tier of some words has in each stripe, for a caller of part who turns out to read much.
create function k_tiers(p_terms text[], p_strong boolean) returns bytea
language plpgsql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_hashjoin = off set enable_mergejoin = off set enable_memoize = off set plan_cache_mode = force_generic_plan
as $f$
begin
  return (select string_agg(int4send(q.o::int) || int4send(w.segment) || int4send(length(w.tiers)) || w.tiers, '')
    from unnest(p_terms) with ordinality q(t, o) cross join lateral (select segment, case when p_strong then strong else words.tiers end tiers from words where term = q.t and case when p_strong then strong else words.tiers end is not null offset 0) w);
end $f$;
