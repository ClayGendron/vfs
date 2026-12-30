-- The whole design's tables over a made corpus: ten chunks a file, ten files a folder, in path order.
-- `made` is the schema the corpus maker's files were loaded into.
insert into ranges select range_no, n, total_dl, dls::halfvec(16000) from made.ranges;
insert into segments select 0, 0, max(range_no) from made.ranges;
create temp table named (term_id int, term text);
insert into named values (1, 'common_a'), (2, 'common_b'), (3, 'common_c'), (4, 'mid'), (5, 'scarce'), (6, 'rare'), (7, 'fixed');
insert into heavy select term, range_no, h.df, top, held from made.heavy h join named using (term_id) join made.df d using (term) where d.df > 8 * (select count(*) from made.ranges) order by 1, 2;
insert into light select term, 0, sum(h.df), array_agg(range_no * 16000 + (split_part(e, ':', 1))::int order by range_no, (split_part(e, ':', 1))::int), array_agg((split_part(e, ':', 2))::float8::int order by range_no, (split_part(e, ':', 1))::int)
  from (select term, range_no, 0 df, string_to_table(trim('{' from split_part(held::text, '}', 1)), ',') e from made.heavy join named using (term_id) join made.df d using (term) where d.df <= 8 * (select count(*) from made.ranges)) h group by term;
update light set df = cardinality(chunks);
insert into files select true, '/d' || lpad((f / 10)::text, 7, '0') || '/f' || f % 10, f * 10 + 1, f * 10 + 10, sum(words) over (order by f) - words, words
  from (select range_no * 1600 + (o - 1) / 10 f, sum(dl)::int words from (select range_no, n, dls::vector::real[] d from ranges offset 0) r, unnest(d) with ordinality u(dl, o) where o <= n group by 1) x;
