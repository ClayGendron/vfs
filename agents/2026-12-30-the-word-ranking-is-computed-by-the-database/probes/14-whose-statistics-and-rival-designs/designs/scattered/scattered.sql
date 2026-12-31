create or replace aggregate bits_joined(bit varying) (sfunc = bitcat, stype = bit varying);

-- The places of the set bits, in order. Only the stretches that hold one are read as text.
create or replace function places(p_marks bit varying) returns int[] language sql immutable set jit = off as $$
  select array_agg(j + p order by j, p) from (select j, substring(p_marks from j + 1 for 1024) s from generate_series(0, length(p_marks) - 1, 1024) j offset 0) x,
    lateral (select sum(octet_length(e) + 1) over (rows unbounded preceding)::int p from string_to_table(s::text, '1') e) y where bit_count(s) > 0 and p <= length(s) $$;

-- The three planes of one word, cut to the readable pieces of some ranges and laid end to end.
create or replace function planes_cut(p_term text, r_no int[], r_a int[], r_b int[], r_n int[], i_f int[], i_n int[], out b0 bit varying, out b1 bit varying, out b2 bit varying) language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $f$
declare v_zeros constant bit varying := (0::bit(16000))::bit varying; v_ranges constant int := cardinality(r_no);
  v_size constant int := ceil(v_ranges / ceil(sqrt(r_b[v_ranges] - r_a[1] + 1)));
begin
  -- Joining copies what is joined so far, so the ranges are joined in groups first, about as many as the root of the pieces.
  select bits_joined(z.x0), bits_joined(z.x1), bits_joined(z.x2) into b0, b1, b2 from generate_series(1, v_ranges, v_size) g(g), lateral (
    select bits_joined(coalesce(e.x0, substring(v_zeros from 1 for r_n[o.o]))) x0, bits_joined(coalesce(e.x1, substring(v_zeros from 1 for r_n[o.o]))) x1, bits_joined(coalesce(e.x2, substring(v_zeros from 1 for r_n[o.o]))) x2
      from generate_series(g.g, least(g.g + v_size - 1, v_ranges)) o(o) left join lateral (select w.b0, w.b1, w.b2 from words w where w.term = p_term and w.range_no = r_no[o.o] offset 0) h on true,
        lateral (select bits_joined(substring(h.b0 from i.f for i.n)) x0, bits_joined(substring(h.b1 from i.f for i.n)) x1, bits_joined(substring(h.b2 from i.f for i.n)) x2 from unnest(i_f[r_a[o.o]:r_b[o.o]], i_n[r_a[o.o]:r_b[o.o]]) i(f, n)) e) z;
end $f$;

-- The same of the numbers that count: every readable place but the dead. Null when no range of these holds a dead number.
create or replace function live_cut(r_no int[], r_a int[], r_b int[], r_n int[], i_f int[], i_n int[]) returns bit varying language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $f$
declare v_ones constant bit varying := (~0::bit(16000))::bit varying; v_ranges constant int := cardinality(r_no); v_size constant int := ceil(v_ranges / ceil(sqrt(r_b[v_ranges] - r_a[1] + 1)));
begin
  if not exists (select from unnest(r_no) r(no), lateral (select from gone where range_no = r.no offset 0) h) then return null; end if;
  return (select bits_joined(z.x) from generate_series(1, v_ranges, v_size) g(g), lateral (
    select bits_joined(coalesce(e.x, substring(v_ones from 1 for r_n[o.o]))) x from generate_series(g.g, least(g.g + v_size - 1, v_ranges)) o(o) left join lateral (select ~w.bits bits from gone w where w.range_no = r_no[o.o] offset 0) h on true,
      lateral (select bits_joined(substring(h.bits from i.f for i.n)) x from unnest(i_f[r_a[o.o]:r_b[o.o]], i_n[r_a[o.o]:r_b[o.o]]) i(f, n)) e) z);
end $f$;

-- The three planes of one word over some ranges at their full width. In a range that holds few postings every holder has the top level: the vector of `heavy` makes such bits faster than a list does.
create or replace function planes_whole(p_term text, r_no int[], out b0 bit varying, out b1 bit varying, out b2 bit varying) language sql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $$
  select bits_joined(coalesce(h.b0, t.x, 0::bit(16000)::bit varying)), bits_joined(coalesce(h.b1, t.x, 0::bit(16000)::bit varying)), bits_joined(coalesce(h.b2, t.x, 0::bit(16000)::bit varying))
    from unnest(r_no) r(no) left join lateral (select b0, b1, b2, df from words where term = p_term and range_no = r.no offset 0) h on true
      left join lateral (select binary_quantize(held::vector)::bit varying x from heavy where h.df < 1000 and term = p_term and range_no = r.no offset 0) t on true $$;

-- The numbers of one range that count for this caller, or null when all do: the readable pieces, each written as the gap before it and its length, less the dead.
create or replace function counts_here(p_no int, i_f int[], i_n int[]) returns bit varying language sql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $$
  select case when m.x is null then ~d.x when d.x is null then m.x else m.x & ~d.x end from (select 1) o(o)
    left join (select bits_joined(substring((0::bit(16000)::bit varying || ~0::bit(16000)::bit varying) from 16001 - (i.f - i.before) for i.f - i.before + i.n)) || substring(0::bit(16000)::bit varying from 1 for 16001 - max(i.f + i.n)) x
      from (select u.f, u.n, lag(u.f + u.n, 1, 1) over () before from unnest(i_f, i_n) u(f, n)) i) m on true
    left join (select bits x from gone where range_no = p_no) d on true $$;

