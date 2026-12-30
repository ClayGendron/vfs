-- What one operation over a packed range of 16,000 chunk numbers costs inside Postgres, in microseconds,
-- beside the same work done a row at a time. Clocks only: the counts are in the other probes.
\set QUIET on
\pset format unaligned
\pset tuples_only on
set jit = off;
set client_min_messages = notice;
create temp table k(name text, us numeric);
create or replace function pg_temp.t(label text, reps int, setup text, body text) returns void language plpgsql as $f$
declare t0 timestamptz; best float8 := 1e9; us float8;
begin
  for i in 1..5 loop
    execute format('create or replace function pg_temp.run(n int) returns float8 language plpgsql as $r$ declare a vector; b vector; c vector; s sparsevec; s2 sparsevec; h halfvec; x bit varying; y bit varying; z bit varying; r real[]; ia int[]; ib int[]; tx text; n1 bigint; f float8; t0 timestamptz; begin %s t0 := clock_timestamp(); for i in 1..n loop %s end loop; return extract(epoch from clock_timestamp()-t0)*1e6/n; end $r$', setup, body);
    execute 'select pg_temp.run($1)' into us using reps;
    best := least(best, us);
  end loop;
  insert into k values (label, round(best::numeric, 1));
end $f$;
create temp table one as
  select array_agg(case when random() < 0.1 then 1 + (random()*5)::int else 0 end order by g)::real[] v,
         array_agg((100 + random()*300)::int order by g)::real[] d
  from generate_series(1,16000) g;
\set S 'select v::vector, d::vector, v::sparsevec, v::vector::halfvec into a, b, s, h from one; x := binary_quantize(a); y := binary_quantize(b); c := a;'
select pg_temp.t('empty loop, one assignment', 20000, :'S', 'n1 := i;');
select pg_temp.t('sparsevec to vector (1,600 of 16,000 set)', 3000, :'S', 'c := s::vector;');
select pg_temp.t('vector + vector', 3000, :'S', 'c := a + b;');
select pg_temp.t('vector * vector', 3000, :'S', 'c := a * b;');
select pg_temp.t('sparse to dense, times, plus: one word of one range', 3000, :'S', 'c := c + s::vector * b;');
select pg_temp.t('binary_quantize(vector - vector)', 3000, :'S', 'z := binary_quantize(a - b);');
select pg_temp.t('bit and', 5000, :'S', 'z := x & y;');
select pg_temp.t('bit_count', 5000, :'S', 'n1 := bit_count(x);');
select pg_temp.t('inner_product(vector, vector)', 5000, :'S', 'f := inner_product(a, b);');
select pg_temp.t('vector to real[]', 1000, :'S', 'r := a::real[];');
select pg_temp.t('unnest(vector::real[]) filtered: 16,000 rows', 100, :'S', 'select count(*) into n1 from unnest(a::real[]) with ordinality u(e,o) where e > 5.5;');
select pg_temp.t('subvector(vector, i, 1)', 5000, :'S', 'c := subvector(a, 77, 1);');
select pg_temp.t('position of set bits by string_to_array, 1,600 set', 500, :'S', 'select count(*) into n1 from (select sum(length(e)+1) over (rows unbounded preceding) p from unnest(string_to_array(x::text, ''1'')) e) q;');
select pg_temp.t('position of set bits by string_to_array, 1 set', 1000, :'S' || ' x := (repeat(''0'',9000)||''1''||repeat(''0'',6999))::bit varying;', 'select count(*) into n1 from (select sum(length(e)+1) over (rows unbounded preceding) p from unnest(string_to_array(x::text, ''1'')) e) q;');
select pg_temp.t('unnest of two int[] of 1,600, summed: rows', 300, :'S' || ' select array_agg(g), array_agg(g) into ia, ib from generate_series(1,1600) g;', 'select sum(u.p+u.q) into n1 from unnest(ia, ib) u(p,q);');
select rpad(name, 60), us from k;
