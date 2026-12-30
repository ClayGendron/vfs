-- One statement for one word search: the statistics of what the caller reads, then the best k chunks under them.
-- p_lo/p_hi are the caller's readable path ranges, half open and disjoint; null reads everything.
-- The first row answered is the statistics, and the rest are the k best chunks, ties to the lower number.

-- The readable positions of one range, from closed intervals cut to it.
create or replace function readable_bits(p_from int[], p_to int[]) returns bit varying language sql immutable as $$
  select bit_or(((~(0::bit(16000)))::bit varying >> (f - 1)) & ~((~(0::bit(16000)))::bit varying >> t)) from unnest(p_from, p_to) u(f, t) $$;

-- The caller's readable numbers as closed intervals, each inside one range, in number order, and how many chunks and
-- words the files under them hold, dead ones counted. One statement whatever the number of path ranges.
create or replace function readable_intervals(p_lo text[], p_hi text[], out ranges int[], out f int[], out t int[], out chunks bigint, out words bigint)
language sql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off as $$
  with pieces as materialized (
    select a.first_chunk f, b.last_chunk t, b.words_before + b.words - a.words_before words from unnest(p_lo, p_hi) g(lo, hi),
      lateral (select first_chunk, words_before from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 1) a,
      lateral (select last_chunk, words_before, words from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) b
    union all
    select x.first_chunk, x.last_chunk, x.words from unnest(p_lo, p_hi) g(lo, hi),
      lateral (select first_chunk, last_chunk, words from files where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x),
  runs as (select f, t, sum(case when f = before + 1 then 0 else 1 end) over (order by f) run from (select f, t, lag(t) over (order by f) before from pieces) p),
  merged as (select min(f) f, max(t) t from runs group by run),
  cut as (select r, greatest(m.f, r * 16000 + 1) - r * 16000 f, least(m.t, (r + 1) * 16000) - r * 16000 t from merged m, generate_series((m.f - 1) / 16000, (m.t - 1) / 16000) r)
  select array_agg(r order by r, f), array_agg(f order by r, f), array_agg(t order by r, f), (select sum(p.t - p.f + 1) from pieces p), (select sum(p.words) from pieces p) from cut $$;

create or replace function rank_words(p_terms text[], p_k int, p_lo text[] default null, p_hi text[] default null,
  out chunk int, out score bigint, out statistics json) returns setof record
language plpgsql stable
set jit = off set enable_seqscan = off set plan_cache_mode = force_generic_plan
as $f$
declare
  c_width constant int := 16000;
  c_unit constant float8 := 4294967296;         -- one is 2^32 in a score
  c_pivot constant float8 := 256;               -- the length the stored bounds are taken under
  c_all constant bit varying := (~(0::bit(16000)))::bit varying;
  v_ones vector := array_fill(1::real, array[c_width])::vector;
  v_ir int[]; v_f int[]; v_t int[];                                   -- a partial caller's intervals, cut to ranges
  v_ranges int[]; v_a int[]; v_b int[]; v_whole boolean[];            -- its ranges, their slices of v_f, and whether each is read whole
  v_from int[]; v_to int[];                                           -- the runs of ranges a caller reaches
  v_dead_ranges int[];
  v_mr int[]; v_mw int[]; v_md int[]; v_mt real[];                    -- the ranges a word of many is in: range, word, count, greatest number
  v_lc int[]; v_lp int[]; v_lw int[];                                 -- the postings of the words of few: chunk, number, word
  v_n bigint; v_total float8; v_dfs bigint[]; v_avg float8; v_idfs float8[]; v_scales float8[]; v_scale_vectors vector[];
  v_dense vector[]; v_sum vector; v_cut vector; v_dls vector; v_dead vector; v_bits bit varying; v_gone bit varying; v_marks bit varying;
  v_theta bigint := 0; v_hits bigint; v_offs int[]; v_got int[]; v_scores bigint[]; v_chunks int[] := '{}'; v_best bigint[] := '{}';
  v_visited int := 0; v_marked int := 0; v_scored bigint := 0; v_counted int := 0; v_slack float8 := 1 + 2e-7 * (cardinality(p_terms) + 8);
  r record; i int; v_w int;
begin
  -- 1. What the caller reaches.
  if p_lo is null then
    select array_agg(first_range order by first_range), array_agg(last_range order by first_range) into v_from, v_to from segments;
    select coalesce(sum(g.n), 0), coalesce(sum(g.total_dl), 0) into v_n, v_total from unnest(v_from, v_to) s(a, b) join ranges g on g.range_no between s.a and s.b;
  else
    select x.ranges, x.f, x.t, coalesce(x.chunks, 0), coalesce(x.words, 0) into v_ir, v_f, v_t, v_n, v_total from readable_intervals(p_lo, p_hi) x;
    select array_agg(q.no order by q.no), array_agg(q.a order by q.no), array_agg(q.b order by q.no), array_agg(q.whole order by q.no) into v_ranges, v_a, v_b, v_whole
      from (select u.no, min(o)::int a, max(o)::int b, sum(u.t - u.f + 1) = c_width whole from unnest(v_ir, v_f, v_t) with ordinality u(no, f, t, o) group by u.no) q;
    select array_agg(x.a order by x.a), array_agg(x.b order by x.a) into v_from, v_to
      from (select min(no) a, max(no) b from (select no, no - row_number() over (order by no) run from unnest(v_ranges) u(no)) y group by run) x;
  end if;
  select coalesce(array_agg(d.range_no), '{}') into v_dead_ranges from unnest(v_from, v_to) s(a, b) join dead d on d.range_no between s.a and s.b;
  -- The rows of the words, once: a few short columns a range. The postings themselves stay where they are.
  select array_agg(h.range_no), array_agg(q.o::int), array_agg(h.df), array_agg(h.top) into v_mr, v_mw, v_md, v_mt
    from unnest(p_terms) with ordinality q(term, o) cross join unnest(v_from, v_to) s(a, b) join heavy h on h.term = q.term and h.range_no between s.a and s.b;
  select array_agg(c order by word, c), array_agg(p order by word, c), array_agg(word order by word, c) into v_lc, v_lp, v_lw
    from (select q.o::int word, u.c, u.p from unnest(p_terms) with ordinality q(term, o) join light l on l.term = q.term join segments s using (segment), unnest(l.chunks, l.packed) u(c, p)) x
    where p_lo is null or (x.c - 1) / c_width in (select no from unnest(v_ranges) u(no));

  -- 2. The statistics of what the caller reads. A range read whole with nothing dead gives its stored counts;
  --    any other range of the words is counted from its bits.
  select array_agg(coalesce(k.df, 0) order by q.o) into v_dfs from unnest(p_terms) with ordinality q(term, o) left join (
      select m.w, sum(m.df) df from (
          select no, w, df from unnest(v_mr, v_mw, v_md) x(no, w, df)
          union all select (c - 1) / c_width, w, 1 from unnest(v_lc, v_lw) y(c, w)) m
        left join unnest(v_ranges, v_whole) c(no, whole) using (no) left join unnest(v_dead_ranges) d(no) using (no)
      where (p_lo is null or c.whole) and d.no is null group by m.w) k on k.w = q.o;
  for r in
    select no, c.a, c.b, p_lo is null or c.whole as whole, d.no is not null as has_dead, m.words, l.offs, l.light
      from (select no, array_agg(w) words from unnest(v_mr, v_mw) x(no, w) group by no) m
      full join (select (c - 1) / c_width no, array_agg((c - 1) % c_width) offs, array_agg(w) light from unnest(v_lc, v_lw) y(c, w) group by 1) l using (no)
      full join unnest(v_dead_ranges) d(no) using (no) left join unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) using (no)
      where d.no is not null or not (p_lo is null or c.whole)
  loop
    v_counted := v_counted + 1;
    v_bits := case when r.whole then c_all else readable_bits(v_f[r.a:r.b], v_t[r.a:r.b]) end;
    if r.has_dead then
      select d.held::vector, d.n, d.total_dl into v_dead, v_hits, i from dead d where d.range_no = r.no;
      v_gone := binary_quantize(v_dead);
      if not r.whole then
        v_hits := bit_count(v_bits & v_gone);
        -- A dead number is held as its length plus one.
        i := (select sum(-(subvector(v_dead, u.f, u.t - u.f + 1) <#> subvector(v_ones, 1, u.t - u.f + 1))) from unnest(v_f[r.a:r.b], v_t[r.a:r.b]) u(f, t)) - v_hits;
      end if;
      v_n := v_n - v_hits; v_total := v_total - i;
      v_bits := v_bits & ~v_gone;
    end if;
    foreach v_w in array coalesce(r.words, '{}') loop
      v_dfs[v_w] := v_dfs[v_w] + bit_count(binary_quantize((select h.held::vector from heavy h where h.term = p_terms[v_w] and h.range_no = r.no)) & v_bits);
    end loop;
    if r.offs is not null then
      for v_w, v_hits in select u.w, count(*) from unnest(r.offs, r.light) u(p, w) where get_bit(v_bits, u.p) = 1 group by u.w loop v_dfs[v_w] := v_dfs[v_w] + v_hits; end loop;
    end if;
  end loop;
  v_avg := v_total / nullif(v_n, 0);
  -- An idf is kept to 2^-20, so two libraries' logarithms, one unit apart in the last place, give one number.
  v_idfs := array(select case when df = 0 then 0 else round(ln(1 + (v_n - df + 0.5::float8) / (df + 0.5::float8)) * 1048576) / 1048576 end from unnest(v_dfs) with ordinality u(df, o) order by o);

  -- 3. The ranking: ranges by falling bound, until one cannot reach the k-th score.
  v_scales := array(select idf * 2.2 * greatest(1.0, v_avg / c_pivot) / (4095.0 * 4096.0) * v_slack from unnest(v_idfs) with ordinality u(idf, o) order by o);
  v_scale_vectors := array(select array_fill(s::real, array[c_width])::vector from unnest(v_scales) with ordinality u(s, o) order by o);
  v_cut := array_fill(0::real, array[c_width])::vector;
  for r in
    with met as (
      select no, w, top::float8, null::int la, null::int lb from unnest(v_mr, v_mw, v_mt) x(no, w, top)
      union all
      select (u.c - 1) / c_width, u.w, max(u.p), min(u.o)::int, max(u.o)::int from unnest(v_lc, v_lp, v_lw) with ordinality u(c, p, w, o) group by 1, 2)
    select no, c.a, c.b, p_lo is null or c.whole as whole, sum(v_scales[m.w] * m.top) * c_unit bound, array_agg(m.w order by m.w) words, array_agg(m.la order by m.w) la, array_agg(m.lb order by m.w) lb
    from met m left join unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) using (no)
    group by 1, 2, 3, 4 order by bound desc, no
  loop
    exit when r.bound < v_theta;
    v_visited := v_visited + 1;
    v_sum := null;
    for i in 1..cardinality(r.words) loop
      v_w := r.words[i];
      if r.la[i] is null then
        v_dense[v_w] := (select h.held::vector from heavy h where h.term = p_terms[v_w] and h.range_no = r.no);
      else
        v_dense[v_w] := (select ('{' || string_agg((u.c - r.no * c_width) || ':' || u.p, ',') || '}/16000')::sparsevec::vector from unnest(v_lc[r.la[i]:r.lb[i]], v_lp[r.la[i]:r.lb[i]]) u(c, p));
      end if;
      v_sum := case when v_sum is null then v_dense[v_w] * v_scale_vectors[v_w] else v_sum + v_dense[v_w] * v_scale_vectors[v_w] end;
    end loop;
    v_marks := binary_quantize(v_sum - v_cut);
    continue when bit_count(v_marks) = 0;
    if not r.whole then v_marks := v_marks & readable_bits(v_f[r.a:r.b], v_t[r.a:r.b]); end if;
    if r.no = any(v_dead_ranges) then v_marks := v_marks & ~binary_quantize((select d.held::vector from dead d where d.range_no = r.no)); end if;
    v_hits := bit_count(v_marks);
    continue when v_hits = 0;
    v_marked := v_marked + 1;
    select g.dls::vector into v_dls from ranges g where g.range_no = r.no;
    if v_theta = 0 and v_hits > p_k then
      -- No k-th score yet: score the k greatest bounds of this range alone, and look again.
      select array_agg(o) into v_offs from (select o from unnest(v_sum::real[]) with ordinality u(e, o) where get_bit(v_marks, o::int - 1) = 1 order by e desc, o limit p_k) q;
      select min(s) into v_theta from exact_scores(v_dense, r.words, v_idfs, v_avg, v_dls, v_offs) x(o, s);
      v_scored := v_scored + p_k;
      v_cut := array_fill((v_theta / c_unit / v_slack)::real, array[c_width])::vector;
      v_marks := v_marks & binary_quantize(v_sum - v_cut);
    end if;
    select array_agg(p) into v_offs from (select sum(length(e) + 1) over (rows unbounded preceding)::int p from unnest(string_to_array(v_marks::text, '1')) e) q where p <= c_width;
    continue when v_offs is null;
    select array_agg(x.o), array_agg(x.s) into v_got, v_scores from exact_scores(v_dense, r.words, v_idfs, v_avg, v_dls, v_offs) x(o, s) where x.s >= v_theta;
    v_scored := v_scored + cardinality(v_offs);
    continue when v_got is null;
    v_chunks := v_chunks || array(select r.no * c_width + o from unnest(v_got) with ordinality u(o, n) order by n);
    v_best := v_best || v_scores;
    if cardinality(v_best) >= 2 * p_k or (v_theta = 0 and cardinality(v_best) >= p_k) then
      select array_agg(c), array_agg(s), min(s) into v_chunks, v_best, v_theta from (select c, s from unnest(v_chunks, v_best) u(c, s) order by s desc, c limit p_k) q;
      v_cut := array_fill((v_theta / c_unit / v_slack)::real, array[c_width])::vector;
    end if;
  end loop;
  return query select null::int, null::bigint, json_build_object('n', v_n, 'total_dl', v_total, 'dfs', v_dfs, 'idfs', v_idfs, 'ranges_met', (select count(distinct no) from (select unnest(v_mr) no union all select (unnest(v_lc) - 1) / c_width) x),
    'ranges_counted', v_counted, 'ranges_visited', v_visited, 'ranges_marked', v_marked, 'chunks_scored', v_scored);
  return query select c, s, null::json from unnest(v_chunks, v_best) u(c, s) where s > 0 order by s desc, c limit p_k;
end $f$;

-- The exact score of the chunks at p_offs of one range: one integer a word, summed.
create or replace function exact_scores(p_dense vector[], p_words int[], p_idfs float8[], p_avg float8, p_dls vector, p_offs int[],
  out o int, out s bigint) returns setof record language plpgsql stable set jit = off as $f$
declare w int; v real[]; v_n int := cardinality(p_offs); v_sums bigint[]; v_norms float8[];
begin
  if v_n > 60 then
    v := p_dls::real[];
    v_norms := array(select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * v[x] / p_avg) from unnest(p_offs) with ordinality u(x, n) order by n);
  else
    v_norms := array(select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * (subvector(p_dls, x, 1)::real[])[1] / p_avg) from unnest(p_offs) with ordinality u(x, n) order by n);
  end if;
  v_sums := array_fill(0::bigint, array[v_n]);
  foreach w in array p_words loop
    if v_n > 60 then
      v := p_dense[w]::real[];
      v_sums := array(select sum_ + trunc(p_idfs[w] * tf * 2.2::float8 / (tf + norm) * 4294967296 + 0.5)::bigint
        from unnest(p_offs, v_sums, v_norms) with ordinality u(x, sum_, norm, n), lateral (select (v[x]::int & 4095)::float8 tf offset 0) t order by n);
    else
      v_sums := array(select sum_ + trunc(p_idfs[w] * tf * 2.2::float8 / (tf + norm) * 4294967296 + 0.5)::bigint
        from unnest(p_offs, v_sums, v_norms) with ordinality u(x, sum_, norm, n), lateral (select ((subvector(p_dense[w], x, 1)::real[])[1]::int & 4095)::float8 tf offset 0) t order by n);
    end if;
  end loop;
  return query select * from unnest(p_offs, v_sums);
end $f$;
