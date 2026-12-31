-- The caller's readable numbers as closed intervals, each inside one range, in number order, and how many chunks and
-- words the files under them hold, dead ones counted. One statement whatever the number of path ranges.
create or replace function finer_reach(p_lo text[], p_hi text[], out ranges int[], out f int[], out t int[], out chunks bigint, out words bigint)
language plpgsql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_material = off set plan_cache_mode = force_generic_plan as $f$
begin
  -- Path ranges that touch, overlap or nest are made one, so no file under two of them is counted twice. A list that is
  -- already in order and apart, as a caller's grants mostly are, is only read through.
  if exists (select from (select lo, hi, lag(hi) over () before from unnest(p_lo, p_hi) u(lo, hi)) x where lo collate "C" <= before or lo collate "C" >= hi) then
    select array_agg(z.lo), array_agg(z.hi) into p_lo, p_hi from (select min(lo collate "C") lo, max(hi collate "C") hi from (
        select lo, hi, sum(case when lo collate "C" <= reach then 0 else 1 end) over (order by lo collate "C", hi collate "C") run from (
            select lo, hi, max(hi collate "C") over (order by lo collate "C", hi collate "C" rows between unbounded preceding and 1 preceding) reach from unnest(p_lo, p_hi) u(lo, hi) where lo collate "C" < hi) y) x group by run) z;
  end if;
  with pieces as materialized (
    -- A few files are read one after the other; the end of a longer run is a seek of its own.
    select a.f, coalesce(b.t, a.t) t, coalesce(b.after - a.before, a.words) words
      from unnest(p_lo, p_hi) g(lo, hi)
        cross join lateral (select min(first_chunk) f, max(last_chunk) t, min(words_before) before, sum(x.words) words, count(*) n
          from (select first_chunk, last_chunk, words_before, q.words from files q where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 17) x) a
        left join lateral (select last_chunk t, words_before + q.words after from files q where a.n > 16 and base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) b on true
      where a.n > 0
    union all
    select x.first_chunk, x.last_chunk, x.words from unnest(p_lo, p_hi) g(lo, hi)
      cross join lateral (select first_chunk, last_chunk, q.words from files q where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x where exists (select from segments where segment > 0)),
  merged as (select min(q.f) f, max(q.t) t from (select r.f, r.t, count(*) filter (where r.f is distinct from r.before + 1) over (order by r.f rows unbounded preceding) run from (select p.f, p.t, lag(p.t) over (order by p.f) before from pieces p) r) q group by run),
  cut as (select (m.f - 1) / 16000 r, (m.f - 1) % 16000 + 1 f, (m.t - 1) % 16000 + 1 t from merged m where (m.f - 1) / 16000 = (m.t - 1) / 16000
    union all select r, greatest(m.f - r * 16000::bigint, 1)::int, least(m.t - r * 16000::bigint, 16000)::int from merged m, generate_series((m.f - 1) / 16000, (m.t - 1) / 16000) r where (m.f - 1) / 16000 <> (m.t - 1) / 16000)
  select array_agg(c.r), array_agg(c.f), array_agg(c.t), (select sum(p.t - p.f + 1) from pieces p), (select sum(p.words) from pieces p) into ranges, f, t, chunks, words from (select u.r, u.f, u.t from cut u order by u.r, u.f) c;
end $f$;

create or replace function finer_search(p_terms text[], p_k int, p_lo text[], p_hi text[], p_everything boolean, p_corpus boolean, p_trace boolean default false,
  out chunk int, out score bigint, out trace text) returns setof record
language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_material = off set plan_cache_mode = force_generic_plan
as $f$
declare
  c_width constant int := 16000;
  c_unit constant float8 := 4294967296;         -- one is 2^32 in a score
  c_zero constant bit varying := (0::bit(16000))::bit varying;
  c_vector constant float8 := 60;               -- microseconds to add one word's range as a vector and to open it for reading
  c_cuts constant int[] := array[1,2,3,4,5,6,7, 1,0,0,0,0,0,0, 1,4,0,0,0,0,0, 1,3,0,0,0,0,0, 1,3,5,0,0,0,0, 1,2,4,6,0,0,0, 1,3,5,7,0,0,0];
  v_words constant int := cardinality(p_terms);
  v_ir int[]; v_f int[]; v_t int[]; v_ranges int[]; v_a int[]; v_b int[]; v_whole boolean[]; v_from int[]; v_to int[]; v_gf int[]; v_gt int[];
  v_dead int[]; v_n bigint; v_total float8; v_avg float8; v_dfs bigint[]; v_idfs float8[]; v_scales float8[];
  v_mr int[]; v_mw int[]; v_md int[]; v_mt int[];             -- the rows of the words of many: range, word, count, best bound
  v_lc int[]; v_lp int[]; v_lw int[];                         -- the postings of the words of few: chunk, number, word
  v_heavy int[]; v_h int; v_hterms text[]; v_hidfs float8[]; v_thin boolean[]; v_ups float8[]; v_shares float8[]; v_tops float8[]; v_flat float8[];
  v_values float8[]; v_mass float8[]; v_levels float8[]; v_odds float8[]; v_matched float8; v_guess float8; v_read float8; v_target float8; v_dense boolean; v_wide boolean; v_held text; v_ref int; v_refined float8; v_lists boolean := false; v_ranges_met int; v_inside float8;
  v_need float8; v_proven bigint := 0; v_floor bigint; v_c int[]; v_s bigint[]; v_chunks int[] := '{}'; v_best bigint[] := '{}';
  v_or int[]; v_ob float8[]; v_oa int[]; v_oz int[]; v_reach int; v_at int; v_stop int; v_step int; v_sample int; v_sampled boolean; v_last int; v_intervals float8;
  v_chain text; v_rows text; v_level text; v_most text; v_count text; v_length text; v_score text; v_alive text; v_norms float8[]; v_light float8[]; v_ops int; v_share float8; v_cost float8; v_low float8; v_held_cost float8; v_scoring float8; v_pick text; v_cut int[]; v_built float8 := -1; v_sql text; v_rounds int := 0; v_found bigint; i int; v_clock timestamptz := clock_timestamp(); v_log text := '';
begin
  if p_terms is null or p_k is null or p_k < 1 or (not p_everything and (p_lo is null or p_hi is null or cardinality(p_lo) <> cardinality(p_hi))) then
    raise exception 'a word search needs words, a count of one or more, and the path ranges the caller reads' using errcode = 'invalid_parameter_value';
  end if;
  -- 1. What the caller reaches.
  if p_everything then
    select array_agg(first_range order by first_range), array_agg(last_range order by first_range) into v_from, v_to from segments;
  else
    select x.ranges, x.f, x.t, coalesce(x.chunks, 0), coalesce(x.words, 0) into v_ir, v_f, v_t, v_n, v_total from finer_reach(p_lo, p_hi) x;
    if v_ir is null then return; end if;
    select array_agg(q.no order by q.no), array_agg(q.a order by q.no), array_agg(q.b order by q.no), array_agg(q.whole order by q.no) into v_ranges, v_a, v_b, v_whole
      from (select u.no, min(o)::int a, max(o)::int b, sum(u.t - u.f + 1) = c_width whole from unnest(v_ir, v_f, v_t) with ordinality u(no, f, t, o) group by u.no) q;
    select array_agg(x.a order by x.a), array_agg(x.b order by x.a) into v_from, v_to
      from (select min(no) a, max(no) b from (select no, no - row_number() over (order by no) run from unnest(v_ranges) u(no)) y group by run) x;
  end if;
  select coalesce(array_agg(d.range_no), '{}') into v_dead from unnest(v_from, v_to) s(a, b) cross join lateral (select range_no from gone where range_no between s.a and s.b offset 0) d;
  if p_trace then v_log := v_log || format(' [reach %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
  -- The narrow rows of the words of many, and the postings of the words of few.
  select array_agg(h.range_no), array_agg(q.o::int), array_agg(h.df), array_agg(h.top) into v_mr, v_mw, v_md, v_mt
    from unnest(p_terms) with ordinality q(term, o) cross join unnest(v_from, v_to) s(a, b)
      cross join lateral (select range_no, df, top from heads where term = q.term and range_no between s.a and s.b offset 0) h;
  if p_everything then
    select array_agg(x.c), array_agg(x.p), array_agg(x.w) into v_lc, v_lp, v_lw
      from (select q.o::int w, u.c, u.p from unnest(p_terms) with ordinality q(term, o) cross join segments s
          cross join lateral (select chunks, packed from light where term = q.term and segment = s.segment offset 0) l, unnest(l.chunks, l.packed) u(c, p)) x;
  else
    if v_mr is null or v_words = 1 or exists (select from unnest(p_terms) q(term) cross join segments s cross join lateral (select from light where term = q.term and segment = s.segment offset 0) l) then
    v_gf := array(select no * c_width + f from unnest(v_ir, v_f) with ordinality u(no, f, o) order by o); v_gt := array(select no * c_width + t from unnest(v_ir, v_t) with ordinality u(no, t, o) order by o);
    select array_agg(x.c), array_agg(x.p), array_agg(x.w) into v_lc, v_lp, v_lw
      from (select q.o::int w, u.c, u.p from unnest(p_terms) with ordinality q(term, o) cross join segments s
          cross join lateral (select chunks, packed from light where term = q.term and segment = s.segment offset 0) l, unnest(l.chunks, l.packed) u(c, p)) x
      where x.c <= v_gt[width_bucket(x.c, v_gf)];
    end if;
  end if;
  if v_lc is not null and cardinality(v_dead) > 0 and not p_everything and not p_corpus then
    select array_agg(u.c), array_agg(u.p), array_agg(u.w) into v_lc, v_lp, v_lw
      from (select (c - 1) / c_width no, array_agg(c) cs, array_agg(p) ps, array_agg(w) ws from unnest(v_lc, v_lp, v_lw) x(c, p, w) group by 1 offset 0) l
        left join lateral (select bits from gone where range_no = l.no offset 0) g on true cross join lateral unnest(l.cs, l.ps, l.ws) u(c, p, w)
      where g.bits is null or get_bit(g.bits, (u.c - 1) % c_width) = 0;
  end if;

  if p_trace then v_log := v_log || format(' [words %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
  -- 2. The statistics. A caller of everything reads the whole live index, whose counts are kept.
  if p_everything or p_corpus then
    select chunks, words into v_n, v_total from corpus_statistics;
    v_dfs := array(select coalesce(c.df, 0) from unnest(p_terms) with ordinality q(term, o) left join corpus_words c on c.term = q.term order by q.o);
  else
    if cardinality(v_dead) > 0 then
      -- The dead before a place are counted by their bits, and that count finds how many words they held together.
      select v_n - coalesce(sum(x.n), 0), v_total - coalesce(sum(x.words), 0) into v_n, v_total from (
        select case when c.whole then cardinality(g.sums) else p.n end n, case when c.whole then g.sums[cardinality(g.sums)] else p.words end words
          from unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) cross join lateral (select bits, sums || '{}'::int[] sums from gone where range_no = c.no offset 0) g
            cross join lateral (select sum(r.t - r.f) n, sum(coalesce(g.sums[r.t], 0) - coalesce(g.sums[r.f], 0)) words
              from unnest(v_f[c.a:c.b], v_t[c.a:c.b]) u(f, t), lateral (select bit_count(substring(g.bits from 1 for u.f - 1))::int f, bit_count(substring(g.bits from 1 for u.t))::int t offset 0) r where not c.whole) p) x;
    end if;
    -- A range read whole with nothing dead gives its stored count. In any other the bits of all the words are counted together,
    -- each interval cut out of a word's strings, or out of the three made one where a range has many intervals.
    v_dfs := array(select coalesce(k.df, 0) + coalesce(l.df, 0) from unnest(p_terms) with ordinality q(term, o)
      left join (select w, sum(df)::bigint df from unnest(v_mr, v_mw, v_md) x(no, w, df) join unnest(v_ranges, v_whole) c(no, whole) using (no) where c.whole and no <> all (v_dead) group by w) k on k.w = q.o
      left join (select w, count(*) df from unnest(v_lw) u(w) group by w) l on l.w = q.o order by q.o);
    select array_agg(c.no order by c.no), array_agg(c.a order by c.no), array_agg(c.b order by c.no) into v_or, v_oa, v_oz from unnest(v_ranges, v_a, v_b, v_whole) c(no, a, b, whole) where not c.whole or c.no = any (v_dead);
    if v_or is not null and v_mr is not null then
      v_step := case when cardinality(v_f) > 5 * cardinality(v_ranges) then 1 else 0 end;
      select 'select array[' || string_agg(format('coalesce(sum(n%s), 0)', x.w), ', ' order by x.w) || ']::bigint[] from unnest($1, $2, $3) r(no, a, b)' ||
          string_agg(format(E'\n  left join lateral (select c2, c1, c0 from %s where term = $6[%s] and range_no = r.no offset 0) m%s on true', case when v.thin then 'thin' else 'marks' end, x.w, x.w), '' order by x.w) ||
          case when cardinality(v_dead) > 0 then E'\n  left join lateral (select ~ bits alive from gone where range_no = r.no offset 0) g on true' else '' end ||
          case when v_step = 1 then E'\n  cross join lateral (select ' || string_agg(format('(m%1$s.c2 | m%1$s.c1 | m%1$s.c0)', x.w) || case when cardinality(v_dead) > 0 then ' & coalesce(g.alive, $7)' else '' end || ' h' || x.w, ', ' order by x.w) || ' offset 0) h' else '' end ||
          E'\n  cross join lateral (select ' || string_agg(format(case when v_step = 1 then 'sum(bit_count(substring(h.h%1$s from u.f for u.t - u.f + 1)))'
              else 'sum(bit_count((substring(m%1$s.c2 from u.f for u.t - u.f + 1) | substring(m%1$s.c1 from u.f for u.t - u.f + 1) | substring(m%1$s.c0 from u.f for u.t - u.f + 1))' || case when cardinality(v_dead) > 0 then ' & substring(coalesce(g.alive, $7) from u.f for u.t - u.f + 1)' else '' end || '))' end || ' n%1$s', x.w), ', ' order by x.w) ||
          ' from unnest($4[r.a:r.b], $5[r.a:r.b]) u(f, t)) n', array_agg(x.w order by x.w)
        into v_sql, v_heavy from (select distinct w from unnest(v_mw) u(w)) x join levels v on v.term = p_terms[x.w];
      execute v_sql into v_s using v_or, v_oa, v_oz, v_f, v_t, p_terms, ~ c_zero;
      v_dfs := array(select d.df + coalesce(n.df, 0) from unnest(v_dfs) with ordinality d(df, w) left join unnest(v_heavy, v_s) n(w, df) using (w) order by w);
    end if;
  end if;
  v_avg := v_total / nullif(v_n, 0);
  if coalesce((select max(df) from unnest(v_dfs) u(df)), 0) = 0 then return; end if;
  -- An idf is kept to 2^-20, which hides the last place of a logarithm, and is never 0 for a word that is there.
  v_idfs := array(select case when df = 0 then 0 else greatest(1, round(ln(1 + (v_n - df + 0.5::float8) / (df + 0.5::float8)) * 1048576)) / 1048576 end from unnest(v_dfs) with ordinality u(df, o) order by o);
  -- What one step of a stored bound is worth in a score. Bounds are taken under a length of 256, and a longer average raises them.
  v_scales := array(select idf * 2.2 * greatest(1.0, v_avg / 256) / 4095.0 * (1 + 1e-9) from unnest(v_idfs) with ordinality u(idf, o) order by o);

  if p_trace then v_log := v_log || format(' [statistics %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
  -- 3. The words of many: what each can add at each level, and the share of chunks that stand there.
  select array_agg(x.w order by x.w), array_agg(p_terms[x.w] order by x.w), array_agg(v_idfs[x.w] order by x.w), array_agg(v.thin order by x.w), array_agg(x.top * v_scales[x.w] order by x.w),
      array_agg(array(select max(least(coalesce(v.edges[l + 1] - 1, 4095), x.top)) over (order by l) * v_scales[x.w] from generate_series(1, 7) l order by l) order by x.w),
      array_agg(array(select v.counts[l]::float8 / greatest(1, (select sum(n) from unnest(v.counts) u(n))) * v_dfs[x.w] / greatest(1, case when p_corpus then (select chunks from corpus_statistics) else v_n end) from generate_series(1, 7) l order by l) order by x.w)
    into v_heavy, v_hterms, v_hidfs, v_thin, v_tops, v_ups, v_shares
    from (select w, max(top) top from unnest(v_mw, v_mt) u(w, top) where v_dfs[w] > 0 group by w) x join levels v on v.term = p_terms[x.w];
  v_h := coalesce(cardinality(v_heavy), 0);

  v_ranges_met := (select sum(b - a + 1) from unnest(v_from, v_to) u(a, b));

  -- 4. A first guess at the k-th score, as if the words stood apart from one another. It only has to be near: a guess
  --    that proves too high is lowered and the search made again, and a guess too low is raised as scores come in.
  v_read := case when p_everything then v_n else (select sum(t - f + 1) from unnest(v_f, v_t) u(f, t)) end;
  v_matched := (select sum(case when p_corpus and not p_everything then least(df, df::float8 * v_read / v_n * 1.5 + 100) else df end) from unnest(v_dfs) u(df)); v_guess := 0; v_target := p_k * case when v_h = 1 and v_lc is null then 1.5 else 1.25 end + 2 * sqrt(p_k) + 5;
  if v_matched > greatest(3 * p_k, 3000) then
    -- A level stands for its postings' middle, a little below half way. One word alone has so few levels that their edges are used.
    v_inside := case when v_h = 1 and v_lc is null then 0 else 0.4 end;
    v_values := '{0}'; v_mass := '{1}';
    for i in 1..v_h loop
      -- A bound is taken under a length of 256; the score it stands for follows the average length of what is counted.
      v_levels := array(select v_idfs[v_heavy[i]] * 2.2 / (1 + (1 - b) / greatest(b, 1e-6) / (0.25 + 0.75 * v_avg / 256)) from (select l, (v_ups[i][l] * v_inside + case when l = 1 then v_ups[i][1] * 0.75 else v_ups[i][l - 1] end * (1 - v_inside)) / v_scales[v_heavy[i]] / 4096 b from generate_series(1, 7) l) x order by l) || 0::float8;
      v_odds := array(select v_shares[i][l] from generate_series(1, 7) l order by l); v_odds := v_odds || greatest(0, 1 - (select sum(x) from unnest(v_odds) u(x)));
      select array_agg(v), array_agg(m) into v_values, v_mass from (select sum((a.v + b.v) * a.m * b.m) / sum(a.m * b.m) v, sum(a.m * b.m) m from unnest(v_values, v_mass) a(v, m), unnest(v_levels, v_odds) b(v, m) where a.m * b.m > 0 group by round((a.v + b.v) * least(10, 100.0 / v_h))) x where m > 1e-13;
    end loop;
    if v_inside = 0 then v_values := v_values || v_idfs[v_heavy[1]] * 2.2 / (1 + (4096 * v_scales[v_heavy[1]] / v_ups[1][7] - 1) / (0.25 + 0.75 * v_avg / 256)); v_mass := v_mass || 0::float8; end if;
    if v_lc is not null then
      -- The chunks with a word of few are few: each is given its own share of what the words of many add on average.
      select array_agg(v), array_agg(m) into v_values, v_mass from (select v, m from unnest(v_values, v_mass) u(v, m) union all
        select v, count(*)::float8 / v_read from (select round((sum(v_idfs[w] * 2.2 / (1 + 1.2 / (p & 4095) * (0.25 + 0.75 * 256 / v_avg))) + coalesce((select sum(v * m) from unnest(v_values, v_mass) u(v, m)), 0)) * 8) / 8 v from unnest(v_lc, v_lp, v_lw) u(c, p, w) group by c) y group by v) x;
    end if;
    -- Where the count passes the target between two values, the guess lies between them in the same proportion.
    v_guess := coalesce((select case when before is null or upper is null then v else upper - (upper - v) * power((v_target - before) / (m - before), case when before = 0 then 0.35 else 0.8 end) end from (
        select v, m, lag(m) over (order by v desc) before, lag(v) over (order by v desc) upper from (select v, (sum(m) over (order by v desc) - case when v_inside = 0 then 0 else m / 2 end) * v_read m from unnest(v_values, v_mass) u(v, m)) x) y where m >= v_target order by v desc limit 1), 0);
    v_lists := v_h = 1 and v_lc is null and v_target / v_read * c_width < 4;
    if v_lists then
      -- One word alone: the kept lists hold the best postings of every range, so the score at the right rank is the guess.
      v_guess := greatest(v_guess * 0.97, coalesce((select v_idfs[v_heavy[1]] * 2.2 * tf / (tf + 1.2 * (0.25 + 0.75 * dl / v_avg)) from (select (e >> 30 & 4095)::float8 tf, (e >> 14 & 65535)::float8 dl from unnest(v_from, v_to) r(a, b)
        cross join lateral (select best from heads where term = v_hterms[1] and range_no between r.a and r.b and top * v_scales[v_heavy[1]] >= v_guess * 0.97 offset 0) h, unnest(h.best) e where (e >> 42) * v_scales[v_heavy[1]] >= v_guess * 0.97) x
          order by 1 desc offset floor(case when p_everything and cardinality(v_dead) = 0 then p_k when p_everything then p_k * 1.05 + 5 else v_target / v_read * c_width * v_ranges_met end)::int limit 1), 0));
    end if;
  end if;
  v_flat := array(select case when l = 0 then 0 else v_ups[w][l] end from generate_series(1, v_h) w, generate_series(0, 7) l order by w, l);

  if p_trace then v_log := v_log || format(' [guess %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
  -- The parts that both dynamic statements share: the words' rows of a range, the level and the count of each word in a chunk, and its score.
  if v_h > 0 then
    v_rows := (select string_agg(format(case when v_thin[g] then E'\n  left join lateral (select c2 | $8 c2, c1 | $8 c1, c0 | $8 c0, tfs, far from thin where term = $9[%s] and range_no = r.no and r.bound >= $7 offset 0) m%s on true'
          else E'\n  left join lateral (select c2, c1, c0, tfs, far, ranks from marks where term = $9[%s] and range_no = r.no and r.bound >= $7 offset 0) m%s on true' end, g, g), '') from generate_series(1, v_h) g) ||
      case when cardinality(v_dead) > 0 then E'\n  left join lateral (select bits | $8 bits from gone where range_no = r.no and r.bound >= $7 offset 0) g on true' else '' end;
    v_level := (select string_agg(format('get_bit(w.c%1$s2, q.q - 1) * 4 + get_bit(w.c%1$s1, q.q - 1) * 2 + get_bit(w.c%1$s0, q.q - 1) v%1$s', g), ', ') from generate_series(1, v_h) g);
    v_most := (select string_agg(format('$12[%s + v.v%s]', g * 8 - 7, g), ' + ') from generate_series(1, v_h) g);
    -- How often each word stands there: its place among the word's postings of the range picks the byte.
    v_count := (select string_agg(format('(case when v.v%1$s = 0 then 0 when m%1$s.far is null then get_byte(substr(m%1$s.tfs, %2$s, 1), 0) else (select case when b = 255 then m%1$s.far[cardinality(m%1$s.far) / 2 + array_position(m%1$s.far[1:cardinality(m%1$s.far) / 2], v.p)] else b end from (select get_byte(substr(m%1$s.tfs, %2$s, 1), 0) b offset 0) b) end)::float8 f%1$s', g,
        case when v_thin[g] then format('bit_count(substring(m%1$s.c2 from 1 for v.p) | substring(m%1$s.c1 from 1 for v.p) | substring(m%1$s.c0 from 1 for v.p))::int', g)
          else format('(m%1$s.ranks[(v.p + 999) / 1000] + bit_count(substring(m%1$s.c2 from (v.p - 1) / 1000 * 1000 + 1 for (v.p - 1) %% 1000 + 1) | substring(m%1$s.c1 from (v.p - 1) / 1000 * 1000 + 1 for (v.p - 1) %% 1000 + 1) | substring(m%1$s.c0 from (v.p - 1) / 1000 * 1000 + 1 for (v.p - 1) %% 1000 + 1)))::int', g) end), ', ') from generate_series(1, v_h) g);
    v_length := 'cross join lateral (select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * (get_byte(dls, (v.p - 1) % 1000 * 2) * 256 + get_byte(dls, (v.p - 1) % 1000 * 2 + 1)) / $11) norm from lens where piece = r.no * 16 + (v.p - 1) / 1000 offset 0) n';
    v_score := (select string_agg(format('trunc($10[%1$s] * e.f%1$s * 2.2::float8 / (e.f%1$s + n.norm) * 4294967296::float8 + 0.5)::bigint', g), ' + ') from generate_series(1, v_h) g);
    -- The other way to a range's chunks: the stored numbers, bound times 4,096 plus count, added in units of the first word.
    v_ref := v_heavy[1];
    v_held := (select string_agg(format(E'\n  left join lateral (select held::vector h from heavy where term = $9[%1$s] and range_no = r.no and r.bound >= $7 offset 0) m%1$s on true', g), '' order by g) from generate_series(1, v_h) g) ||
      case when cardinality(v_dead) > 0 then E'\n  left join lateral (select bits | $8 bits from gone where range_no = r.no and r.bound >= $7 offset 0) g on true' else '' end ||
      E'\n  cross join lateral (select binary_quantize(' || (select string_agg(format(case when g = 1 then 'coalesce(m%1$s.h, (select array_fill(0::real, array[16000])::vector))' else 'coalesce(m%1$s.h * (select array_fill((%2$s)::real, array[16000])::vector), (select array_fill(0::real, array[16000])::vector))' end, g, v_scales[v_heavy[g]] / v_scales[v_ref]), ' + ' order by g) from generate_series(1, v_h) g);
    v_alive := case when cardinality(v_dead) > 0 then ' and (w.gone is null or get_bit(w.gone, v.p - 1) = 0)' else '' end;
  end if;

  loop  -- once, and again with a lower guess when the first proves too high
    v_rounds := v_rounds + 1; v_chunks := '{}'; v_best := '{}'; v_proven := 0; v_built := -1; v_sql := null;
    v_need := v_guess;
    if p_trace then v_log := v_log || format(' round %s need %s;', v_rounds, round(v_need::numeric, 3)); end if;

    -- 5. The chunks that hold a word of few, each scored whole.
    if v_lc is not null then
      select array_agg(c order by c), array_agg(most order by c) into v_c, v_light from (
        select c, sum((p >> 12) * v_scales[w]) most from unnest(v_lc, v_lp, v_lw) u(c, p, w) where v_dfs[w] > 0 group by c) x where most + coalesce((select sum(x) from unnest(v_tops) u(x)), 0) >= v_need;
      if v_h > 0 and v_c is not null then
        select array_agg(no order by no), array_agg(a order by no), array_agg(b order by no) into v_or, v_oa, v_oz from (select (c - 1) / c_width no, min(o)::int a, max(o)::int b from unnest(v_c) with ordinality u(c, o) group by 1) x;
        execute 'select array_agg(c), array_agg(s), array_agg(norm) from (select r.no * 16000 + v.p c, ' || v_score || ' s, n.norm from unnest($1, $3, $4) r(no, a, b) cross join (values ($2)) z(bounds)' || replace(v_rows, 'r.bound >= $7', 'true') ||
          E'\n  cross join lateral (select ' || (select string_agg(format('coalesce(m%1$s.c%2$s, $8) c%1$s%2$s', g, l), ', ') from generate_series(1, v_h) g, generate_series(0, 2) l) || case when cardinality(v_dead) > 0 then ', g.bits gone' else '' end || E' offset 0) w
  cross join lateral (select (c - 1) % 16000 + 1 q, light from unnest($5[r.a:r.b], $6[r.a:r.b]) q(c, light)) q
  cross join lateral (select q.q p, q.light, ' || v_level || E' offset 0) v\n  cross join lateral (select ' || v_count || E' offset 0) e\n  ' || v_length || ' where ' || v_most || ' + v.light >= $7' || v_alive || ' offset 0) x'
          into v_c, v_s, v_norms using v_or, null::int, v_oa, v_oz, v_c, v_light, v_need, c_zero, v_hterms, v_hidfs, v_avg, v_flat;
      elsif v_c is not null then
        select array_agg(u.c), array_agg(0::bigint), array_agg(1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * (get_byte(l.dls, (u.c - 1) % 1000 * 2) * 256 + get_byte(l.dls, (u.c - 1) % 1000 * 2 + 1)) / v_avg)) into v_c, v_s, v_norms
          from unnest(v_c) u(c) cross join lateral (select dls from lens where piece = (u.c - 1) / 1000 offset 0) l left join lateral (select bits from gone where cardinality(v_dead) > 0 and range_no = (u.c - 1) / c_width offset 0) g on true where g.bits is null or get_bit(g.bits, (u.c - 1) % c_width) = 0;
      end if;
      if v_c is not null then
        select array_agg(c), array_agg(s) into v_chunks, v_best from (
          select x.c, (min(x.s) + sum(trunc(v_idfs[l.w] * (l.p & 4095)::float8 * 2.2::float8 / ((l.p & 4095)::float8 + x.norm) * c_unit + 0.5)::bigint))::bigint s
            from unnest(v_c, v_s, v_norms) x(c, s, norm) join unnest(v_lc, v_lp, v_lw) l(c, p, w) using (c) group by x.c order by 2 desc, 1 limit p_k) y;
        if p_trace then v_log := v_log || format(' few %s kept %s;', cardinality(v_c), cardinality(v_chunks)); end if;
      end if;
      v_chunks := coalesce(v_chunks, '{}'); v_best := coalesce(v_best, '{}');
      if cardinality(v_best) >= p_k then v_proven := (select x.s from unnest(v_best) x(s) order by x.s desc offset p_k - 1 limit 1); v_need := greatest(v_need, (v_proven - v_words) / c_unit); end if;
    end if;

  if p_trace then v_log := v_log || format(' [few %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
    -- 6. One word of many alone is answered from the best few postings kept for each range. A range is left to be
    --    searched whole only when the last posting of its list could still rank, for the ones after it then could too.
    if v_lists and v_need > 0 then
      select array_agg(c), array_agg(s) into v_chunks, v_best from (
        select x.c, trunc(v_hidfs[1] * x.tf * 2.2::float8 / (x.tf + 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * x.dl / v_avg)) * c_unit + 0.5)::bigint s
          from (select h.range_no * c_width + (e & 16383)::int c, (e >> 30 & 4095)::float8 tf, (e >> 14 & 65535)::float8 dl
              from unnest(v_from, v_to) r(a, b) cross join lateral (select range_no, best from heads where term = v_hterms[1] and range_no between r.a and r.b and top * v_scales[v_heavy[1]] >= v_need offset 0) h, unnest(h.best) e where (e >> 42) * v_scales[v_heavy[1]] >= v_need) x
            left join lateral (select bits from gone where cardinality(v_dead) > 0 and range_no = (x.c - 1) / c_width offset 0) g on true
          where (g.bits is null or get_bit(g.bits, (x.c - 1) % c_width) = 0) and (p_everything or x.c <= v_gt[width_bucket(x.c, v_gf)]) offset 0) y where s >= v_need * c_unit - v_words;
      select array_agg(no order by bound desc, no), array_agg(bound order by bound desc, no), array_agg(c.a order by bound desc, no), array_agg(c.b order by bound desc, no) into v_or, v_ob, v_oa, v_oz
        from (select h.range_no no, (h.best[cardinality(h.best)] >> 42) * v_scales[v_heavy[1]] bound from unnest(v_from, v_to) r(a, b)
            cross join lateral (select range_no, df, best from heads where term = v_hterms[1] and range_no between r.a and r.b and top * v_scales[v_heavy[1]] >= v_need offset 0) h where h.df > cardinality(h.best)) x
          left join unnest(v_ranges, v_a, v_b) c(no, a, b) using (no) where x.bound >= v_need;
      if p_trace then v_log := v_log || format(' lists gave %s and left %s ranges;', coalesce(cardinality(v_chunks), 0), coalesce(cardinality(v_or), 0)); end if;
      v_chunks := coalesce(v_chunks, '{}'); v_best := coalesce(v_best, '{}'); v_sample := 0;
      if cardinality(v_best) >= p_k then v_proven := (select x.s from unnest(v_best) x(s) order by x.s desc offset p_k - 1 limit 1); v_need := greatest(v_need, (v_proven - v_words) / c_unit); end if;
    elsif v_h > 0 then
      -- The rest: the ranges of the words of many, a sample of them first and then by falling bound.
      select array_agg(x.no order by x.first, x.bound desc, x.no), array_agg(x.bound order by x.first, x.bound desc, x.no), array_agg(c.a order by x.first, x.bound desc, x.no), array_agg(c.b order by x.first, x.bound desc, x.no), count(*) filter (where x.first = 0)
        into v_or, v_ob, v_oa, v_oz, v_sample
        from (select no, sum(top * v_scales[w]) bound, case when count(*) over () >= 32 and row_number() over (order by no) % 16 = 8 then 0 else 1 end first from unnest(v_mr, v_mw, v_mt) u(no, w, top) where v_dfs[w] > 0 group by no) x
          left join unnest(v_ranges, v_a, v_b) c(no, a, b) using (no);
    end if;
    if v_h > 0 then
      v_reach := coalesce(cardinality(v_or), 0); v_intervals := case when p_everything then 1 else cardinality(v_f)::float8 / cardinality(v_ranges) end;
      v_at := 0; v_sampled := v_sample = 0;
      while v_at < v_reach loop
        -- Past the sample the bounds fall, so the first that cannot reach the need ends the search.
        exit when v_sampled and v_ob[v_at + 1] < v_need and v_at >= v_sample;
        -- With nothing to need yet a step holds about 200,000 postings; the first full step gives a need, and the rest is one step.
        v_step := case when v_need > 0 or v_matched < 200000 then v_reach else ceil(v_reach * 200000.0 / v_matched)::int end;
        v_stop := least(case when not v_sampled then v_sample else v_reach end, v_at + v_step);
        if v_sql is null or v_need > v_built * 1.003 then
          -- The cheapest of a few tests: more levels cost more operations and let fewer chunks through.
          v_low := null;
          v_refined := coalesce((select sum(m) from unnest(v_values, v_mass) u(v, m) where v >= v_need), v_matched / v_read);
          -- What the other way costs: the stored numbers of every word added up as vectors, which leaves the fewest chunks to score.
          v_held_cost := (v_reach - v_at) * (c_vector * v_h + 40 + 2.5 * v_refined * v_read / v_reach * (2 + 0.5 * v_h));
          v_scoring := (v_reach - v_at) * 2.5 * v_refined * v_read / v_reach * (1 + 1.2 * v_h);
          for i in 0..6 loop
            continue when i = 0 and v_h > 1;
            if v_h > 12 then v_low := 'infinity'; v_pick := ''; exit; end if;
            v_cut := array(select x from unnest(c_cuts[i * 7 + 1:i * 7 + 7]) u(x) where x > 0);
            select x.chain, x.ops, x.share into v_chain, v_ops, v_share from finer_filter(v_ups, v_shares, greatest(v_need, 1e-9), v_cut) x;
            if v_chain is null then v_low := 0; v_pick := null; exit; end if;
            v_cost := v_scoring + (v_reach - v_at) * (v_ops * case when p_everything then 1.0 else v_intervals * 0.1 end + v_share * v_read / greatest(v_reach, 1) * (1.4 + 0.2 * v_h));
            if v_low is null or v_cost < v_low then v_low := v_cost; v_pick := v_chain; v_last := v_ops; end if;
            exit when v_low - v_scoring < 2000 or i = 0;
          end loop;
          v_built := v_need;
          exit when v_pick is null;
          -- With many chunks to score a range, its lengths are read once and kept beside them.
          v_dense := 2.5 * v_refined * v_read / v_reach > 4;
          v_wide := v_held_cost < v_low;
          v_sql := 'select array_agg(c), array_agg(s), max(o) from (select r.no * 16000 + v.p c, ' || v_score || ' s, r.o from unnest($1, $2, $3, $4) with ordinality r(no, bound, a, b, o)' || case when v_wide then v_held || format(' - (select array_fill((%s)::real, array[16000])::vector)', v_need * 4096 / v_scales[v_ref] / (1 + 2e-7 * (v_h + 8))) || E') found offset 0) d\n  cross join lateral (select ' ||
                (select string_agg(format('case when bit_count(d.found) > 0 then m%1$s.h::real[] end a%1$s', g), ', ') from generate_series(1, v_h) g) || ' offset 0) t' else v_rows end ||
            case when p_everything then '' else E'\n  cross join lateral unnest($5[r.a:r.b], $6[r.a:r.b]) u(f, t)' end ||
            case when v_wide then E'\n  cross join lateral (select ' || case when p_everything then 'd.found' else 'substring(d.found from u.f for u.t - u.f + 1)' end || case when cardinality(v_dead) > 0 then ', g.bits gone' else '' end || ' offset 0) w(found' || case when cardinality(v_dead) > 0 then ', gone' else '' end || E')\n  cross join lateral (select w.found offset 0) found' else
              E'\n  cross join lateral (select ' || (select string_agg(format(case when p_everything then 'coalesce(m%1$s.c%2$s, $8) c%1$s%2$s' else 'substring(coalesce(m%1$s.c%2$s, $8) from u.f for u.t - u.f + 1) c%1$s%2$s' end, g, l), ', ') from generate_series(1, v_h) g, generate_series(0, 2) l) || case when cardinality(v_dead) > 0 then ', g.bits gone' else '' end || ' offset 0) w' ||
              v_pick end ||
            case when v_dense then E'\n  cross join lateral (select string_agg(dls, ''''::bytea order by piece) dls from lens where piece between r.no * 16 and r.no * 16 + 15 and bit_count(found.found) > 0) n0' else '' end ||
            -- The set bits, one a step: bytes of zeros are trimmed off the front, and a byte gives its lowest bit until it is empty.
            E'\n  cross join lateral (with recursive z(z, b) as (select z, get_byte(z, 0) from (select ltrim(substr(varbit_send(found.found), 5), ''\\x00''::bytea) z offset 0) y where octet_length(z) > 0
      union all select y.z, get_byte(y.z, 0) from z cross join lateral (select case when z.b & (z.b - 1) <> 0 then set_byte(z.z, 0, z.b & (z.b - 1)) else ltrim(substr(z.z, 2), ''\\x00''::bytea) end z offset 0) y where octet_length(y.z) > 0)
      select ((length(found.found) + 7) / 8 - octet_length(z)) * 8 + case b & (-b) when 128 then 1 when 64 then 2 when 32 then 3 when 16 then 4 when 8 then 5 when 4 then 6 when 2 then 7 else 8 end q from z) q
  cross join lateral (select q.q' || case when p_everything then '' else ' + u.f - 1' end || ' p' || case when v_wide then '' else ', ' || v_level end || E' offset 0) v\n  cross join lateral (select ' ||
            case when v_wide then (select string_agg(format('(coalesce(t.a%1$s[v.p], 0)::int & 4095)::float8 f%1$s', g), ', ') from generate_series(1, v_h) g) else v_count end || E' offset 0) e\n  ' ||
            case when v_dense then 'cross join lateral (select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * (get_byte(n0.dls, v.p * 2 - 2) * 256 + get_byte(n0.dls, v.p * 2 - 1)) / $11) norm offset 0) n' else v_length end ||
            ' where bit_count(found.found) > 0' || case when v_wide then '' else ' and ' || v_most || ' >= $7' end || v_alive || ' offset 0) x where s >= $13';
          if p_trace then v_log := v_log || format(' %s of %s operations, %s to score, need %s, costs %s or %s;', case when v_wide then 'vectors instead' else 'test' end, v_last, round((v_refined * v_read)::numeric), round(v_need::numeric, 3), round(least(v_low, 1e12)::numeric), round(v_held_cost::numeric)); end if;
          if p_trace and v_rounds = 1 then raise notice '%', v_sql; end if;
        end if;
        if p_trace then v_log := v_log || format(' [plan %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
        execute v_sql into v_c, v_s, v_last using v_or[v_at + 1:v_stop], v_ob[v_at + 1:v_stop], v_oa[v_at + 1:v_stop], v_oz[v_at + 1:v_stop], v_f, v_t, v_need, c_zero, v_hterms, v_hidfs, v_avg, v_flat, v_need * c_unit - v_words;
        if p_trace then v_log := v_log || format(' ranges %s to %s of %s gave %s;', v_at + 1, v_stop, v_reach, coalesce(cardinality(v_c), 0)); v_log := v_log || format(' [run %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
        if v_c is not null then
          -- A chunk scored whole with its words of few is met here again without them, and the greater score is the whole one.
          select array_agg(c), array_agg(s) into v_chunks, v_best from (select c, max(s) s from unnest(v_chunks || v_c, v_best || v_s) u(c, s) group by c order by 2 desc, 1 limit p_k) x;
          if cardinality(v_best) = p_k then v_proven := v_best[p_k]; v_need := greatest(v_need, (v_proven - v_words) / c_unit); end if;
        end if;
        v_at := v_stop;
        if not v_sampled and v_at = v_sample then
          v_sampled := true;
          -- What the sample found says whether the guess holds.
          v_found := (select count(*) from unnest(v_best) u(s) where s >= v_guess * c_unit);
          exit when v_guess > 0 and v_need <= v_guess and v_found < p_k and p_k * v_sample::float8 / v_reach >= 10 and v_found * v_reach::float8 / v_sample < 0.7 * p_k;
        end if;
      end loop;
    end if;
    -- The answer stands when the k-th score is no lower than anything that was passed over.
    exit when v_need = 0 or v_guess = 0 or (cardinality(v_best) >= p_k and v_proven >= v_guess * c_unit + v_words);
    v_found := (select count(*) from unnest(v_best) u(s) where s >= v_guess * c_unit);
    v_target := v_target * greatest(1.5, 1.5 * p_k / greatest(1, v_found * case when v_at < v_reach and v_sample > 0 then v_reach::float8 / v_sample else 1 end));
    v_guess := case when v_rounds >= 4 then 0 else least(v_guess * 0.97, coalesce((select max(v) from (select v, sum(m) over (order by v desc) m from unnest(v_values, v_mass) u(v, m)) x where m * v_read >= v_target), 0)) end;
  end loop;
  if p_trace then v_log := v_log || format(' [scan %s ms]', round((extract(epoch from clock_timestamp() - v_clock) * 1000)::numeric, 1)); v_clock := clock_timestamp(); end if;
  if p_trace then return query select null::int, null::bigint, format('n %s avg %s dfs %s idfs %s;', v_n, v_avg, v_dfs, v_idfs) || v_log; end if;
  return query select c, s, null::text from unnest(v_chunks, v_best) u(c, s) where s > 0 order by s desc, c limit p_k;
end $f$;
