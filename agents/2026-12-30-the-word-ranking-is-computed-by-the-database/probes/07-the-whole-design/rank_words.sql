-- One statement for one word search: the statistics of what the caller reads, then the best k chunks under them.
-- p_lo/p_hi are the caller's readable path ranges, half open; they may touch, overlap or nest. No range reads nothing.
-- Reading everything is asked for by name, so a list lost on the way in is refused and never read as everything.
-- The first row answered is the statistics, and the rest are the k best chunks, ties to the lower number.
-- p_counters adds what the search did. Those counts depend on hidden files, so they are for measuring alone.

-- The readable positions of one range, from closed intervals cut to it.
create or replace function readable_bits(p_from int[], p_to int[]) returns bit varying language sql immutable as $$
  select bit_or(((~(0::bit(16000)))::bit varying >> (f - 1)) & ~((~(0::bit(16000)))::bit varying >> t)) from unnest(p_from, p_to) u(f, t) $$;

-- The positions of the set bits, in order.
create or replace function positions(p_marks bit varying) returns int[] language sql immutable as $$
  select array_agg(p order by p) from (select sum(length(e) + 1) over (rows unbounded preceding)::int p from unnest(string_to_array(p_marks::text, '1')) e) q where p <= length(p_marks) $$;

-- The numbers of a vector at some positions. Turning a whole vector into an array costs what sixty single reads do.
create or replace function picked(p_vector vector, p_offs int[]) returns real[] language plpgsql immutable set jit = off as $f$
declare v real[];
begin
  if cardinality(p_offs) <= 60 then return array(select (subvector(p_vector, x, 1)::real[])[1] from unnest(p_offs) with ordinality u(x, n) order by n); end if;
  v := p_vector::real[];
  return array(select v[x] from unnest(p_offs) with ordinality u(x, n) order by n);
end $f$;

