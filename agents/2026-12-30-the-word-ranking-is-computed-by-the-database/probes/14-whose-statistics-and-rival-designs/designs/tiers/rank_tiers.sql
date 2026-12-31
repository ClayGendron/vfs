-- One statement for one word search over the tables of tables.sql. The rows are the k best chunks, ties to the lower number.
-- p_lo/p_hi are the caller's readable path ranges, half open; they may touch, overlap or nest. No range reads nothing.
-- p_corpus counts over the whole live index in place of what the caller reads.

-- The most a count can weigh under the caller's average length (r = 256 / average) when it weighs at most s under a length of 256.
create or replace function tiers_bound(s float8, r float8) returns float8 language sql immutable as $$
  select case when s >= 1 then 1 when r <= 1 then 1 / (1 + r * (1 - s) / s)
    else greatest(1 / (1 + 0.3 * (1 - r) / greatest(1, ceil(0.3 * s / (1 - s) - 1e-9)) + r * (1 - s) / s), 1 - 0.3 / greatest(0.3, ceil(0.3 * s / (1 - s) - 1e-9) - 1 + 0.3)) end $$;

-- The positions of the set bits, for a string that holds few: the zero bytes before the next set one are trimmed in one call.
create or replace function tiers_bits(p varbit) returns int[] language plpgsql immutable as $f$
declare v bytea := ltrim(substring(varbit_send(p) from 5), '\x00'::bytea); n int := (length(p) + 7) / 8; b int; o int; r int[] := '{}';
begin
  while length(v) > 0 loop
    b := get_byte(v, 0); o := (n - length(v)) * 8;
    if b & 128 > 0 then r := r || (o + 1); end if; if b & 64 > 0 then r := r || (o + 2); end if; if b & 32 > 0 then r := r || (o + 3); end if; if b & 16 > 0 then r := r || (o + 4); end if;
    if b & 8 > 0 then r := r || (o + 5); end if; if b & 4 > 0 then r := r || (o + 6); end if; if b & 2 > 0 then r := r || (o + 7); end if; if b & 1 > 0 then r := r || (o + 8); end if;
    v := ltrim(substring(v from 2), '\x00'::bytea);
  end loop;
  return r;
end $f$;

-- The caller's readable numbers as disjoint closed intervals, each inside one range, in number order, and how many chunks and words the
-- files under them hold, dead ones counted. A whole folder is one key of `spots` and one file is one key of `files`, looked up as two lists;
-- any other path range is two seeks in the base and a walk in the passes, once they are joined. Ranges that touch, overlap or nest are joined as numbers.
create or replace function tiers_reach(p_lo text[], p_hi text[], out r int[], out f int[], out t int[], out chunks bigint, out words bigint)
language plpgsql stable set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_hashjoin = off set enable_mergejoin = off set plan_cache_mode = force_generic_plan as $f$
#variable_conflict use_column
declare v_folders text[]; v_files text[]; v_lo text[]; v_hi text[];
begin
  select array_agg(x.lo) filter (where x.kind = 1), array_agg(x.lo) filter (where x.kind = 2), array_agg(x.lo) filter (where x.kind = 3), array_agg(x.hi) filter (where x.kind = 3)
    into v_folders, v_files, v_lo, v_hi
    from (select u.lo, u.hi, case when right(u.lo, 1) = '/' and u.hi = left(u.lo, -1) || '0' then 1 when u.hi = u.lo || E'\x01' then 2 when u.lo collate "C" < u.hi then 3 end kind from unnest(p_lo, p_hi) u(lo, hi) offset 0) x;
  -- Other ranges are joined as text first, so that no file of a pass is walked twice.
  if cardinality(v_lo) > 1 then
    select array_agg(m.a), array_agg(m.b) into v_lo, v_hi from (select min(x.lo) a, max(x.hi) b from (
        select y.lo, y.hi, sum(y.new) over (order by y.lo, y.hi rows unbounded preceding) run from (
          select u.lo, u.hi, case when u.lo <= max(u.hi) over (order by u.lo, u.hi rows between unbounded preceding and 1 preceding) then 0 else 1 end new
            from (select g.lo collate "C" lo, g.hi collate "C" hi from unnest(v_lo, v_hi) g(lo, hi)) u) y) x group by x.run) m;
  end if;
  with pieces as materialized (
      select s.first_chunk f, s.last_chunk t, s.words_before b, s.words_to e from spots s where s.path = any (v_folders)
      union all select s.first_chunk, s.last_chunk, s.words_before, s.words_before + s.words from files s where s.base and s.path = any (v_files)
      union all select s.first_chunk, s.last_chunk, s.words_before, s.words_before + s.words from files s where not s.base and s.path = any (v_files)
      union all select a.f, z.t, a.b, z.e from unnest(v_lo, v_hi) g(lo, hi)
        cross join lateral (select first_chunk f, words_before b from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path, first_chunk limit 1) a
        cross join lateral (select last_chunk t, words_before + words e from files where base and path >= g.lo collate "C" and path < g.hi collate "C" order by path desc, first_chunk desc limit 1) z
      union all select x.first_chunk, x.last_chunk, x.words_before, x.words_before + x.words from unnest(v_lo, v_hi) g(lo, hi)
        cross join lateral (select first_chunk, last_chunk, words_before, words from files where not base and path >= g.lo collate "C" and path < g.hi collate "C" offset 0) x),
    -- Two numbers side by side may belong to two segments, whose words are counted apart.
    runs as (select p.f, p.t, p.b, p.e, sum(p.new) over (order by p.f, p.t desc rows unbounded preceding) run from (
        select q.f, q.t, q.b, q.e, case when q.f <= max(q.t) over w or (q.f = max(q.t) over w + 1 and q.b = lag(q.e) over (order by q.f, q.t desc)) then 0 else 1 end new from pieces q window w as (order by q.f, q.t desc rows between unbounded preceding and 1 preceding)) p),
    merged as materialized (select min(m.f) f, max(m.t) t, max(m.e) - min(m.b) words from runs m group by m.run),
    cut as (select c.r, greatest(c.f - c.r * 16000::bigint, 1)::int f, least(c.t - c.r * 16000::bigint, 16000)::int t from (select m.f, m.t, generate_series((m.f - 1) / 16000, (m.t - 1) / 16000) r from merged m offset 0) c order by c.r, c.f offset 0)
  select array_agg(c.r), array_agg(c.f), array_agg(c.t), (select sum(m.t - m.f + 1) from merged m), (select sum(m.words) from merged m) into r, f, t, chunks, words from cut c;