-- One word's planes from postings held one by one, written as text with a hexadecimal digit for four places.
create or replace function planes_of(p_places int[], p_values int[], p_before int, p_length int, out b0 bit varying, out b1 bit varying, out b2 bit varying) language sql immutable set jit = off as $$
  select substring(('x' || coalesce(string_agg(repeat('0', z.gap) || to_hex(z.x0), '' order by z.d), '') || repeat('0', z.digits - coalesce(max(z.d), -1) - 1))::bit varying from 1 for p_length),
    substring(('x' || coalesce(string_agg(repeat('0', z.gap) || to_hex(z.x1), '' order by z.d), '') || repeat('0', z.digits - coalesce(max(z.d), -1) - 1))::bit varying from 1 for p_length),
    substring(('x' || coalesce(string_agg(repeat('0', z.gap) || to_hex(z.x2), '' order by z.d), '') || repeat('0', z.digits - coalesce(max(z.d), -1) - 1))::bit varying from 1 for p_length)
    from (select n.digits, e.d, e.d - lag(e.d, 1, -1) over (order by e.d) - 1 gap, e.x0, e.x1, e.x2 from (select (p_length + 3) / 4 digits offset 0) n left join (
      select u.p / 4 d, sum((u.v >> 12 & 1) * (8 >> u.p % 4))::int x0, sum((u.v >> 13 & 1) * (8 >> u.p % 4))::int x1, sum((u.v >> 14 & 1) * (8 >> u.p % 4))::int x2
        from (select i.p - p_before - 1 p, i.v from unnest(p_places, p_values) i(p, v) offset 0) u where u.p between 0 and p_length - 1 group by u.p / 4) e on true) z group by z.digits $$;

-- The exact scores of some chunks, a whole number a word, summed: the place of each among those given, and its score.
-- A word is looked up in its row of the chunk's range, and postings held one by one are added from where they are held.
create or replace function exact(p_terms text[], p_look boolean[], p_thin boolean, p_idfs float8[], p_avg float8, p_chunks int[], p_places int[], p_before int,
  s_w int[], s_p int[], s_v int[], out o_i int[], out o_s bigint[]) language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $f$
declare c_unit constant float8 := 4294967296; v_norms float8[];
begin
  -- Chunks of one range share their rows, so a row is met once whatever the number of chunks.
  v_norms := array(select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * (get_byte(h.dls, e.at) * 256 + get_byte(h.dls, e.at + 1)) / p_avg)
    from (select u.c / 16000 * 17 + u.c % 16000 / 960 piece, array_agg(u.i) i, array_agg(u.c % 16000 % 960 * 2) at from (select n.c - 1 c, n.i from unnest(p_chunks) with ordinality n(c, i) offset 0) u group by 1) g,
      lateral (select dls from lengths where piece = g.piece offset 0) h, unnest(g.i, g.at) e(i, at) order by e.i);
  with met as materialized (select (u.c - 1) / 16000 no, array_agg(u.i::int) i, array_agg((u.c - 1) % 16000 + 1) p, array_agg(u.p) place from unnest(p_chunks, p_places) with ordinality u(c, p, i) group by 1)
  select array_agg(z.i), array_agg(z.s) into o_i, o_s from (
    select y.i, sum(trunc(p_idfs[y.w] * y.tf * 2.2::float8 / (y.tf + v_norms[y.i]) * c_unit + 0.5)::bigint)::bigint s from (
      select e.i, n.w, (case when h.b0 is null then h.packed[width_bucket(e.p::int2, h.pos)]::int & 4095 when d.tf = 15 then h.large[width_bucket(e.p * 4096, h.large) + 1] & 4095 else d.tf end)::float8 tf
        from unnest(p_look) with ordinality n(look, w), met g, lateral (select b0, b1, b2, ranks, tfs, large, pos, packed from words where term = p_terms[n.w] and range_no = g.no offset 0) h,
          lateral (select u.i, u.p, u.place, (u.p - 1) / 1000 * 1000 a from unnest(g.i, g.p, g.place) u(i, p, place) offset 0) e,
          lateral (select h.ranks[e.a / 1000 + 1] + bit_count(substring(h.b0 from e.a + 1 for e.p - 1 - e.a) | substring(h.b1 from e.a + 1 for e.p - 1 - e.a) | substring(h.b2 from e.a + 1 for e.p - 1 - e.a)) r offset 0) k,
          lateral (select (get_byte(h.tfs, (k.r / 2)::int) >> (4 * (1 - k.r % 2))::int) & 15 tf offset 0) d
        where n.look and case when h.b0 is null then p_thin and h.pos[width_bucket(e.p::int2, h.pos)] = e.p else get_bit(h.b0, e.p - 1) + get_bit(h.b1, e.p - 1) + get_bit(h.b2, e.p - 1) > 0 end
      union all
      select x.i, u.w, (u.v & 4095)::float8 from unnest(s_w, s_p, s_v) u(w, p, v), lateral (select width_bucket(u.p - p_before, p_places) i offset 0) x where x.i > 0 and p_places[x.i] = u.p - p_before) y
    group by y.i) z;
end $f$;

