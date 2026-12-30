-- A share of the files written again since the last rebuild. Their base numbers are dead, ten a file, spread over the
-- whole corpus; what the passes posted is a copy of existing ranges, each pass starting a segment of its own.
--   set probe.files, probe.passes and probe.ranges_a_pass before running it. A second run replaces the dead numbers of the first.
create temp table gone as select distinct (f * 10)::int first from (select floor(random() * (select sum(n) / 10 from ranges where range_no <= (select last_range from segments where segment = 0)))::int f from generate_series(1, current_setting('probe.files')::int)) x;
truncate dead;
insert into dead select range_no, count(*), sum(dl), ('{' || string_agg((o + 1) || ':' || (dl + 1)::int, ',' order by o) || '}/16000')::sparsevec from (
    select g.first / 16000 range_no, g.first % 16000 + i - 1 o, l.dl from gone g join ranges r on r.range_no = g.first / 16000, unnest(subvector(r.dls::vector, g.first % 16000 + 1, 10)::real[]) with ordinality l(dl, i)) x group by range_no;
create temp table copied as select r.range_no as source, (select max(last_range) from segments) + row_number() over (order by r.range_no) as range_no from (select range_no from ranges order by random() limit current_setting('probe.passes')::int * current_setting('probe.ranges_a_pass')::int) r;
insert into ranges select c.range_no, n, total_dl, dls from copied c join ranges r on r.range_no = c.source;
insert into heavy select term, c.range_no, df, top, held from copied c join heavy h on h.range_no = c.source;
insert into files select false, path, first_chunk + (c.range_no - c.source) * 16000, last_chunk + (c.range_no - c.source) * 16000, words_before, words from copied c join files f on f.base and f.path >= '/d' || lpad((c.source * 160)::text, 7, '0') and f.path < '/d' || lpad((c.source * 160 + 160)::text, 7, '0');
insert into segments select (select max(segment) from segments) + 1 + (range_no - (select min(range_no) from copied)) / current_setting('probe.ranges_a_pass')::int, min(range_no), max(range_no) from copied group by (range_no - (select min(range_no) from copied)) / current_setting('probe.ranges_a_pass')::int;
drop table gone, copied;