end $f$;

-- The bits that can reach a goal, as SQL. p_u holds for each word what each of its seven levels adds at most, in whole units rounded up, and the
-- goal is in the same units. need(word, goal) is: some level of this word, and what it leaves is met by the words after it. Equal needs are
-- worked out once. p_use names the levels told apart; a level between two counts as the lower with the bound of the higher. The answer is the
-- select lists to nest, the last naming the marks `m`, and the number of operations; no list when no chunk can reach the goal.
create or replace function tiers_marks(p_u int[], p_words int, p_goal int, p_pre text, p_use int[], out lists text[], out ops int) language plpgsql immutable as $f$
declare
  v_n int := cardinality(p_use); v_k int := cardinality(p_use) + 1;
  v_most int[] := array_fill(0, array[p_words + 1]);                   -- what the words from here on can add
  v_goals int[]; v_next int[]; v_all text[] := '{}'; v_ref text[]; v_new text[]; v_list text; v_had text[]; v_nodes text[] := '{}';
  v_u int[] := array_fill(0, array[p_words * (cardinality(p_use) + 1)]); v_first text := ''; v_second text := ''; v_used int[]; i int; j int; g int; q int; x text; e text; was text; at int;
begin
  ops := 0;
  for i in reverse p_words..1 loop
    for j in 1..v_n loop v_u[(i - 1) * v_k + j + 1] := p_u[(i - 1) * 7 + case when j = v_n then 7 else p_use[j + 1] - 1 end]; end loop;
    v_most[i] := least(1000000, v_most[i + 1] + v_u[i * v_k]);
  end loop;
  if v_most[1] < p_goal then return; end if;
  -- The goals met on the way down, word by word: v_all[i] is the text of an array.
  v_goals := array[p_goal];
  for i in 1..p_words loop
    v_all := v_all || v_goals::text; exit when i = p_words;
    select coalesce(array_agg(distinct s order by s), '{}') into v_next from unnest(v_goals) y(s0) cross join lateral (select s0 - v_u[(i - 1) * v_k + l] s from generate_series(1, v_k) l) z where s > 0 and s <= v_most[i + 1];
    v_goals := v_next;
  end loop;
  for i in reverse p_words..1 loop
    v_new := array_fill(null::text, array[p_goal]); v_had := '{}'; v_list := ''; v_used := '{}';
    foreach g in array v_all[i]::int[] loop
      e := null; was := 'F'; q := 0;
      for j in 0..v_n loop
        at := g - v_u[(i - 1) * v_k + j + 1];
        x := case when at <= 0 then 'T' when i = p_words or at > v_most[i + 1] then 'F' else v_ref[at] end;
        continue when x = 'F' or x = was;
        was := x; q := q + 1;
        if j > 0 then
          at := p_use[j];
          if at <> 4 and not at = any(v_used) then v_used := v_used || at; end if;
          e := coalesce(e || ' | ', '') || case when x = 'T' then '' else '(' || x || ' & ' end || case when at = 4 then p_pre || 'x' || i else 'w' || i || '_' || at end || case when x = 'T' then '' else ')' end;
          ops := ops + case when x = 'T' then 0 else 1 end;
        else e := x; end if;
        exit when was = 'T';
      end loop;
      if e is null then v_new[g] := 'F';
      elsif position(' ' in e) = 0 then v_new[g] := e;
      else
        at := array_position(v_had, e);
        if at is null then v_had := v_had || e; at := cardinality(v_had); v_list := v_list || format(', %s n%s_%s', e, i, at); ops := ops + q - 1; end if;
        v_new[g] := format('n%s_%s', i, at);
      end if;
    end loop;
    v_ref := v_new;
    if 7 = any(v_used) and not 6 = any(v_used) then v_used := v_used || 6; end if;
    foreach j in array v_used loop
      ops := ops + case when j = 5 then 2 else 1 end;
      if j = 7 then v_second := v_second || format(', w%s_6 & %sz%1$s w%1$s_7', i, p_pre);
      else v_first := v_first || format(case j when 2 then ', %1$sx%2$s | %1$sy%2$s w%2$s_2' when 3 then ', %1$sx%2$s | %1$sz%2$s w%2$s_3' when 5 then ', %1$sx%2$s & (%1$sy%2$s | %1$sz%2$s) w%2$s_5' else ', %1$sx%2$s & %1$sy%2$s w%2$s_6' end, p_pre, i); end if;
    end loop;
    if v_list <> '' then v_nodes := v_nodes || v_list; end if;
  end loop;
  if v_ref[p_goal] = 'F' then return; end if;
  lists := array_remove(array[v_first, v_second], '') || v_nodes || format(', %s m', v_ref[p_goal]);