-- The words' weights added in binary, seven planes of bits, the lowest first. A level's weight is taken up to a whole number of units, so a sum is never under a chunk's score.
create or replace function sums(p0 bit varying[], p1 bit varying[], p2 bit varying[], p_caps float8[], p_unit float8) returns bit varying[] language plpgsql immutable as $f$
declare s bit varying[]; m bit varying[]; q int[]; a int[]; x bit varying; y bit varying; c bit varying; v_none constant bit varying := p0[1] & ~p0[1];
begin
  for w in 1..cardinality(p0) loop
    q := array(select ceil(u.cap / p_unit)::int from unnest(p_caps[w * 7 - 6:w * 7]) with ordinality u(cap, o) order by u.o);
    -- Bit j of a level's number is an exclusive or of some of the seven products of the level's own bits. `a` holds which, for all j at once.
    if q[1] = q[7] then m := array[p0[w] | p1[w] | p2[w]]; a := q[1:1];
    else
      x := p0[w] & p1[w];
      m := array[p0[w], p1[w], x, p2[w], p0[w] & p2[w], p1[w] & p2[w], x & p2[w]];
      a := array[q[1], q[2], q[3] # q[2] # q[1], q[4], q[5] # q[4] # q[1], q[6] # q[4] # q[2], q[7] # q[6] # q[5] # q[4] # q[3] # q[2] # q[1]];
    end if;
    c := v_none;
    for j in 1..7 loop
      x := null;
      for o in 1..cardinality(m) loop if (a[o] >> (j - 1)) & 1 = 1 then x := case when x is null then m[o] else x # m[o] end; end if; end loop;
      if w = 1 then s[j] := coalesce(x, v_none);
      elsif x is null then x := s[j]; s[j] := x # c; c := x & c;
      else y := s[j] # x; x := s[j] & x; s[j] := y # c; c := x | (y & c); end if;
    end loop;
  end loop;
  return s;
end $f$;

-- The places whose sum is p_least or more, among p_live when it is given.
create or replace function at_least(s bit varying[], p_least int, p_live bit varying) returns bit varying language plpgsql immutable as $f$
declare v bit varying;
begin
  if p_least > 127 then return null; end if;
  for j in 1..7 loop if (p_least >> (j - 1)) & 1 = 1 then v := case when v is null then s[j] else v & s[j] end; elsif v is not null then v := v | s[j]; end if; end loop;
  return case when p_live is null then v else v & p_live end;
end $f$;

-- The greatest sum that p_k places reach, found from the top bit down. 0 when fewer hold any word.
create or replace function reached_by(s bit varying[], p_k int, p_live bit varying) returns int language plpgsql immutable as $f$
declare v_over bit varying := s[1] & ~s[1]; v_even bit varying := coalesce(p_live, ~v_over); x bit varying; v_least int := 0;
begin
  for j in reverse 7..1 loop
    x := v_even & s[j];
    if bit_count(v_over | x) >= p_k then v_even := x; v_least := v_least + (1 << (j - 1)); else v_over := v_over | x; v_even := v_even & ~s[j]; end if;
  end loop;
  return v_least;
end $f$;

-- Which chunks can weigh p_need or more, as an expression over the planes of the words: an or of ands over "word w is of level l or more".
-- Null is no chunk, and an empty string every chunk. p_caps holds the greatest weight of each level, seven a word, and p_names the text of each level.
create or replace function reaching(p_names text[], p_caps float8[], p_word int, p_need float8) returns text language plpgsql immutable as $f$
declare v_last constant int := cardinality(p_caps) / 7; v_at constant int := (p_word - 1) * 7; v_out text; x text; v_level int; v_before int := -1; v_rest float8;
begin
  if p_need <= 0 then return ''; end if;
  if p_word = v_last then
    for l in 1..7 loop if p_caps[v_at + l] >= p_need then return p_names[v_at + l]; end if; end loop;
    return null;
  end if;
  for l in 0..7 loop
    continue when l > 1 and p_caps[v_at + l] = p_caps[v_at + l - 1];
    v_rest := case when l = 0 then p_need else p_need - p_caps[v_at + l] end;
    if p_word = v_last - 1 then
      -- A level that leaves the last word the same level to reach as the level below it did adds nothing.
      v_level := case when v_rest <= 0 then 0 else 8 end;
      if v_level = 8 then for j in reverse 7..1 loop exit when p_caps[v_at + 7 + j] < v_rest; v_level := j; end loop; end if;
      continue when v_level = v_before or v_level > 7; v_before := v_level;
    end if;
    x := reaching(p_names, p_caps, p_word + 1, v_rest);
    continue when x is null;
    if x = '' then return case when l = 0 then '' else concat_ws(' | ', v_out, p_names[v_at + l]) end; end if;
    v_out := concat_ws(' | ', v_out, case when l = 0 then x else p_names[v_at + l] || ' & (' || x || ')' end);
  end loop;
  return v_out;
end $f$;

-- How much each word weighs. A weight is kept to 2^-20, which hides the last place of a logarithm, and is never 0 for a word that is there.
create or replace function idfs(p_n bigint, p_dfs bigint[]) returns float8[] language sql immutable set jit = off as $$
  select array(select case when u.df = 0 then 0 else greatest(1, round(ln(1 + (p_n - u.df + 0.5::float8) / (u.df + 0.5::float8)) * 1048576)) / 1048576 end from unnest(p_dfs) with ordinality u(df, o) order by u.o) $$;

-- Two lists of chunks and scores made one: the best p_k, best first, ties to the lower number.
create or replace function best(p_chunks int[], p_scores bigint[], p_more int[], p_more_scores bigint[], p_k int, p_from bigint, out o_chunks int[], out o_scores bigint[]) language sql immutable set jit = off as $$
  select array_agg(z.c), array_agg(z.s) from (select u.c, u.s from (select * from unnest(p_chunks, p_scores) union all select * from unnest(p_more, p_more_scores)) u(c, s) where u.s >= p_from order by u.s desc, u.c limit p_k) z $$;

-- The best k chunks when all that the caller reads can be held as bits.
-- It is cut out of every range and laid end to end, so the work follows what is readable and not where it stands. A chunk's place is its number in that row, from 1.
create or replace function rank_held(p_terms text[], p_k int, i_g int[], i_f int[], i_n int[], i_s int[], r_no int[], r_a int[], r_b int[], r_n int[], r_s int[], h_w int[], h_no int[], h_df int[], h_top real[],
  p_n bigint, p_total bigint, p_dfs bigint[], out chunk int, out score bigint) returns setof record language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $f$
#variable_conflict use_variable
declare
  c_unit constant float8 := 4294967296; c_pivot constant float8 := 256;
  c_step constant int := 1048576;            -- the most places of one batch
  c_few constant int := 1000;                -- a word of no more postings than this has its chunks scored outright
  c_caps constant int[] := array[2047, 2456, 2866, 3275, 3603, 3849, 4095]; -- the greatest bound of each level
  c_cuts constant int[] := array[2048, 2457, 2867, 3276, 3604, 3850];
  v_words constant int := cardinality(p_terms); v_avg constant float8 := p_total::float8 / p_n;
  b_a int[]; b_b int[]; b_s int[]; b_n int[]; v_batches int;     -- the batches, each a run of ranges: slice of the ranges, places before, length
  w_dense boolean[]; w_top float8[]; w_few boolean[]; w_look boolean[]; -- whether a word has rows of planes, its greatest bound, and whether its chunks are scored outright
  s_w int[]; s_p int[]; s_v int[]; s_a int[]; s_b int[];         -- postings held one by one: word, place, level * 4096 + tf, and the slice of each word
  a0 bit varying[] := '{}'; a1 bit varying[] := '{}'; a2 bit varying[] := '{}'; a_live bit varying[] := '{}'; v_at int; -- the planes of every word and batch
  p0 bit varying[]; p1 bit varying[]; p2 bit varying[]; s bit varying[]; v_live bit varying; v_marks bit varying; x bit varying; y bit varying; c bit varying; m bit varying[];
  v_dfs bigint[] := p_dfs; v_idfs float8[]; v_scales float8[]; v_caps float8[]; v_unit float8; v_least int; v_in int[];
  v_theta bigint := 0; v_chunks int[] := '{}'; v_best bigint[] := '{}'; e_p int[]; e_c int[]; e_i int[]; e_s bigint[]; e_few int[]; v_round int;
begin
  select array_agg(z.a), array_agg(z.b), array_agg(z.s), array_agg(z.n) into b_a, b_b, b_s, b_n
    from (select min(u.o)::int a, max(u.o)::int b, min(u.s) s, sum(u.n)::int n from unnest(r_n, r_s) with ordinality u(n, s, o) group by u.s / c_step order by 1) z;
  v_batches := cardinality(b_a);
  -- 1. The postings of thin rows and of the words of few, one by one.
  select array_agg(z.w), array_agg(z.p), array_agg(z.v) into s_w, s_p, s_v from (
    select e.w, i_s[e.i] + e.p - i_f[e.i] + 1 p, e.v::int from (
      select u.w, i.i, unnest(h.pos[d.a + 1:d.b]) p, unnest(h.packed[d.a + 1:d.b]) v from unnest(h_w, h_no, h_df) u(w, no, df), lateral (select pos, packed from words where term = p_terms[u.w] and range_no = u.no offset 0) h, lateral (select width_bucket(u.no, r_no) r offset 0) r,
        generate_series(r_a[r.r], r_b[r.r]) i(i), lateral (select width_bucket((i_f[i.i] - 1)::int2, h.pos) a, width_bucket((i_f[i.i] + i_n[i.i] - 1)::int2, h.pos) b offset 0) d where u.df < 1000 and d.b > d.a) e
    union all
    select e.w, i_s[e.i] + e.c - i_g[e.i] + 1, (width_bucket(e.v / 4096, c_cuts) + 1) * 4096 + (e.v & 4095) from (
      select n.o::int w, u.c, u.v, width_bucket(u.c, i_g) i from unnest(p_terms) with ordinality n(term, o), lateral (select chunks, packed from light where term = n.term offset 0) h, unnest(h.chunks, h.packed) u(c, v)) e where e.i > 0 and e.c < i_g[e.i] + i_n[e.i]
    order by 1, 2) z;
  select array_agg(z.dense), array_agg(z.top), array_agg(not z.dense and coalesce(z.b - z.a + 1, 0) <= c_few), array_agg(z.a), array_agg(z.b) into w_dense, w_top, w_few, s_a, s_b from (
    select g.w, exists (select from unnest(h_w, h_df) u(w, df) where u.w = g.w and u.df >= 1000) dense, case when exists (select from light where term = p_terms[g.w]) then 4095 else coalesce((select max(u.top) from unnest(h_w, h_top) u(w, top) where u.w = g.w) / 4096, 0) end top,
      (select min(u.o)::int from unnest(s_w) with ordinality u(w, o) where u.w = g.w) a, (select max(u.o)::int from unnest(s_w) with ordinality u(w, o) where u.w = g.w) b from generate_series(1, v_words) g(w) order by g.w) z;
  -- 2. The planes of the other words, and what the caller's part counts.
  if p_dfs is null then v_dfs := array_fill(0::bigint, array[v_words]); end if;
  for b in 1..v_batches loop
    v_live := live_cut(r_no[b_a[b]:b_b[b]], r_a[b_a[b]:b_b[b]], r_b[b_a[b]:b_b[b]], r_n[b_a[b]:b_b[b]], i_f, i_n); a_live[b] := v_live;
    for w in 1..v_words loop
      if w_few[w] then
        if p_dfs is null and s_a[w] is not null then v_dfs[w] := v_dfs[w] + (select count(*) from unnest(s_p[s_a[w]:s_b[w]]) u(p) where u.p > b_s[b] and u.p <= b_s[b] + b_n[b] and (v_live is null or get_bit(v_live, u.p - b_s[b] - 1) = 1)); end if;
        continue;
      end if;
      x := null;
      if w_dense[w] then select z.b0, z.b1, z.b2 into x, y, c from planes_cut(p_terms[w], r_no[b_a[b]:b_b[b]], r_a[b_a[b]:b_b[b]], r_b[b_a[b]:b_b[b]], r_n[b_a[b]:b_b[b]], i_f, i_n) z; end if;
      if s_a[w] is not null then
        select array[z.b0, z.b1, z.b2] into m from planes_of(s_p[s_a[w]:s_b[w]], s_v[s_a[w]:s_b[w]], b_s[b], b_n[b]) z;
        if x is null then x := m[1]; y := m[2]; c := m[3]; else x := x | m[1]; y := y | m[2]; c := c | m[3]; end if;
      end if;
      v_at := (w - 1) * v_batches + b; a0[v_at] := x; a1[v_at] := y; a2[v_at] := c;
      if p_dfs is null then v_dfs[w] := v_dfs[w] + bit_count(case when v_live is null then x | y | c else (x | y | c) & v_live end); end if;
    end loop;
  end loop;
  if coalesce((select max(u.df) from unnest(v_dfs) u(df)), 0) = 0 then return; end if;
  -- 3. The ranking. A score is rounded once a word, so it may stand above its bound by less than one a word.
  v_idfs := idfs(p_n, v_dfs);
  v_scales := array(select u.idf * 2.2 * greatest(1.0, v_avg / c_pivot) / 4095 * c_unit * (1 + 1e-9) from unnest(v_idfs) with ordinality u(idf, o) order by u.o);
  w_look := array(select u.dense and u.idf > 0 from unnest(w_dense, v_idfs) with ordinality u(dense, idf, o) order by u.o);
  v_in := array(select u.o::int from unnest(w_few, v_idfs) with ordinality u(few, idf, o) where not u.few and u.idf > 0 order by u.o);
  v_caps := array(select v_scales[u.w] * least(g.cap, w_top[u.w]) from unnest(v_in) with ordinality u(w, o), unnest(c_caps) with ordinality g(cap, l) order by u.o, g.l);
  v_unit := (select sum(v_caps[g.i * 7]) from generate_series(1, cardinality(v_in)) g(i)) / (127 - cardinality(v_in));
  for b in 1..v_batches loop
    v_live := a_live[b]; s := null; v_marks := null;
    e_few := array(select distinct u.p - b_s[b] from unnest(s_w, s_p) u(w, p) where w_few[u.w] and u.p > b_s[b] and u.p <= b_s[b] + b_n[b] and (v_live is null or get_bit(v_live, u.p - b_s[b] - 1) = 1) order by 1);
    -- The chunks of the words of few first, outright; then, with no k-th score yet, the chunks of the greatest sums; then all that can still reach the k-th score.
    v_round := 1;
    loop
      if v_round = 1 then e_p := e_few;
      else
        exit when cardinality(v_in) = 0 or v_unit * (127 - cardinality(v_in)) + v_words < v_theta;
        if s is null then
          p0 := '{}'; p1 := '{}'; p2 := '{}';
          for i in 1..cardinality(v_in) loop v_at := (v_in[i] - 1) * v_batches + b; p0[i] := a0[v_at]; p1[i] := a1[v_at]; p2[i] := a2[v_at]; end loop;
          s := sums(p0, p1, p2, v_caps, v_unit);
        end if;
        v_least := case when v_round = 2 then greatest(reached_by(s, p_k, v_live), 1) else greatest(ceil((v_theta - v_words) / v_unit), 1) end;
        x := at_least(s, v_least, v_live);
        if v_marks is not null then x := x & ~v_marks; end if;
        v_marks := x; e_p := places(x);
        if cardinality(e_few) > 0 and e_p is not null then e_p := array(select u.p from unnest(e_p) u(p) where e_few[width_bucket(u.p, e_few)] is distinct from u.p order by 1); end if;
      end if;
      if cardinality(e_p) > 0 then
        e_c := array(select i_g[u.i] + u.g - i_s[u.i] from (select e.g, e.o, width_bucket(e.g, i_s) i from (select n.p + b_s[b] - 1 g, n.o from unnest(e_p) with ordinality n(p, o)) e offset 0) u order by u.o);
        select z.o_i, z.o_s into e_i, e_s from exact(p_terms, w_look, false, v_idfs, v_avg, e_c, e_p, b_s[b], s_w, s_p, s_v) z;
        select z.o_chunks, z.o_scores into v_chunks, v_best from best(v_chunks, v_best, array(select e_c[u.i] from unnest(e_i) with ordinality u(i, o) order by u.o), e_s, p_k, v_theta) z;
        if cardinality(v_best) = p_k then v_theta := v_best[p_k]; end if;
      end if;
      exit when v_round = 3 or (v_round = 2 and v_least = 1);
      v_round := case when v_round = 1 and v_theta = 0 then 2 else 3 end;
    end loop;
  end loop;
  return query select u.c, u.s from unnest(v_chunks, v_best) u(c, s) order by u.s desc, u.c;
end $f$;

-- The best k chunks for a caller of everything, or of too much to hold: the ranges of the greatest bounds first, until none left can reach the k-th score.
create or replace function rank_by_range(p_terms text[], p_k int, p_everything boolean, i_g int[], i_f int[], i_n int[], r_no int[], r_a int[], r_b int[], r_n int[], h_w int[], h_no int[], h_df int[], h_top real[],
  p_n bigint, p_total bigint, p_dfs bigint[], out chunk int, out score bigint) returns setof record language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan as $f$
#variable_conflict use_variable
declare
  c_unit constant float8 := 4294967296; c_pivot constant float8 := 256; c_few constant int := 1000;
  c_caps constant int[] := array[2047, 2456, 2866, 3275, 3603, 3849, 4095];
  c_none constant bit varying := 0::bit(16000)::bit varying;
  v_words constant int := cardinality(p_terms); v_avg constant float8 := p_total::float8 / p_n; v_any_dead constant boolean := exists (select from gone);
  w_dense boolean[]; w_thin boolean[]; w_few boolean[]; w_top float8[]; w_look boolean[];
  s_w int[]; s_c int[]; s_v int[]; s_o int[];                    -- postings taken one by one: word, chunk, level * 4096 + tf; and their chunks, each once
  v_dfs bigint[] := p_dfs; v_idfs float8[]; v_scales float8[]; v_caps float8[]; v_names text[]; v_in int[]; v_unit float8; v_need float8; v_least int;
  v_order int[]; v_bounds float8[]; v_size int := 4; v_next int := 1; v_to int; v_batch int[]; v_from text; v_live text := ''; v_marks text; v_made text; v_made_for bigint := -1;
  p0 bit varying[]; p1 bit varying[]; p2 bit varying[]; s bit varying[]; v_counts bit varying; e_p int[];
  v_theta bigint := 0; v_chunks int[] := '{}'; v_best bigint[] := '{}'; e_c int[]; e_i int[]; e_s bigint[]; e_out int[]; v_seeded boolean;
begin
  select array_agg(z.dense), array_agg(z.thin), array_agg(not z.dense and z.df <= c_few), array_agg(z.top / 4096) into w_dense, w_thin, w_few, w_top from (
    select coalesce(bool_or(u.df >= 1000), false) dense, coalesce(bool_or(u.df < 1000), false) thin, coalesce(sum(u.df), 0) df, coalesce(max(u.top), 0) top from generate_series(1, v_words) g(w) left join unnest(h_w, h_df, h_top) u(w, df, top) on u.w = g.w group by g.w order by g.w) z;
  -- 1. The postings taken one by one: every light row, and the thin rows of a word with few in all. Only those that count for this caller.
  select array_agg(z.w), array_agg(z.c), array_agg(z.v) into s_w, s_c, s_v from (
    select y.w, y.c, y.v from (
      select u.w, u.no * 16000 + h.p c, h.v::int v from unnest(h_w, h_no) u(w, no), lateral (select unnest(pos) p, unnest(packed) v from words where term = p_terms[u.w] and range_no = u.no offset 0) h where w_few[u.w]
      union all select n.o::int, u.c, u.v & 4095 from unnest(p_terms) with ordinality n(term, o), lateral (select chunks, packed from light where term = n.term offset 0) h, unnest(h.chunks, h.packed) u(c, v)) y
      left join lateral (select bits from gone where v_any_dead and range_no = (y.c - 1) / 16000 offset 0) d on true, lateral (select width_bucket(y.c, i_g) i offset 0) i
      where (p_everything or (i.i > 0 and y.c < i_g[i.i] + i_n[i.i])) and (d.bits is null or get_bit(d.bits, (y.c - 1) % 16000) = 0) order by 1, 2) z;
  s_o := array(select distinct u.c from unnest(s_c) u(c) order by 1);
  -- 2. What the caller's part counts. A range read whole with nothing dead gives its stored counts, and any other is counted from its bits.
  if p_dfs is null then
    v_dfs := array(select coalesce(x.n, 0) + coalesce(y.n, 0) from generate_series(1, v_words) g(w) left join (select u.w, count(*) n from unnest(s_w) u(w) group by u.w) x on x.w = g.w
      left join (select z.w, sum(z.n) n from (
        select u.w, u.df::bigint n from unnest(h_w, h_no, h_df) u(w, no, df) where not w_few[u.w] and r_n[width_bucket(u.no, r_no)] = 16000 and not exists (select from gone where range_no = u.no)
        union all
        select n.o, case when h.b0 is null then (select count(*) from unnest(h.pos) p(p) where get_bit(m.x, p.p - 1) = 1) else bit_count((h.b0 | h.b1 | h.b2) & m.x) end
          from unnest(r_no, r_a, r_b, r_n) r(no, a, b, n) left join lateral (select from gone where range_no = r.no offset 0) d on true, lateral (select counts_here(r.no, case when r.n < 16000 then i_f[r.a:r.b] end, case when r.n < 16000 then i_n[r.a:r.b] end) x offset 0) m,
            unnest(p_terms, w_few) with ordinality n(term, few, o), lateral (select b0, b1, b2, pos from words where term = n.term and range_no = r.no offset 0) h where m.x is not null and not n.few) z group by z.w) y on y.w = g.w order by g.w);
  end if;
  if coalesce((select max(u.df) from unnest(v_dfs) u(df)), 0) = 0 then return; end if;
  -- 3. The weights. A score is rounded once a word, so it may stand above its bound by less than one a word.
  v_idfs := idfs(p_n, v_dfs);
  v_scales := array(select u.idf * 2.2 * greatest(1.0, v_avg / c_pivot) / 4095 * c_unit * (1 + 1e-6) from unnest(v_idfs) with ordinality u(idf, o) order by u.o);
  w_look := array(select not u.few and u.idf > 0 from unnest(w_few, v_idfs) with ordinality u(few, idf, o) order by u.o);
  -- 4. The chunks of the postings taken one by one, outright and first. Nothing else is needed when their scores are out of the other words' reach.
  if cardinality(s_o) > 0 then
    select z.o_i, z.o_s into e_i, e_s from exact(p_terms, w_look, true, v_idfs, v_avg, s_o, s_o, 0, s_w, s_c, s_v) z;
    select z.o_chunks, z.o_scores into v_chunks, v_best from best('{}', '{}', array(select s_o[u.i] from unnest(e_i) with ordinality u(i, o) order by u.o), e_s, p_k, 0) z;
    if cardinality(v_best) = p_k then v_theta := v_best[p_k]; end if;
  end if;
  -- 5. The other words: those with one level first and the last with three planes, so the or of ands has few parts. Each is a row a range in the search below.
  v_in := array(select u.o::int from unnest(w_look, w_dense) with ordinality u(look, dense, o) where u.look and (u.dense or w_thin[u.o]) order by u.dense, u.o);
  if cardinality(v_in) = 0 then return query select u.c, u.s from unnest(v_chunks, v_best) u(c, s) order by u.s desc, u.c; return; end if;
  v_caps := array(select v_scales[u.w] * least(case when w_dense[u.w] then g.cap else 4095 end, w_top[u.w]) from unnest(v_in) with ordinality u(w, o), unnest(c_caps) with ordinality g(cap, l) order by u.o, g.l);
  v_unit := (select sum(v_caps[g.i * 7]) from generate_series(1, cardinality(v_in)) g(i)) / (127 - cardinality(v_in));
  select array_agg(z.no), array_agg(z.bound) into v_order, v_bounds from (select u.no, sum(v_scales[u.w] * u.top / 4096) + v_words bound from unnest(h_w, h_no, h_top) u(w, no, top) where u.w = any(v_in) group by u.no order by 2 desc, 1) z;
  v_names := array(select case when not w_dense[u.w] then format('h%s.x0', u.o) else replace((array['(h#.x0 | h#.x1 | h#.x2)', '(h#.x1 | h#.x2)', '(h#.x2 | (h#.x0 & h#.x1))', 'h#.x2', '(h#.x2 & (h#.x0 | h#.x1))', '(h#.x2 & h#.x1)', '(h#.x2 & h#.x1 & h#.x0)'])[g.l], '#', u.o::text) end
    from unnest(v_in) with ordinality u(w, o), generate_series(1, 7) g(l) order by u.o, g.l);
  v_from := (select string_agg(format(case when not w_dense[u.w] then 'lateral (select coalesce((select binary_quantize(held::vector)::bit varying from heavy where term = $1[%1$s] and range_no = r.no), $2) x0 offset 0) h%2$s'
      when not w_thin[u.w] then 'lateral (select coalesce(w.b0, $2) x0, coalesce(w.b1, $2) x1, coalesce(w.b2, $2) x2 from (select 1) o left join (select * from words where term = $1[%1$s] and range_no = r.no) w on true offset 0) h%2$s'
      else 'lateral (select coalesce(w.b0, t.x, $2) x0, coalesce(w.b1, t.x, $2) x1, coalesce(w.b2, t.x, $2) x2 from (select 1) o left join (select * from words where term = $1[%1$s] and range_no = r.no) w on true left join lateral (select binary_quantize(held::vector)::bit varying x from heavy where w.df < 1000 and term = $1[%1$s] and range_no = r.no offset 0) t on true offset 0) h%2$s' end, u.w, u.o), ', ' order by u.o) from unnest(v_in) with ordinality u(w, o));
  if not p_everything then v_from := v_from || ', lateral (select width_bucket(r.no, $4) o offset 0) o, lateral (select coalesce(counts_here(r.no, case when $7[o.o] < 16000 then $8[$5[o.o]:$6[o.o]] end, case when $7[o.o] < 16000 then $9[$5[o.o]:$6[o.o]] end), ~$2) bits offset 0) d'; v_live := ' & d.bits';
  elsif v_any_dead then v_from := v_from || ', lateral (select coalesce((select ~bits from gone where range_no = r.no), ~$2) bits offset 0) d'; v_live := ' & d.bits'; end if;
  loop
    v_to := least(v_next + v_size - 1, (select count(*) from unnest(v_bounds) u(x) where u.x >= v_theta));
    exit when v_next > v_to;
    v_batch := v_order[v_next:v_to]; v_next := v_to + 1; v_seeded := v_theta = 0; s := null; e_out := s_o;
    if not v_seeded and v_made_for <> v_theta then
      -- The expression is written when it can be short, and kept while the k-th score stands.
      v_made := null; v_made_for := v_theta;
      if (select sum(ln(case when w_dense[u.w] then 8 else 2 end)) from unnest(v_in) u(w)) < ln(4097) then
        v_made := reaching(v_names, v_caps, 1, v_theta - v_words);
        exit when v_made is null;
        if length(v_made) - length(translate(v_made, '&|', '')) > 45 * cardinality(v_in) then v_made := null; end if;
      end if;
    end if;
    for v_pass in 1..2 loop
      if v_pass = 2 and not v_seeded then exit; end if;
      if v_seeded or v_made is null then
        -- The sums of these ranges, for the chunks of the greatest sums while there is no k-th score, and where an expression would be long.
        if s is null then
          p0 := '{}'; p1 := '{}'; p2 := '{}';
          for i in 1..cardinality(v_in) loop select p0 || z.b0, p1 || z.b1, p2 || z.b2 into p0, p1, p2 from planes_whole(p_terms[v_in[i]], v_batch) z; end loop;
          s := sums(p0, p1, p2, v_caps, v_unit); v_counts := null;
          if not p_everything or v_any_dead then
            v_counts := (select bits_joined(coalesce(case when p_everything then (select ~bits from gone where range_no = r.no) else counts_here(r.no, case when r_n[o.o] < 16000 then i_f[r_a[o.o]:r_b[o.o]] end, case when r_n[o.o] < 16000 then i_n[r_a[o.o]:r_b[o.o]] end) end, ~c_none)) from unnest(v_batch) r(no), lateral (select width_bucket(r.no, r_no) o offset 0) o);
          end if;
        end if;
        v_least := case when v_theta = 0 and v_pass = 1 then greatest(reached_by(s, p_k, v_counts), 1) else greatest(ceil((v_theta - v_words) / v_unit), 1) end;
        e_p := places(at_least(s, v_least, v_counts));
        e_c := array(select v_batch[(u.p - 1) / 16000 + 1] * 16000 + (u.p - 1) % 16000 + 1 from unnest(e_p) u(p) order by 1);
      else
        execute 'select array_agg(z.c order by z.c) from (select r.no * 16000 + j.j + u.p c from unnest($3) r(no), ' || v_from || ', lateral (select (' || v_made || ')' || v_live || ' x offset 0) m, generate_series(0, 15999, 1024) j(j), lateral (select substring(m.x from j.j + 1 for 1024) x offset 0) t,
          lateral (select sum(octet_length(e) + 1) over (rows unbounded preceding)::int p from string_to_table(t.x::text, ''1'') e) u where bit_count(m.x) > 0 and bit_count(t.x) > 0 and u.p <= length(t.x)) z' into e_c using p_terms, c_none, v_batch, r_no, r_a, r_b, r_n, i_f, i_n;
      end if;
      if cardinality(e_out) > 0 and e_c is not null then e_c := array(select u.c from unnest(e_c) u(c) where e_out[width_bucket(u.c, e_out)] is distinct from u.c order by 1); end if;
      if cardinality(e_c) > 0 then
        select z.o_i, z.o_s into e_i, e_s from exact(p_terms, w_look, true, v_idfs, v_avg, e_c, e_c, 0, null, null, null) z;
        select z.o_chunks, z.o_scores into v_chunks, v_best from best(v_chunks, v_best, array(select e_c[u.i] from unnest(e_i) with ordinality u(i, o) order by u.o), e_s, p_k, v_theta) z;
        if cardinality(v_best) = p_k then v_theta := v_best[p_k]; end if;
        if v_seeded then e_out := array(select u.c from unnest(e_out || e_c) u(c) order by 1); end if;
      end if;
      exit when v_seeded and v_least = 1;
    end loop;
    v_size := least(v_size * 2, case when v_made is null then 64 else 512 end);
  end loop;
  return query select u.c, u.s from unnest(v_chunks, v_best) u(c, s) order by u.s desc, u.c;
