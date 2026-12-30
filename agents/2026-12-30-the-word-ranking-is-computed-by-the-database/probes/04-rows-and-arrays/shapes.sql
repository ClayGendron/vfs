-- The shapes that meet one posting at a time, each with the same integer weights as rank_ranges.

-- Arrays, one range of chunk numbers at a time: the hash table holds one range, and the best k are kept between.
create or replace function rank_arrays(p_terms int[], p_idfs float8[], p_avg float8, p_k int, out chunk int, out score bigint) returns setof record
language plpgsql stable set jit = off set enable_seqscan = off as $f$
declare v_chunks int[] := '{}'; v_best bigint[] := '{}'; v_got int[]; v_s bigint[]; v_theta bigint := 0; r int; v_last int; v_width constant int := 160000;
begin
  select (max(last) - 1) / v_width into v_last from arrays where term_id = any(p_terms);
  for r in 0..v_last loop
    select array_agg(c), array_agg(s) into v_got, v_s from (
      select u.c, sum(trunc(q.idf * u.tf * 2.2::float8 / (u.tf + 1.2::float8 * (1.0::float8 - 0.75 + 0.75::float8 * u.dl / p_avg)) * 4294967296 + 0.5)::bigint)::bigint s
      from unnest(p_terms, p_idfs) q(term_id, idf) join arrays a on a.term_id = q.term_id and a.first <= (r + 1) * v_width and a.last > r * v_width,
        unnest(a.chunks, a.tfs, a.dls) u(c, tf, dl)
      where u.c > r * v_width and u.c <= (r + 1) * v_width group by u.c) x where s >= v_theta;
    continue when v_got is null;
    select array_agg(c), array_agg(s) into v_chunks, v_best from (select * from unnest(v_chunks || v_got, v_best || v_s) u(c, s) order by s desc, c limit p_k) q;
    if cardinality(v_best) >= p_k then v_theta := v_best[p_k]; end if;
  end loop;
  return query select * from unnest(v_chunks, v_best) u(c, s) order by s desc, c;
end $f$;

-- Today's blocks, decoded by PL/pgSQL alone: what one posting costs. Answers how many it decoded and a checksum.
create or replace function decode_blocks(p_term text, p_blocks int, out postings bigint, out checksum numeric)
language plpgsql stable set jit = off as $f$
declare b record; i int; j int; k int; v bigint; s int; x int; id bigint; n int; tf int; dl int;
begin
  postings := 0; checksum := 0;
  for b in select doc_ids, tfs, dls, doc_count from blocks where epoch = 1 and term = p_term and block_no < p_blocks order by block_no loop
    i := 0; j := 0; k := 0; id := 0;
    loop x := get_byte(b.doc_ids, i); i := i + 1; exit when x < 128; end loop;      -- the count prefix
    for n in 1..b.doc_count loop
      v := 0; s := 0;
      loop x := get_byte(b.doc_ids, i); i := i + 1; v := v | ((x & 127)::bigint << s); exit when x < 128; s := s + 7; end loop;
      id := id + v;
      tf := 0; s := 0;
      loop x := get_byte(b.tfs, j); j := j + 1; tf := tf | ((x & 127) << s); exit when x < 128; s := s + 7; end loop;
      dl := 0; s := 0;
      loop x := get_byte(b.dls, k); k := k + 1; dl := dl | ((x & 127) << s); exit when x < 128; s := s + 7; end loop;
      checksum := checksum + id * tf + dl; postings := postings + 1;
    end loop;
  end loop;
end $f$;