end $f$;

-- How many chunks are expected to reach each of 64 even steps, as if the words fell independently. A word's chunks lie at seven values, by its shares.
create or replace function tiers_spread(p_words int, p_share float8[], p_at float8[], p_step float8, p_chunks float8) returns float8[] language plpgsql immutable set enable_nestloop = on as $f$
declare v float8[] := array_fill(0::float8, array[64]); i int;
begin
  v[1] := p_chunks;
  for i in 1..p_words loop
    v := array(select sum(e) from (select b, 0::float8 e from generate_series(1, 64) b union all
        select least(64, a.b + y.shift), a.v * y.share from (select b, u.v from unnest(v) with ordinality u(v, b) where u.v > 0) a cross join (
          select 0 shift, greatest(0, 1 - (select sum(p_share[(i - 1) * 7 + l]) from generate_series(1, 7) l)) share union all
          select round(p_at[(i - 1) * 7 + l] / p_step)::int, sum(p_share[(i - 1) * 7 + l]) from generate_series(1, 7) l where p_share[(i - 1) * 7 + l] > 0 group by 1) y) z group by b order by b);
  end loop;
  return array(select sum(e) over (order by b desc) from unnest(v) with ordinality u(e, b) order by b);
end $f$;

-- The text around rows of (r, p, a word's bits x, y, z, its counts t or f, big) that works out exact scores: the levels, the bound they give, then counts and length.
create or replace function tiers_score(p_inner text, p_words int, p_sum text, p_plus text, p_near boolean) returns text language plpgsql immutable as $f$
declare v_level text := ''; v_bound text := p_plus; v_rank text := ''; v_count text := '';
begin
  for i in 1..p_words loop
    v_level := v_level || format(', get_bit(x%s, p - 1) * 4 + get_bit(y%1$s, p - 1) * 2 + get_bit(z%1$s, p - 1) q%1$s', i);
    v_bound := v_bound || format(' + $6[%s + q%s]', (i - 1) * 8 + 1, i);
    v_rank := v_rank || format(', case when q%s > 0 then bit_count(substring(x%1$s from 1 for p) | substring(y%1$s from 1 for p))::int end n%1$s', i);
    v_count := v_count || format(', case when q%s = 0 then 0 else coalesce(nullif(case when t%1$s is not null then get_byte(t%1$s, n%1$s - 1) else get_byte(substring(f%1$s from n%1$s for 1), 0) end, 255), (select b & 4095 from unnest(o%1$s) b where b >> 12 = n%1$s)) end k%1$s', i);
  end loop;
  if p_words > 0 then
    p_inner := format('select *%s from (select *%s from (select *%s from (%s) s0 offset 0) s1 where %s >= $8 offset 0) s2 offset 0', v_count, v_rank, v_level, p_inner, v_bound);
  end if;
  return format('select array_agg(c), array_agg(s) from (select r * 16000 + p c, %s s from (select *, 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * case when h = 0 then 0 else ((h & 1023) | 1024) * power(2::float8, (h >> 10) - 25) end / $10) nm
    from (select *, %s h from (%s) s3 offset 0) s4 offset 0) s5 offset 0) s6', p_sum,
    case when p_near then 'get_byte(dls, ((p - 1) % 2000) * 2) * 256 + get_byte(dls, ((p - 1) % 2000) * 2 + 1)' else '(select get_byte(e.dls, ((p - 1) % 2000) * 2) * 256 + get_byte(e.dls, ((p - 1) % 2000) * 2 + 1) from lens e where e.block_no = r * 8 + (p - 1) / 2000)' end, p_inner);
end $f$;

-- The score that `want` chunks are expected to reach, read from how many reach each of 64 even steps.
create or replace function tiers_guess(p_tail float8[], p_step float8, p_want float8) returns float8 language sql immutable as $$
  select coalesce((select (b - 1 + case when next_v > 0 then least(1, ln(v / p_want) / nullif(ln(v / next_v), 0)) else 0.5 end) * p_step from (select b, v, lead(v) over (order by b) next_v from unnest(p_tail) with ordinality u(v, b)) x where v >= p_want and v > 0 order by b desc limit 1), 0) $$;

drop function if exists rank_tiers(text[], int, text[], text[], boolean, boolean, boolean);
create or replace function rank_tiers(p_terms text[], p_k int, p_lo text[], p_hi text[], p_everything boolean default false, p_corpus boolean default false, p_trace boolean default false,
  out chunk int, out score bigint) returns setof record
