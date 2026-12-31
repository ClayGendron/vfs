insert into lens select g.range_no * 16 + (u.o - 1) / 1000, string_agg(int2send((case when u.dl > 32767 then u.dl - 65536 else u.dl end)::int2), ''::bytea order by u.o)
  from (select range_no, dls::vector::real[] d from ranges offset 0) g, unnest(g.d) with ordinality u(dl, o) group by 1;
;;
insert into gone select range_no, binary_quantize(held::vector), array(select (sum(split_part(e, ':', 2)::int - 1) over (order by split_part(e, ':', 1)::int))::int
  from string_to_table(trim('{' from split_part(held::text, '}', 1)), ',') e order by split_part(e, ':', 1)::int) from dead where n > 0;
;;
create temp table sampled as
  select h.term, x.b::int >> 12 b from (select term, range_no, held, row_number() over (partition by term order by range_no) % greatest(1, count(*) over (partition by term) / 32) pick from heavy) h, lateral (select split_part(e, ':', 2)::float8::int b from string_to_table(trim('{' from split_part(h.held::text, '}', 1)), ',') e) x where h.pick = 0;
;;
insert into levels select term, percentile_disc(array[0.0, 0.40, 0.60, 0.75, 0.86, 0.93, 0.98]) within group (order by b), array[0,0,0,0,0,0,0], (select avg(df) from heavy h where h.term = s.term) < 512 from sampled s group by term;
;;
drop table sampled;
;;
insert into marks (term, range_no, c2, c1, c0, tfs, far, ranks)
  select h.term, h.range_no, l[4], (l[2] & ~l[4]) | l[6], (l[1] & ~l[2]) | (l[3] & ~l[4]) | (l[5] & ~l[6]) | l[7], t.tfs, t.far, array(select bit_count(substring(l[1] from 1 for g * 1000))::smallint from generate_series(0, 15) g order by g)
  from (select h.term, h.range_no, h.held, array(select binary_quantize(h.held::vector - array_fill((case when o = 1 then 0 else e * 4096 - 1 end)::real, array[16000])::vector)::varbit from unnest(v.edges) with ordinality u(e, o) order by o) l from heavy h join levels v using (term) where not v.thin offset 0) h,
    lateral (select decode(string_agg(lpad(to_hex(least(tf, 255)), 2, '0'), '' order by p), 'hex') tfs, array_agg(p order by p) filter (where tf >= 255) || array_agg(tf order by p) filter (where tf >= 255) far
      from (select split_part(e, ':', 1)::int p, split_part(e, ':', 2)::float8::int & 4095 tf from string_to_table(trim('{' from split_part(h.held::text, '}', 1)), ',') e) x) t;
;;
insert into thin (term, range_no, c2, c1, c0, tfs, far)
  select h.term, h.range_no, l[4], (l[2] & ~l[4]) | l[6], (l[1] & ~l[2]) | (l[3] & ~l[4]) | (l[5] & ~l[6]) | l[7], t.tfs, t.far
  from (select h.term, h.range_no, h.held, array(select binary_quantize(h.held::vector - array_fill((case when o = 1 then 0 else e * 4096 - 1 end)::real, array[16000])::vector)::varbit from unnest(v.edges) with ordinality u(e, o) order by o) l from heavy h join levels v using (term) where v.thin offset 0) h,
    lateral (select decode(string_agg(lpad(to_hex(least(tf, 255)), 2, '0'), '' order by p), 'hex') tfs, array_agg(p order by p) filter (where tf >= 255) || array_agg(tf order by p) filter (where tf >= 255) far
      from (select split_part(e, ':', 1)::int p, split_part(e, ':', 2)::float8::int & 4095 tf from string_to_table(trim('{' from split_part(h.held::text, '}', 1)), ',') e) x) t;
;;
insert into heads select h.term, h.range_no, h.df, h.top::int >> 12, t.best from heavy h, lateral (
    select array_agg((x.b::bigint << 42) | (x.tf::bigint << 30) | (x.dl::bigint << 14) | x.p order by x.b desc, x.p) best from (
      select p, b, tf, get_byte(l.dls, (p - 1) % 1000 * 2) * 256 + get_byte(l.dls, (p - 1) % 1000 * 2 + 1) dl from (
        select split_part(e, ':', 1)::int p, split_part(e, ':', 2)::float8::int >> 12 b, split_part(e, ':', 2)::float8::int & 4095 tf
          from string_to_table(trim('{' from split_part(h.held::text, '}', 1)), ',') e order by 2 desc, 1 limit least(8, 2 + h.df / 8)) y join lens l on l.piece = h.range_no * 16 + (p - 1) / 1000) x) t;
;;
update levels v set counts = c.counts from (select term, array[sum(bit_count(~c2 & ~c1 & c0)), sum(bit_count(~c2 & c1 & ~c0)), sum(bit_count(~c2 & c1 & c0)), sum(bit_count(c2 & ~c1 & ~c0)), sum(bit_count(c2 & ~c1 & c0)), sum(bit_count(c2 & c1 & ~c0)), sum(bit_count(c2 & c1 & c0))] counts from (select term, c2, c1, c0 from marks union all select term, c2, c1, c0 from thin) m group by term) c where c.term = v.term;
;;
vacuum (full, analyze) levels
;;
vacuum analyze marks
;;
vacuum analyze thin
;;
vacuum analyze heads
;;
vacuum analyze lens
;;
vacuum analyze gone