end $f$;

-- The best k chunks of what a caller reads, best first, ties to the lower number.
-- p_lo and p_hi are the caller's readable path ranges, half open; they may touch, overlap or nest. No range reads nothing.
-- Reading everything is asked for by name, so a list lost on the way in is refused and never read as everything.
-- With p_corpus the statistics are those of the whole live index, and without it those of exactly what the caller reads.
create or replace function search_words(p_terms text[], p_k int, p_lo text[], p_hi text[], p_everything boolean, p_corpus boolean, out chunk int, out score bigint) returns setof record language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set enable_hashagg = off set plan_cache_mode = force_generic_plan set work_mem = '16MB' as $f$
#variable_conflict use_variable
declare
  c_hold constant bigint := 64000000;                            -- the most bits of one plane, all words together, that are held at once
  c_near constant bigint := 2500000;                             -- a caller of more than this who reads most of the ranges they stand in is served range by range, which leaves ranges unread
  v_f int[]; v_t int[]; v_n bigint; v_total bigint; v_dfs bigint[]; v_hold boolean := false;
  i_g int[]; i_f int[]; i_n int[]; i_s int[];                    -- the readable pieces: first number, its position in its range, length, places before
  r_no int[]; r_a int[]; r_b int[]; r_n int[]; r_s int[];        -- the ranges they stand in: number, slice of the pieces, length, places before
  g_a int[]; g_b int[]; h_w int[]; h_no int[]; h_df int[]; h_top real[]; -- runs of ranges to look a word up by, and the rows found: word, range, postings, greatest number