language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_material = off set enable_hashjoin = off set enable_nestloop = on set enable_mergejoin = on
set plan_cache_mode = force_generic_plan set from_collapse_limit = 1 set join_collapse_limit = 1
as $f$
declare
  c_width constant int := 16000;
  c_unit constant float8 := 4294967296;         -- one is 2^32 in a score
  c_uses constant text[] := array['{2,3,4,5,6,7}', '{2,4,6}', '{2,4}', '{2}'];
  c_goal constant int := 96;                    -- the steps a goal is cut into when the marks are planned
  c_zero constant varbit := repeat('0', 16000)::varbit;
  v_words int := cardinality(p_terms);
  v_ir int[]; v_f int[]; v_t int[]; v_s int[]; v_e int[];             -- a partial caller's intervals: range, first and last position, first and last number
  v_r int[]; v_a int[]; v_b int[];                                    -- the ranges it reaches, and the slices of v_f in each
  v_dead boolean; v_n bigint; v_total float8; v_dfs bigint[]; v_avg float8; v_idf float8[]; v_ratio float8;
  v_h int[]; v_hist float8[]; v_seen float8; v_hdf float8[]; v_all_n float8;
  v_lc int[]; v_lp int[]; v_lw int[]; v_li int[];
  v_u float8[]; v_most float8; v_units float8[]; v_iu int[];
  v_chunks int[] := '{}'; v_scores bigint[] := '{}'; v_theta float8 := 0; v_got int[]; v_sc bigint[]; v_count bigint;
  v_sql text; v_cols text; v_from text; v_score text; v_marks text[]; v_x text; v_min int; v_max int;
  v_tail float8[]; v_step float8; v_goal float8; v_want float8; v_kth float8; v_every int; v_tries int := 0;
  v_br int[]; v_ba int[]; v_bb int[]; v_rate float8 := 1; v_try float8; v_low float8;
  v_share float8[]; v_ops int; v_use int[]; v_cost float8; v_price float8; v_best_marks text[]; v_best_ops int;
  v_fc int[]; v_fu float8[]; v_list text; v_open_list text;
  v_near boolean; v_heavy int; v_all float8; v_reach float8; v_open int[]; v_oa int[]; v_ob int[]; v_part int; v_turn int; v_found bigint;
  i int; j int; r record; v_clock timestamptz := clock_timestamp();
