-- What an index pass would keep for the whole live index: its chunks, its words, and how many live chunks hold each word.
-- Every design is given these two tables, so counting the whole corpus costs a search one row and one row a word.
drop table if exists corpus_statistics, corpus_words;
create unlogged table corpus_statistics as select (select sum(n) from ranges)::bigint - coalesce(sum(n), 0)::bigint chunks, (select sum(total_dl) from ranges)::bigint - coalesce(sum(total_dl), 0)::bigint words from dead;
create unlogged table corpus_words (term varchar(64) collate "C" primary key, df bigint not null);
insert into corpus_words select term, sum(df) from (
    select h.term, h.df - coalesce(bit_count(binary_quantize(h.held::vector) & binary_quantize(d.held::vector)), 0) df from heavy h left join dead d using (range_no)
    union all select l.term, l.df from light l
    union all select l.term, -count(*) from light l cross join unnest(l.chunks) c join (select range_no, binary_quantize(held::vector) gone from dead offset 0) d on d.range_no = (c - 1) / 16000 where get_bit(d.gone, (c - 1) % 16000) = 1 group by l.term) x group by term;
vacuum analyze corpus_statistics; vacuum analyze corpus_words;