-- The caller's readable numbers as closed intervals, each inside one range, in number order, and how many chunks and
-- words the files under them hold, dead ones counted. One statement whatever the number of path ranges.
create or replace function readable_intervals(p_lo text[], p_hi text[], out ranges int[], out f int[], out t int[], out chunks bigint, out words bigint)
language sql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off as $$
  with asked as materialized (
    -- Path ranges that touch, overlap or nest are one range, so no file under two of them is counted twice.
    select min(lo collate "C") lo, max(hi collate "C") hi from (
        select lo, hi, sum(case when lo collate "C" <= reach then 0 else 1 end) over (order by lo collate "C", hi collate "C") run from (
            select lo, hi, max(hi collate "C") over (order by lo collate "C", hi collate "C" rows between unbounded preceding and 1 preceding) reach from unnest(p_lo, p_hi) u(lo, hi) where lo collate "C" < hi) y) x group by run),
  pieces as materialized (
    select a.first_chunk f, b.last_chunk t, b.words_before + b.words - a.words_before words from asked g,
      lateral (select first_chunk, words_before from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 1) a,
      lateral (select last_chunk, words_before, words from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) b
    union all
    select x.first_chunk, x.last_chunk, x.words from asked g,
      lateral (select first_chunk, last_chunk, words from files where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x),
  runs as (select f, t, sum(case when f = before + 1 then 0 else 1 end) over (order by f) run from (select f, t, lag(t) over (order by f) before from pieces) p),
  merged as (select min(f) f, max(t) t from runs group by run),
  cut as (select r, greatest(m.f - r * 16000::bigint, 1)::int f, least(m.t - r * 16000::bigint, 16000)::int t from merged m, generate_series((m.f - 1) / 16000, (m.t - 1) / 16000) r)
  select array_agg(r order by r, f), array_agg(f order by r, f), array_agg(t order by r, f), (select sum(p.t - p.f + 1) from pieces p), (select sum(p.words) from pieces p) from cut $$;

drop function if exists rank_words(text[], int, text[], text[]);
create or replace function rank_words(p_terms text[], p_k int, p_lo text[], p_hi text[], p_everything boolean default false, p_counters boolean default false,
  out chunk int, out score bigint, out statistics json) returns setof record
language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set plan_cache_mode = force_generic_plan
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
  v_ref int; v_word vector; v_sum vector; v_cut vector; v_dead vector; v_bits bit varying; v_gone bit varying; v_marks bit varying;
  v_theta bigint := 0; v_hits bigint; v_offs int[]; v_norms float8[]; v_sums bigint[]; v_seed boolean; v_chunks int[] := '{}'; v_best bigint[] := '{}';
  v_visited int := 0; v_marked int := 0; v_scored bigint := 0; v_counted int := 0; v_words int := cardinality(p_terms); v_slack float8 := 1 + 2e-7 * (cardinality(p_terms) + 8);
  r record; i int; v_w int;
begin
  if p_terms is null or p_k is null or p_k < 1 or (not p_everything and (p_lo is null or p_hi is null or cardinality(p_lo) <> cardinality(p_hi))) then
    raise exception 'a word search needs words, a count of one or more, and the path ranges the caller reads' using errcode = 'invalid_parameter_value';
  end if;
  -- 1. What the caller reaches.
  if p_everything then
    select array_agg(first_range order by first_range), array_agg(last_range order by first_range) into v_from, v_to from segments;
    select coalesce(sum(g.n), 0), coalesce(sum(g.total_dl), 0) into v_n, v_total from unnest(v_from, v_to) s(a, b) cross join lateral (select n, total_dl from ranges where range_no between s.a and s.b offset 0) g;
  else
    select x.ranges, x.f, x.t, coalesce(x.chunks, 0), coalesce(x.words, 0) into v_ir, v_f, v_t, v_n, v_total from readable_intervals(p_lo, p_hi) x;
    select array_agg(q.no order by q.no), array_agg(q.a order by q.no), array_agg(q.b order by q.no), array_agg(q.whole order by q.no) into v_ranges, v_a, v_b, v_whole
      from (select u.no, min(o)::int a, max(o)::int b, sum(u.t - u.f + 1) = c_width whole from unnest(v_ir, v_f, v_t) with ordinality u(no, f, t, o) group by u.no) q;
    select array_agg(x.a order by x.a), array_agg(x.b order by x.a) into v_from, v_to
      from (select min(no) a, max(no) b from (select no, no - row_number() over (order by no) run from unnest(v_ranges) u(no)) y group by run) x;
  end if;
  -- The dead numbers of a range read whole are two stored counts.
  select coalesce(array_agg(d.range_no), '{}'), v_n - coalesce(sum(d.n) filter (where p_everything or c.whole), 0), v_total - coalesce(sum(d.total_dl) filter (where p_everything or c.whole), 0)
    into v_dead_ranges, v_n, v_total
    from (select d.* from unnest(v_from, v_to) s(a, b) cross join lateral (select range_no, n, total_dl from dead where range_no between s.a and s.b offset 0) d offset 0) d
      left join unnest(v_ranges, v_whole) c(no, whole) on c.no = d.range_no;
  -- The rows of the words, once: a few short columns a range. The postings themselves stay where they are.
  -- The lateral with OFFSET 0 leaves one plan, a seek by word and range; a plain join was planned by range alone.
  select array_agg(h.range_no), array_agg(q.o::int), array_agg(h.df), array_agg(h.top) into v_mr, v_mw, v_md, v_mt
    from unnest(p_terms) with ordinality q(term, o) cross join unnest(v_from, v_to) s(a, b)
      cross join lateral (select range_no, df, top from heavy where term = q.term and range_no between s.a and s.b offset 0) h;
  select array_agg(c order by word, c), array_agg(p order by word, c), array_agg(word order by word, c) into v_lc, v_lp, v_lw
    from (select q.o::int word, u.c, u.p from unnest(p_terms) with ordinality q(term, o) cross join segments s
        cross join lateral (select chunks, packed from light where term = q.term and segment = s.segment offset 0) l, unnest(l.chunks, l.packed) u(c, p)) x
    where p_everything or (x.c - 1) / c_width in (select no from unnest(v_ranges) u(no));

  -- 2. The statistics of what the caller reads. A range read whole with nothing dead gives its stored counts;
  --    any other range of the words is counted from its bits.
  select array_agg(coalesce(k.df, 0) order by q.o) into v_dfs from unnest(p_terms) with ordinality q(term, o) left join (
      select m.w, sum(m.df) df from (
          select no, w, df from unnest(v_mr, v_mw, v_md) x(no, w, df)
          union all select (c - 1) / c_width, w, 1 from unnest(v_lc, v_lw) y(c, w)) m
        left join unnest(v_ranges, v_whole) c(no, whole) using (no) left join unnest(v_dead_ranges) d(no) using (no)
      where (p_everything or c.whole) and d.no is null group by m.w) k on k.w = q.o;
  for r in
    select no, c.a, c.b, p_everything or c.whole as whole, d.no is not null as has_dead, m.words, l.offs, l.light
      from (select no, array_agg(w) words from unnest(v_mr, v_mw) x(no, w) group by no) m
      full join (select (c - 1) / c_width no, array_agg((c - 1) % c_width) offs, array_agg(w) light from unnest(v_lc, v_lw) y(c, w) group by 1) l using (no)
      full join unnest(v_dead_ranges) d(no) using (no) left join unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) using (no)
      where (d.no is not null or not (p_everything or c.whole)) and (m.no is not null or l.no is not null or not (p_everything or c.whole))
  loop
    v_counted := v_counted + 1;
    v_bits := case when r.whole then c_all else readable_bits(v_f[r.a:r.b], v_t[r.a:r.b]) end;
    if r.has_dead then
      v_dead := (select d.held::vector from dead d where d.range_no = r.no);
      v_gone := binary_quantize(v_dead);
      if not r.whole then
        -- A dead number is held as its length plus one. A half range at a time keeps the sum of a vector exact.
        v_hits := bit_count(v_bits & v_gone);
        v_n := v_n - v_hits;
        v_total := v_total + v_hits - (select sum(-(subvector(v_dead, s.a, s.b - s.a + 1) <#> subvector(v_ones, 1, s.b - s.a + 1))) from unnest(v_f[r.a:r.b], v_t[r.a:r.b]) u(f, t), lateral (values (u.f, least(u.t, 8000)), (greatest(u.f, 8001), u.t)) s(a, b) where s.a <= s.b);
      end if;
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
  -- An idf is kept to 2^-20, which hides the last place of a logarithm, and is never 0 for a word that is there.
  v_idfs := array(select case when df = 0 then 0 else greatest(1, round(ln(1 + (v_n - df + 0.5::float8) / (df + 0.5::float8)) * 1048576)) / 1048576 end from unnest(v_dfs) with ordinality u(df, o) order by o);

  -- 3. The ranking: ranges by falling bound, until one cannot reach the k-th score.
  if coalesce((select max(df) from unnest(v_dfs) u(df)), 0) > 0 then
  v_scales := array(select idf * 2.2 * greatest(1.0, v_avg / c_pivot) / (4095.0 * 4096.0) * v_slack from unnest(v_idfs) with ordinality u(idf, o) order by o);
  -- Sums are kept in units of the first word of the greatest count, so that word is added as it is stored.
  v_ref := (select o from unnest(v_dfs) with ordinality u(df, o) order by df desc, o limit 1);
  v_scale_vectors := array(select array_fill((s / v_scales[v_ref])::real, array[c_width])::vector from unnest(v_scales) with ordinality u(s, o) order by o);
  v_cut := array_fill(0::real, array[c_width])::vector;
  for r in
    with met as (
      select no, w, top::float8, null::int la, null::int lb from unnest(v_mr, v_mw, v_mt) x(no, w, top)
      union all
      select (u.c - 1) / c_width, u.w, max(u.p), min(u.o)::int, max(u.o)::int from unnest(v_lc, v_lp, v_lw) with ordinality u(c, p, w, o) group by 1, 2)
    select no, c.a, c.b, p_everything or c.whole as whole, sum(v_scales[m.w] * m.top) * c_unit bound, array_agg(m.w order by m.w) words, array_agg(m.la order by m.w) la, array_agg(m.lb order by m.w) lb
    from met m left join unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) using (no)
    group by 1, 2, 3, 4 order by bound desc, no
  loop
    -- A score is rounded once a word, so it may stand above its bound by less than one a word.
    exit when r.bound + v_words < v_theta;
    v_visited := v_visited + 1;
    v_sum := null;
    for i in 1..cardinality(r.words) loop
      v_word := case when r.la[i] is null then (select h.held::vector from heavy h where h.term = p_terms[r.words[i]] and h.range_no = r.no)
        else (select ('{' || string_agg((u.c - r.no * c_width) || ':' || u.p, ',') || '}/16000')::sparsevec::vector from unnest(v_lc[r.la[i]:r.lb[i]], v_lp[r.la[i]:r.lb[i]]) u(c, p)) end;
      if r.words[i] <> v_ref then v_word := v_word * v_scale_vectors[r.words[i]]; end if;
      v_sum := case when v_sum is null then v_word else v_sum + v_word end;
    end loop;
    v_marks := binary_quantize(v_sum - v_cut);
    continue when bit_count(v_marks) = 0;
    if not r.whole then v_marks := v_marks & readable_bits(v_f[r.a:r.b], v_t[r.a:r.b]); end if;
    if r.no = any(v_dead_ranges) then v_marks := v_marks & ~binary_quantize((select d.held::vector from dead d where d.range_no = r.no)); end if;
    v_hits := bit_count(v_marks);
    continue when v_hits = 0;
    v_marked := v_marked + 1;
    -- With no k-th score yet, the k greatest bounds of this range are scored first, alone.
    v_seed := v_theta = 0 and v_hits > p_k;
    v_offs := case when v_seed then (select array_agg(o) from (select o from unnest(v_sum::real[]) with ordinality u(e, o) where get_bit(v_marks, o::int - 1) = 1 order by e desc, o limit p_k) q) else positions(v_marks) end;
    loop
      -- The exact scores of the marked chunks: one integer a word, summed.
      v_norms := array(select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * dl / v_avg)
        from unnest(picked((select g.dls::vector from ranges g where g.range_no = r.no), v_offs)) with ordinality u(dl, n) order by n);
      v_sums := array_fill(0::bigint, array[cardinality(v_offs)]);
      for i in 1..cardinality(r.words) loop
        v_word := case when r.la[i] is null then (select h.held::vector from heavy h where h.term = p_terms[r.words[i]] and h.range_no = r.no)
          else (select ('{' || string_agg((u.c - r.no * c_width) || ':' || u.p, ',') || '}/16000')::sparsevec::vector from unnest(v_lc[r.la[i]:r.lb[i]], v_lp[r.la[i]:r.lb[i]]) u(c, p)) end;
        v_sums := array(select total + trunc(v_idfs[r.words[i]] * tf * 2.2::float8 / (tf + norm) * c_unit + 0.5)::bigint
          from unnest(v_sums, picked(v_word, v_offs), v_norms) with ordinality u(total, held, norm, n), lateral (select (held::int & 4095)::float8 tf offset 0) x order by n);
      end loop;
      v_scored := v_scored + cardinality(v_offs);
      exit when not v_seed;
      v_seed := false;
      v_theta := (select min(s) from unnest(v_sums) u(s));
      v_cut := array_fill((greatest(v_theta - v_words, 0) / c_unit / v_slack / v_scales[v_ref])::real, array[c_width])::vector;
      v_offs := coalesce(positions(v_marks & binary_quantize(v_sum - v_cut)), '{}');
    end loop;
    select v_chunks || coalesce(array_agg(r.no * c_width + o order by o), '{}'), v_best || coalesce(array_agg(s order by o), '{}') into v_chunks, v_best from unnest(v_offs, v_sums) u(o, s) where s >= v_theta;
    if cardinality(v_best) >= 2 * p_k::bigint or (v_theta = 0 and cardinality(v_best) >= p_k) then
      select array_agg(c), array_agg(s), min(s) into v_chunks, v_best, v_theta from (select c, s from unnest(v_chunks, v_best) u(c, s) order by s desc, c limit p_k) q;
      v_cut := array_fill((greatest(v_theta - v_words, 0) / c_unit / v_slack / v_scales[v_ref])::real, array[c_width])::vector;
    end if;
  end loop;
  end if;
  return query select null::int, null::bigint, case when not p_counters then json_build_object('n', v_n, 'total_dl', v_total, 'dfs', v_dfs, 'idfs', v_idfs)
    else json_build_object('n', v_n, 'total_dl', v_total, 'dfs', v_dfs, 'idfs', v_idfs, 'ranges_met', (select count(distinct no) from (select unnest(v_mr) no union all select (unnest(v_lc) - 1) / c_width) x),
    'ranges_counted', v_counted, 'ranges_visited', v_visited, 'ranges_marked', v_marked, 'chunks_scored', v_scored) end;
  return query select c, s, null::json from unnest(v_chunks, v_best) u(c, s) where s > 0 order by s desc, c limit p_k;
end $f$;