begin
  if p_terms is null or p_k is null or p_k < 1 or (not p_everything and (p_lo is null or p_hi is null or cardinality(p_lo) <> cardinality(p_hi))) then
    raise exception 'a word search needs words, a count of one or more, and the path ranges the caller reads' using errcode = 'invalid_parameter_value';
  end if;
  -- 1. What the caller reaches.
  if p_everything then
    select array_agg(g order by g) into v_r from segments s cross join lateral generate_series(s.first_range, s.last_range) g;
  else
    select x.r, x.f, x.t, x.chunks, x.words into v_ir, v_f, v_t, v_n, v_total from tiers_reach(p_lo, p_hi) x; v_reach := v_n;
    if v_ir is null then return; end if;
    select array_agg(q.no * c_width + q.f order by q.o), array_agg(q.no * c_width + q.t order by q.o) into v_s, v_e from unnest(v_ir, v_f, v_t) with ordinality q(no, f, t, o);
    select array_agg(q.no order by q.no), array_agg(q.a order by q.no), array_agg(q.b order by q.no) into v_r, v_a, v_b from (select u.no, min(o)::int a, max(o)::int b from unnest(v_ir) with ordinality u(no, o) group by u.no) q;
  end if;
  if v_r is null then return; end if;
  v_min := v_r[1]; v_max := v_r[cardinality(v_r)];
  v_dead := exists (select from gone g where g.range_no between v_min and v_max);
  if p_trace then raise notice 'reach %: % ranges, % intervals', clock_timestamp() - v_clock, cardinality(v_r), cardinality(v_f); end if;

  -- The words of few postings, once.
  select array_agg(x.c order by x.c), array_agg(x.p order by x.c), array_agg(x.w order by x.c) into v_lc, v_lp, v_lw
    from (select q.o::int w, u.c, u.p from unnest(p_terms) with ordinality q(term, o) cross join lateral (select chunks, packed from light where term = q.term offset 0) l cross join lateral unnest(l.chunks, l.packed) u(c, p)) x
    where p_everything or v_e[width_bucket(x.c, v_s)] >= x.c;
  if v_dead and v_lc is not null then
    select array_agg(x.c order by x.c), array_agg(x.p order by x.c), array_agg(x.w order by x.c) into v_lc, v_lp, v_lw from (
      select u.c, u.p, u.w from (select l.no, l.c, l.p, l.w, (select g.alive::varbit(16000) from gone g where g.range_no = l.no) alive
          from (select (y.c - 1) / c_width no, array_agg(y.c) c, array_agg(y.p) p, array_agg(y.w) w from unnest(v_lc, v_lp, v_lw) y(c, p, w) group by 1 offset 0) l offset 0) z
        cross join lateral unnest(z.c, z.p, z.w) u(c, p, w) where z.alive is null or get_bit(z.alive, (u.c - 1) % c_width) = 1) x;
  end if;
  -- The words of many, rarest first, and how the chunks that hold each are spread over the levels.
  select array_agg(q.o order by q.many, q.o), array_agg(q.held order by q.many, q.o) into v_h, v_hist
    from (select u.o::int o, array[sum(l.held[1]), sum(l.held[2]), sum(l.held[3]), sum(l.held[4]), sum(l.held[5]), sum(l.held[6]), sum(l.held[7])]::float8[] held, sum((select sum(e) from unnest(l.held) e)) many
      from unnest(p_terms) with ordinality u(term, o) cross join lateral (select held from levels where term = u.term offset 0) l group by u.o) q;
  v_h := coalesce(v_h, '{}');

  -- The join of a statement: the ranges asked for, met with each word's rows and the dead.
  v_from := ''; v_cols := '';
  for i in 1..cardinality(v_h) loop
    v_from := v_from || format(' left join tier h%1$s on h%1$s.term = %2$L and h%1$s.range_no = i.r and h%1$s.range_no between %3$s and %4$s', i, p_terms[v_h[i]], v_min, v_max);
    v_cols := v_cols || format(', coalesce(h%s.x, h%1$s.sx::varbit(16000), $9) x%1$s, coalesce(h%1$s.y, h%1$s.sy::varbit(16000), $9) y%1$s, coalesce(h%1$s.z, h%1$s.sz::varbit(16000), $9) z%1$s, h%1$s.tfs t%1$s, h%1$s.far f%1$s, h%1$s.big o%1$s', i);
  end loop;
  -- A walk along each word when the ranges lie close, a seek for each range when they do not.
  perform set_config('enable_nestloop', case when cardinality(v_r) * 6 >= v_max - v_min + 1 then 'off' else 'on' end, true), set_config('enable_mergejoin', case when cardinality(v_r) * 6 >= v_max - v_min + 1 then 'on' else 'off' end, true);

  -- 2. The statistics.
  if p_corpus or p_everything then
    select c.chunks, c.words into v_n, v_total from corpus_statistics c;
    v_dfs := array(select coalesce(c.df, 0) from unnest(p_terms) with ordinality q(term, o) left join lateral (select df from corpus_words where term = q.term offset 0) c on true order by q.o);
  else
    v_x := '';
    for i in 1..cardinality(v_h) loop v_x := v_x || format(', sum(bit_count((substring(x%s from f for t - f + 1) | substring(y%1$s from f for t - f + 1))%s))', i, case when v_dead then ' & a' else '' end); end loop;
    v_sql := format('select array[null%s]::bigint[] %s from (select *%s from (select *, unnest($4[ia:ib]) f, unnest($5[ia:ib]) t from (select i.ia, i.ib %s %s from (select * from unnest($1, $2, $3) u(r, ia, ib) offset 0) i %s %s offset 0) q0 offset 0) q1 offset 0) q2',
      v_x, case when v_dead then ', sum(d2 - d1), sum(coalesce(gw[d2], 0) - coalesce(gw[d1], 0))' else ', 0, 0' end,
      case when v_dead then ', coalesce(substring(al from f for t - f + 1), substring(~$9 from 1 for t - f + 1)) a, coalesce(t - bit_count(substring(al from 1 for t)), 0)::int d2, coalesce(f - 1 - bit_count(substring(al from 1 for f - 1)), 0)::int d1' else '' end,
      v_cols, case when v_dead then ', g.alive::varbit(16000) al, g.words gw' else '' end, v_from, case when v_dead then format('left join gone g on g.range_no = i.r and g.range_no between %s and %s', v_min, v_max) else '' end);
    if cardinality(v_h) > 0 or v_dead then
      execute v_sql into v_dfs, v_count, v_kth using v_r, v_a, v_b, v_f, v_t, 0, 0, 0, c_zero;
      v_n := v_n - v_count; v_total := v_total - v_kth;
    end if;
    v_dfs := array(select coalesce((select v_dfs[1 + a.p] from unnest(v_h) with ordinality a(w, p) where a.w = q.o), 0) + (select count(*) from unnest(v_lw) w where w = q.o) from generate_series(1, v_words) q(o) order by q.o);
  end if;
  v_reach := case when p_everything or not p_corpus then v_n else v_reach end;
  if coalesce(v_n, 0) <= 0 or coalesce(v_reach, 0) <= 0 then return; end if;
  v_avg := v_total / v_n; v_ratio := 256 / v_avg;
  v_idf := array(select case when df = 0 then 0 else greatest(1, floor(ln(1 + (v_n - df + 0.5::float8) / (df + 0.5::float8)) * 1048576 + 0.5)) / 1048576 end from unnest(v_dfs) with ordinality u(df, o) order by o);
  if p_trace then raise notice 'statistics %: n % avg % dfs %', clock_timestamp() - v_clock, v_n, v_avg, v_dfs; end if;

  -- What a level of a word of many adds at most: eight numbers a word, level 0 first.
  v_u := array(select case when l = 0 then 0 else v_idf[h.w] * 2.2 * tiers_bound(case when l = 7 then 1 else ((edges())[greatest(l, 2) + 1] - 1) / 4095.0::float8 end, v_ratio) * c_unit * (1 + 1e-9) end from unnest(v_h) with ordinality h(w, o) cross join generate_series(0, 7) l order by h.o, l);
  v_most := (select coalesce(sum(v_u[g * 8]), 0) from generate_series(1, cardinality(v_h)) g);

  -- The end of every statement that scores: from a chunk's levels to its bound, its counts, its length and its score.
  v_score := '0::bigint'; 
  for i in 1..cardinality(v_h) loop
    v_score := v_score || format(' + case when k%s > 0 then trunc($7[%s] * k%1$s * 2.2::float8 / (k%1$s + nm) * 4294967296::float8 + 0.5)::bigint else 0 end', i, v_h[i]);
  end loop;

  -- 3. Every chunk that holds a word of few and can still be among the best.
  if v_lc is not null then
    -- Its count is stored, so its length is known to within one 4,095th: a bound from both sides. The best by those bounds come first,
    -- so when there are many of them the rest are held against a floor.
    select array_agg(c order by ub desc, c), array_agg(ub order by ub desc, c), (select min(z.lb) from (select y.lb from unnest(array_agg(q.lb)) y(lb) order by y.lb desc limit p_k) z), count(*)
      into v_fc, v_fu, v_kth, v_count from (
        select c, sum(v_idf[w] * 2.2 * tf / (tf + greatest(0.3, 0.3 + (tf * (4095.0 - b) / b - 0.3) * v_ratio)) * c_unit * (1 + 1e-9)) ub,
          sum(v_idf[w] * 2.2 * tf / (tf + greatest(0.3, 0.3 + (tf * (4095.0 - greatest(b - 1, 0.5)) / greatest(b - 1, 0.5) - 0.3) * v_ratio)) * c_unit * (1 - 1e-9)) lb
          from (select y.c, y.w, (y.p >> 12)::float8 b, (y.p & 4095)::float8 tf from unnest(v_lc, v_lp, v_lw) y(c, p, w) offset 0) y group by c) q;
    if v_count >= p_k then v_theta := greatest(0, v_kth - v_words); end if;
    v_li := array(select distinct w from unnest(v_lw) w order by w);
    v_x := v_score; v_sql := ''; v_list := ''; v_open_list := '';
    foreach j in array v_li loop
      v_x := v_x || format(' + case when l%s > 0 then trunc($7[%1$s] * l%1$s * 2.2::float8 / (l%1$s + nm) * 4294967296::float8 + 0.5)::bigint else 0 end', j);
      v_sql := v_sql || format(', max(p & 4095) filter (where w = %s) l%1$s', j);
      v_list := v_list || format(', array_agg(l%s) l%1$s', j); v_open_list := v_open_list || format(', unnest(i.l%s) l%1$s', j);
    end loop;
    v_sql := format('select (c - 1) / 16000 r, (c - 1) %% 16000 + 1 p, sum(ub) ub %s from (select c, 0 p, 0 w, ub from unnest($1, $2) u(c, ub) union all select c, p, w, 0 from unnest($3, $4, $5) v(c, p, w)) z group by c having sum(ub) > 0', v_sql);
    -- The rows of a range are opened once for all its chunks.
    if cardinality(v_h) > 0 then
      v_sql := format('select r %s, unnest(i.p) p, unnest(i.ub) ub %s from (select i.* %s from (select r, array_agg(p) p, array_agg(ub) ub %s from (%s) k group by r offset 0) i %s offset 0) i offset 0',
        (select string_agg(format(', x%s, y%1$s, z%1$s, t%1$s, f%1$s, o%1$s', g), '' order by g) from generate_series(1, cardinality(v_h)) g), v_open_list, v_cols, v_list, v_sql, v_from);
    end if;
    v_sql := tiers_score(v_sql, cardinality(v_h), v_x, 'ub', false);
    v_part := case when v_count > 6 * p_k + 1000 then 3 * p_k + 200 else v_count end;
    for i in 0..1 loop
      if i = 1 then v_count := (select count(*) from unnest(v_fu) u where u + v_most + v_words >= v_theta); end if;
      exit when i = 1 and v_part >= v_count;
      execute v_sql into v_got, v_sc using case i when 0 then v_fc[1:v_part] else v_fc[v_part + 1:v_count] end, case i when 0 then v_fu[1:v_part] else v_fu[v_part + 1:v_count] end, v_lc, v_lp, v_lw, v_u, v_idf, v_theta - v_words, c_zero, v_avg;
      v_chunks := v_chunks || v_got; v_scores := v_scores || v_sc;
      if cardinality(v_scores) >= p_k then v_theta := greatest(v_theta, (select min(s) from (select s from unnest(v_scores) s order by s desc limit p_k) q)); end if;
      if p_trace then raise notice 'few %: % of % scored, floor %', clock_timestamp() - v_clock, cardinality(v_chunks), cardinality(v_fc), v_theta / c_unit; end if;
    end loop;
  end if;

  -- 4. The chunks that hold only words of many. How many reach a score is guessed first, as if the words fell independently.
  v_heavy := cardinality(v_h);
  if v_heavy > 0 and v_most > 0 and v_most + v_words >= v_theta then
    v_all := (select sum(last_range - first_range + 1) * 16000.0 from segments);
    if p_everything or not p_corpus then
      v_hdf := array(select v_dfs[w]::float8 from unnest(v_h) with ordinality u(w, o) order by o);
    else
      -- The caller's own counts are not asked for, so up to 64 of its ranges tell how common the words are there.
      v_hdf := array(select coalesce((select sum(d.df) from (select x.no from unnest(v_r) with ordinality x(no, o) where x.o % (cardinality(v_r) / 64 + 1) = 0) x cross join lateral (select df from tier where term = p_terms[u.w] and range_no = x.no offset 0) d), 0)
        / (cardinality(v_r) / (cardinality(v_r) / 64 + 1) * 16000.0) * v_reach from unnest(v_h) with ordinality u(w, o) order by u.o);
    end if;
    v_step := v_most / 64;
    v_share := array(select v_hist[g][l] / (select sum(v_hist[g][m]) from generate_series(1, 7) m) * v_hdf[g] / v_reach from generate_series(1, v_heavy) g cross join generate_series(1, 7) l order by g, l);
    v_tail := tiers_spread(v_heavy, v_share, array(select (v_u[(g - 1) * 8 + l + 1] + case when l = 7 then v_u[g * 8] * 0.95 when l > 2 then v_u[(g - 1) * 8 + l] else 0.7 * v_u[(g - 1) * 8 + l + 1] end) / 2 from generate_series(1, v_heavy) g cross join generate_series(1, 7) l order by g, l), v_step, v_reach);
    if p_trace then raise notice 'guess %: %', clock_timestamp() - v_clock, (select string_agg(round(v)::text, ' ') from unnest(v_tail) v); end if;
    v_open := v_r; v_oa := v_a; v_ob := v_b;

    -- One word of many: its strongest postings are listed, so a caller who reads enough of the index needs no more of it.
    if v_heavy = 1 and p_k * v_all / v_reach < 12000 then
      v_part := (select min(n) from generate_series(0, 5) n where 16 * 4 ^ n >= 1.3 * p_k * v_all / v_reach);
      for i in 0..1 loop
        select array_agg(w.c), array_agg(w.s) into v_got, v_sc from (select q.c, q.s from (
          select z.c, z.s from (
            select y.c, trunc(v_idf[v_h[1]] * y.tf * 2.2::float8 / (y.tf + 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * y.dl / v_avg)) * c_unit + 0.5)::bigint s
              from (select u.c, (u.h >> 12)::float8 dl, (u.h & 4095)::float8 tf from (select chunks, held from strong where term = p_terms[v_h[1]] and case when i = 0 then part <= v_part else part > v_part end
                  and v_idf[v_h[1]] * 2.2 * tiers_bound(top / 4095.0::float8, v_ratio) * c_unit * (1 + 1e-9) + 1 >= v_theta offset 0) l cross join lateral unnest(l.chunks, l.held) u(c, h)
                where p_everything or v_e[width_bucket(u.c, v_s)] >= u.c offset 0) y offset 0) z
            where z.s >= v_theta order by z.s desc, z.c offset 0) q
          where not v_dead or coalesce((select get_bit(g.alive, (q.c - 1) % c_width) from gone g where g.range_no = (q.c - 1) / c_width), 1) = 1 limit p_k) w;
        select array_agg(c), array_agg(s) into v_chunks, v_scores from (select c, max(s) s from unnest(v_chunks || v_got, v_scores || v_sc) x(c, s) group by c order by s desc, c limit p_k) q;
        if cardinality(v_scores) >= p_k then v_theta := greatest(v_theta, v_scores[p_k]); end if;
        if p_trace then raise notice 'strong %: part %, floor %', clock_timestamp() - v_clock, v_part, v_theta / c_unit; end if;
      end loop;
      -- The segments whose list ends above the floor are still open.
      select array_agg(x.first_range), array_agg(x.last_range) into v_got, v_li from (
        select s.first_range, s.last_range, l.held, (select array[t.least, (select sum(p.postings) from strong p where p.term = l.term and p.segment = l.segment)] from strong t where t.term = l.term and t.segment = l.segment order by t.part desc limit 1) t
          from levels l join segments s on s.segment = l.segment where l.term = p_terms[v_h[1]] offset 0) x
        where x.t is null or (x.t[2] < (select sum(e) from unnest(x.held) e) and v_idf[v_h[1]] * 2.2 * tiers_bound(x.t[1] / 4095.0::float8, v_ratio) * c_unit * (1 + 1e-9) + 1 >= v_theta);
      if v_got is null then v_open := '{}';
      else select coalesce(array_agg(x.no order by x.no), '{}'), array_agg(x.a order by x.no), array_agg(x.b order by x.no) into v_open, v_oa, v_ob from unnest(v_r, v_a, v_b) x(no, a, b) where exists (select from unnest(v_got, v_li) o(a, b) where x.no between o.a and o.b);
      end if;
    end if;

    -- Everything else is read from the bits. A sixteenth of many ranges is read first, and tells the score to ask the rest for.
    -- An answer stands when the k-th score found is no lower than the score asked for. Otherwise a lower one is asked for.
    v_every := case when cardinality(v_open) >= 96 and v_theta = 0 then 16 else 1 end;
    v_want := case when v_every = 1 then case when v_heavy = 1 then 1 else 1.5 end * p_k + 3 * sqrt(p_k) + 40 else ceil(p_k / 16.0 + 2 * sqrt(p_k / 16.0) + 1) end;
    v_try := greatest(v_theta, tiers_guess(v_tail, v_step, v_want * case when v_every = 1 then 1 else 32 end));
    v_turn := case when v_every = 1 then 0 else 1 end;                 -- 0 reads every open range, 1 the sample, 2 the rest
    while cardinality(v_open) > 0 loop
      v_tries := v_tries + 1;
      if v_try <= v_words then v_iu := array_fill(c_goal, array[v_heavy * 7]);
      else v_iu := array(select least(c_goal, ceil(v_u[(g - 1) * 8 + l + 1] / (v_try - v_words) * c_goal))::int from generate_series(1, v_heavy) g cross join generate_series(1, 7) l order by g, l); end if;
      -- Telling every level apart scores the fewest chunks and costs the most operations. When those cost more than 3 ms, coarser ways are priced
      -- by the counts at hand: a microsecond an operation on 16,000 bits, and two for each chunk that is marked and then dropped by its levels.
      -- Planning an operation costs 35, whatever the size of the index.
      v_part := case v_turn when 1 then 16 else 1 end; v_cost := null; v_best_marks := null;
      foreach v_x in array c_uses loop
        select * into v_marks, v_ops from tiers_marks(v_iu, v_heavy, c_goal, case when p_everything then '' else 'b' end, v_x::int[]);
        exit when v_marks is null;
        v_price := v_ops * (35 + (1.1 * v_reach / c_width + 0.08 * coalesce(cardinality(v_f), 0)) / v_part);
        exit when v_cost is null and v_price < 3000 and v_try > v_words;
        v_price := v_price + 2.1 / v_part * (tiers_spread(v_heavy, v_share, array(select v_u[(g - 1) * 8 + 1 + (select coalesce(min(u), 8) - 1 from unnest(v_x::int[]) u where u > l)] from generate_series(1, v_heavy) g cross join generate_series(1, 7) l order by g, l), v_step, v_reach))[least(64, greatest(1, ceil(v_try / v_step)::int))];
        if v_cost is null or v_price < v_cost then v_cost := v_price; v_use := v_x::int[]; v_best_marks := v_marks; v_best_ops := v_ops; end if;
      end loop;
      if p_trace then raise notice 'levels %', clock_timestamp() - v_clock; end if;
      if v_best_marks is not null then v_marks := v_best_marks; v_ops := v_best_ops; else v_use := '{2,3,4,5,6,7}'; end if;
      v_got := null; v_sc := null;
      if v_marks is not null then
        v_sql := format('select i.* %s %s from %s i %s %s offset 0', v_cols, case when v_dead then ', g.alive::varbit(16000) al' else '' end,
          case when p_everything then '(select r, 1 f from unnest($1) u(r) offset 0)' else '(select * from unnest($1, $2, $3) u(r, ia, ib) offset 0)' end, v_from,
          case when v_dead then format('left join gone g on g.range_no = i.r and g.range_no between %s and %s', v_min, v_max) else '' end);
        if not p_everything then
          v_x := '';
          for i in 1..v_heavy loop v_x := v_x || format(', substring(x%s from f for t - f + 1) bx%1$s, substring(y%1$s from f for t - f + 1) by%1$s, substring(z%1$s from f for t - f + 1) bz%1$s', i); end loop;
          v_sql := format('select * %s from (select *, unnest($4[ia:ib]) f, unnest($5[ia:ib]) t from (%s) j0 offset 0) j1 offset 0', v_x || case when v_dead then ', substring(al from f for t - f + 1) a' else '' end, v_sql);
        end if;
        foreach v_x in array v_marks loop v_sql := format('select * %s from (%s) m0 offset 0', v_x, v_sql); end loop;
        if v_dead then v_sql := format('select *, case when %s is null then m else m & %1$s end n from (%s) m1 offset 0', case when p_everything then 'al' else 'a' end, v_sql); end if;
        v_x := case when v_dead then 'n' else 'm' end;
        v_near := v_want / v_part > greatest(v_reach / 2000, cardinality(v_f));
        if v_near then
          v_sql := format('select *, unnest(tiers_bits(mj)) + fj - 1 p from (select *, substring(%1$s from fj - f + 1 for (j + 1) * 2000 - fj + 1) mj, (select e.dls from lens e where e.block_no = r * 8 + j) dls from (select *, greatest(f, j * 2000 + 1) fj from (
            select *, generate_series((f - 1) / 2000, (f + length(%1$s) - 2) / 2000) j from (%2$s) m2 where bit_count(%1$s) > 0 offset 0) m4 offset 0) m5 where bit_count(substring(%1$s from fj - f + 1 for (j + 1) * 2000 - fj + 1)) > 0 offset 0) m6 offset 0', v_x, v_sql);
        else v_sql := format('select *, unnest(tiers_bits(%s)) + f - 1 p from (%s) m2 where bit_count(%1$s) > 0 offset 0', v_x, v_sql); end if;
        v_sql := tiers_score(v_sql, v_heavy, v_score, '0', v_near);
        if v_turn = 0 then v_br := v_open; v_ba := v_oa; v_bb := v_ob;
        else select array_agg(no order by no), array_agg(a order by no), array_agg(b order by no) into v_br, v_ba, v_bb from unnest(v_open, v_oa, v_ob) with ordinality x(no, a, b, o) where (o % 16 = 8) = (v_turn = 1); end if;
        if p_trace then raise notice 'text %: % characters', clock_timestamp() - v_clock, length(v_sql); end if;
        execute v_sql into v_got, v_sc using v_br, v_ba, v_bb, v_f, v_t, v_u, v_idf, greatest(1, v_try - v_words), c_zero, v_avg;
      end if;
      v_found := (select count(*) from unnest(v_sc) s where s >= v_try);
      if p_trace then raise notice 'bits %: turn %, asked %, levels %, % operations, scored %, found %', clock_timestamp() - v_clock, v_turn, v_try / c_unit, v_use, v_ops, coalesce(cardinality(v_sc), 0), v_found; end if;
      select array_agg(c), array_agg(s) into v_chunks, v_scores from (select c, max(s) s from unnest(v_chunks || v_got, v_scores || v_sc) x(c, s) group by c order by s desc, c limit p_k) q;
      if cardinality(v_scores) >= p_k then v_theta := greatest(v_theta, v_scores[p_k]); end if;
      if v_turn = 1 then
        v_low := v_try;
        if v_found >= v_want then v_try := (select min(s) from (select s from unnest(v_sc) s order by s desc limit v_want::int) q); v_turn := 2;
        else
          v_rate := (v_found + 0.5) / (2 * v_want); v_try := tiers_guess(v_tail, v_step, v_want * 16 / v_rate);
          v_turn := case when v_try < v_low then 0 else 2 end;
        end if;
        v_try := greatest(v_try, v_theta); if v_try >= v_low then v_turn := 2; end if;
        v_want := 1.5 * p_k + 3 * sqrt(p_k) + 3;
        continue;
      end if;
      exit when v_try <= v_theta or v_try = 0;
      -- Too few: ask for a score the guess says eight times as many reach, or for the k-th found so far.
      v_want := v_want * 8; v_low := v_try; v_turn := 0;
      v_try := greatest(v_theta, least(v_try * 0.9, tiers_guess(v_tail, v_step, v_want / v_rate)));
      -- The count found and the count guessed lower down are two points of a falling curve, and the score to ask for lies between them.
      -- That is tried once. The k-th best score so far is sure to be enough, so when it is near it is asked for at once.
      if v_found >= 8 and v_tries <= 2 and v_want > v_found then v_try := greatest(v_try, v_low - (v_low - v_try) * least(1, ln((2.0 * p_k + 40) / v_found) / ln(v_want / v_found))); end if;
      if v_theta > 0 and (v_theta >= 0.85 * v_low or v_tries > 2) then v_try := v_theta; end if;
      if v_tries > 12 then v_try := v_theta; end if;
    end loop;
  end if;
  if p_trace then raise notice 'done %', clock_timestamp() - v_clock; end if;
  return query select c, max(s) s from unnest(v_chunks, v_scores) u(c, s) where s > 0 group by c order by 2 desc, 1 limit p_k;
end $f$;