begin
  if p_terms is null or p_k is null or p_k < 1 or (not p_everything and (p_lo is null or p_hi is null or cardinality(p_lo) <> cardinality(p_hi))) then
    raise exception 'a word search needs words, a count of one or more, and the path ranges the caller reads' using errcode = 'invalid_parameter_value';
  end if;
  -- 1. The readable pieces and their ranges, in number order.
  if p_everything then
    select array_agg(first_range order by first_range), array_agg(last_range order by first_range) into g_a, g_b from segments;
  else
    select z.o_f, z.o_t, z.o_words into v_f, v_t, v_total from reach(p_lo, p_hi) z;
    if v_f is null then return; end if;
    select array_agg(z.f), array_agg((z.f - 1) % 16000 + 1), array_agg(z.n), array_agg(z.s) into i_g, i_f, i_n, i_s from (
      select y.f, y.t - y.f + 1 n, (sum(y.t - y.f + 1) over (order by y.f rows unbounded preceding) - (y.t - y.f + 1))::int s from (
        select u.f, u.t from unnest(v_f, v_t) u(f, t) where (u.f - 1) / 16000 = (u.t - 1) / 16000
        union all select greatest(u.f, g.r * 16000 + 1), least(u.t, g.r * 16000 + 16000) from unnest(v_f, v_t) u(f, t), generate_series((u.f - 1) / 16000, (u.t - 1) / 16000) g(r) where (u.f - 1) / 16000 <> (u.t - 1) / 16000) y order by 1) z;
    select array_agg(z.no), array_agg(z.a), array_agg(z.b), array_agg(z.n), array_agg(z.s) into r_no, r_a, r_b, r_n, r_s
      from (select (u.g - 1) / 16000 no, min(u.o)::int a, max(u.o)::int b, sum(u.n)::int n, min(u.s) s from unnest(i_g, i_n, i_s) with ordinality u(g, n, s, o) group by 1 order by 1) z;
    v_n := i_s[cardinality(i_s)] + i_n[cardinality(i_n)]; v_hold := v_n * cardinality(p_terms) <= c_hold and (v_n <= c_near or v_n < 8000 * cardinality(r_no)::bigint);
    -- A word's rows stand together, so ranges fewer than 64 apart are looked up in one run.
    select array_agg(z.a), array_agg(z.b) into g_a, g_b from (select min(o.no) a, max(o.no) b from (select u.no, count(*) filter (where u.no > u.before + 64) over (order by u.no) run from (select n.no, lag(n.no) over (order by n.no) before from unnest(r_no) n(no)) u) o group by o.run) z;
  end if;
  -- 2. The rows the words have.
  select array_agg(z.w), array_agg(z.no), array_agg(z.df), array_agg(z.top) into h_w, h_no, h_df, h_top from (
    select n.o::int w, h.range_no no, h.df, h.top from unnest(p_terms) with ordinality n(term, o), unnest(g_a, g_b) g(a, b),
      lateral (select range_no, df, top from words where term = n.term and range_no between g.a and g.b offset 0) h) z where p_everything or r_no[width_bucket(z.no, r_no)] = z.no;
  -- 3. The statistics. Those of the whole index stand ready, and they are those of a caller of everything too.
  if p_corpus or p_everything then
    select z.chunks, z.words into v_n, v_total from corpus_statistics z;
    v_dfs := array(select coalesce(z.df, 0) from unnest(p_terms) with ordinality n(term, o) left join corpus_words z on z.term = n.term order by n.o);
  else
    -- The dead of each piece, numbers and words, by two searches of the range's list.
    select v_n - coalesce(sum(d.b - d.a), 0), v_total - coalesce(sum(coalesce(h.lost[d.b], 0) - coalesce(h.lost[d.a], 0)), 0) into v_n, v_total from unnest(r_no, r_a, r_b) r(no, a, b), lateral (select pos, lost from gone where range_no = r.no offset 0) h,
      generate_series(r.a, r.b) i(i), lateral (select width_bucket((i_f[i.i] - 1)::int2, h.pos) a, width_bucket((i_f[i.i] + i_n[i.i] - 1)::int2, h.pos) b offset 0) d;
  end if;
  if v_n is null or v_n = 0 then return; end if;
  if v_hold then return query select * from rank_held(p_terms, p_k, i_g, i_f, i_n, i_s, r_no, r_a, r_b, r_n, r_s, h_w, h_no, h_df, h_top, v_n, v_total, v_dfs);
  else return query select * from rank_by_range(p_terms, p_k, p_everything, i_g, i_f, i_n, r_no, r_a, r_b, r_n, h_w, h_no, h_df, h_top, v_n, v_total, v_dfs); end if;
end $f$;
