-- The word ranking over ranges of 16,000 chunk numbers, for one search, inside the server.
--
-- A word's postings in one range are one sparsevec: position in the range, and 4096*U + tf, where U/4095 bounds
-- tf/(tf+norm) from above under a declared length. Nothing stored knows an idf, a mean length or a caller.
--   1. Each range gets a bound: the sum over the words of scale * the greatest stored number. Ranges are met by
--      falling bound, and the walk ends at the first one that cannot reach the k-th score.
--   2. In a range, pgvector adds the words' numbers in C and binary_quantize marks the chunks that may reach it.
--   3. Unreadable and dead chunk numbers are cleared from the marks before they are counted.
--   4. Each chunk still marked is scored from its tf and length in float8 and rounded to an integer a word, so the
--      sum has no order. Ties go to the lower chunk number.
-- p_from/p_to are the caller's readable chunk numbers as closed intervals, sorted and disjoint; null reads all.

-- One caller's readable numbers of one range, from intervals already cut to it.
create or replace function readable_bits(p_from int[], p_to int[]) returns bit varying language sql immutable as $$
  select bit_or(((~(0::bit(16000)))::bit varying >> (f - 1)) & ~((~(0::bit(16000)))::bit varying >> t)) from unnest(p_from, p_to) u(f, t) $$;

create or replace function rank_ranges(
  p_terms int[], p_idfs float8[], p_avg float8, p_k int, p_from int[] default null, p_to int[] default null,
  out chunk int, out score bigint) returns setof record
language plpgsql stable
set jit = off set enable_seqscan = off set plan_cache_mode = force_generic_plan
as $f$
declare
  c_width constant int := 16000;
  c_unit constant float8 := 4294967296;         -- one is 2^32 in a score
  c_pivot constant float8 := 256;               -- the length the stored bounds are taken under
  v_scales float8[]; v_scale_vectors vector[]; v_cut vector; v_theta float8 := 0; v_theta_int bigint := 0;
  v_dense vector[]; v_held sparsevec; v_sum vector; v_dls vector; v_dead sparsevec; v_marks bit varying; v_all int; v_hits int;
  v_offs int[]; v_got int[]; v_scores bigint[]; v_chunks int[] := '{}'; v_best bigint[] := '{}';
  v_ranges int := 0; v_ranges_hit int := 0; v_scored bigint := 0; v_held_ranges int := 0; r record; i int; v_pos int;
begin
  v_scales := array(select idf * 2.2 * greatest(1.0, p_avg / c_pivot) / (4095.0 * 4096.0) * c_unit * (1 + 1e-6) from unnest(p_idfs) with ordinality u(idf, o) order by o);
  v_scale_vectors := array(select array_fill((s / c_unit)::real, array[c_width])::vector from unnest(v_scales) with ordinality u(s, o) order by o);
  v_cut := array_fill(0::real, array[c_width])::vector;
  for r in
    with words as (select term_id, scale, pos from unnest(p_terms, v_scales) with ordinality u(term_id, scale, pos)),
    spans as (                                   -- the caller's intervals, cut to the ranges they touch
      select g range_no, array_agg(greatest(f, g * c_width + 1) - g * c_width) f, array_agg(least(t, (g + 1) * c_width) - g * c_width) t
      from unnest(p_from, p_to) u(f, t), generate_series((f - 1) / c_width, (t - 1) / c_width) g group by g),
    held as (select h.range_no, sum(w.scale * h.top) bound, array_agg(w.pos::int order by w.pos) words
      from words w join heavy h on h.term_id = w.term_id group by h.range_no)
    select held.*, spans.f, spans.t from held left join spans using (range_no)
    where p_from is null or spans.range_no is not null
    order by bound desc, range_no
  loop
    exit when r.bound < v_theta;
    v_ranges := v_ranges + 1;
    v_sum := null;
    foreach v_pos in array r.words loop
      select held into v_held from heavy where term_id = p_terms[v_pos] and range_no = r.range_no;
      v_dense[v_pos] := v_held::vector;
      v_sum := case when v_sum is null then v_dense[v_pos] * v_scale_vectors[v_pos] else v_sum + v_dense[v_pos] * v_scale_vectors[v_pos] end;
    end loop;
    v_marks := binary_quantize(v_sum - v_cut);
    if r.f is not null and not (r.f[1] = 1 and r.t[1] = c_width) then v_marks := v_marks & readable_bits(r.f, r.t); end if;
    v_hits := bit_count(v_marks);
    continue when v_hits = 0;
    v_ranges_hit := v_ranges_hit + 1;
    select dls into v_dls from ranges where range_no = r.range_no;
    if v_theta = 0 and v_hits > p_k then
      -- No k-th score yet: take the k greatest bounds of this range alone, score them, and look again.
      select array_agg(o) into v_offs from (select o from unnest(v_sum::real[]) with ordinality u(e, o) where get_bit(v_marks, o::int - 1) = 1 order by e desc, o limit p_k) q;
      select min(s) into v_theta_int from exact_scores(v_dense, r.words, p_idfs, p_avg, v_dls, v_offs) x(o, s);
      v_scored := v_scored + p_k;
      v_theta := v_theta_int;
      v_cut := array_fill((v_theta / c_unit * (1 - 1e-6))::real, array[c_width])::vector;
      v_marks := v_marks & binary_quantize(v_sum - v_cut);
    end if;
    select array_agg(p) into v_offs from (select sum(length(e) + 1) over (rows unbounded preceding)::int p from unnest(string_to_array(v_marks::text, '1')) e) q where p <= c_width;
    select array_agg(x.o), array_agg(x.s) into v_got, v_scores from exact_scores(v_dense, r.words, p_idfs, p_avg, v_dls, v_offs) x(o, s) where x.s >= v_theta_int;
    v_scored := v_scored + cardinality(v_offs);
    continue when v_got is null;
    v_chunks := v_chunks || array(select r.range_no * c_width + o from unnest(v_got) with ordinality u(o, n) order by n);
    v_best := v_best || v_scores;
    if cardinality(v_best) >= 2 * p_k or (v_theta = 0 and cardinality(v_best) >= p_k) then
      select array_agg(c), array_agg(s), min(s) into v_chunks, v_best, v_theta_int
        from (select c, s from unnest(v_chunks, v_best) u(c, s) order by s desc, c limit p_k) q;
      if v_theta_int > v_theta then
        v_theta := v_theta_int;
        v_cut := array_fill((v_theta / c_unit * (1 - 1e-6))::real, array[c_width])::vector;
      end if;
    end if;
  end loop;
  perform set_config('probe.counts', json_build_object('ranges', v_ranges, 'ranges_with_marks', v_ranges_hit, 'chunks_scored', v_scored)::text, false);
  return query select c, s from unnest(v_chunks, v_best) u(c, s) order by s desc, c limit p_k;
end $f$;

-- The exact score of the chunks at p_offs of one range: one integer a word, summed.
create or replace function exact_scores(p_dense vector[], p_words int[], p_idfs float8[], p_avg float8, p_dls vector, p_offs int[],
  out o int, out s bigint) returns setof record language plpgsql stable set jit = off as $f$
declare v_dls real[]; w int; v real[]; v_n int := cardinality(p_offs); v_sums bigint[]; v_norms float8[];
begin
  if v_n > 60 then
    v_dls := p_dls::real[];
    v_norms := array(select 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * v_dls[x] / p_avg) from unnest(p_offs) with ordinality u(x, n) order by n);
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
