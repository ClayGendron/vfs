-- The caller's readable numbers as closed intervals in number order, none under two grants twice, with the words the files under them hold, dead ones counted.
-- A grant on a folder is one seek whatever the passes, a grant on one file is one seek in the base and one in the passes, and any other path range is two and one.
create or replace function reach(p_lo text[], p_hi text[], out o_f int[], out o_t int[], out o_words bigint) language plpgsql stable
set jit = off set enable_seqscan = off set enable_bitmapscan = off set enable_memoize = off set plan_cache_mode = force_generic_plan as $f$
declare v_a bigint[]; v_b bigint[]; v_passes constant boolean := exists (select from later);
begin
  with g as materialized (select u.lo collate "C" lo, u.hi collate "C" hi, case when u.hi = u.lo || chr(1) then 'one file' when right(u.lo, 1) = '/' and u.hi = left(u.lo, -1) || '0' then 'folder' else 'other' end kind from unnest(p_lo, p_hi) u(lo, hi))
  select array_agg(p.f), array_agg(p.t), array_agg(p.a), array_agg(p.b), sum(p.b - p.a) into o_f, o_t, v_a, v_b, o_words from (
    select x.first_chunk f, x.last_chunk t, x.words_before a, x.words_before + x.words b from g, lateral (select * from folders where path = g.lo offset 0) x where g.kind = 'folder'
    union all
    select x.first_chunk, x.last_chunk, x.words_before, x.words_before + x.words from g, lateral (select * from files where base and path = g.lo offset 0) x where g.kind = 'one file'
    union all
    select x.first_chunk, y.last_chunk, x.words_before, y.words_before + y.words from g,
      lateral (select e.first_chunk, e.words_before from files e where e.base and e.path >= g.lo and e.path < g.hi order by e.path, e.first_chunk limit 1) x,
      lateral (select e.last_chunk, e.words_before, e.words from files e where e.base and e.path >= g.lo and e.path < g.hi order by e.path desc, e.first_chunk desc limit 1) y where g.kind = 'other'
    union all
    select x.first_chunk, x.last_chunk, x.words_before, x.words_before + x.words from g, lateral (select * from later where path = g.lo offset 0) x where g.kind = 'one file' and v_passes
    union all
    select x.first_chunk, x.last_chunk, x.words_before, x.words_before + x.words from g, lateral (select * from later where path >= g.lo and path < g.hi offset 0) x where g.kind = 'other' and v_passes
    order by 1, 2) p;
  -- Grants that nest or overlap give intervals that do. The words before a number only grow with it, so a joined run holds its greatest less its least.
  if exists (select from unnest(o_f[2:], o_t) u(f, t) where u.f <= u.t) then
    select array_agg(p.f), array_agg(p.t), sum(p.b - p.a) into o_f, o_t, o_words from (
      select min(y.f) f, max(y.t) t, min(y.a) a, max(y.b) b from (
        select x.*, count(*) filter (where x.f > x.reached) over (order by x.o) run from (
          select u.*, max(u.t) over (order by u.o rows between unbounded preceding and 1 preceding) reached from unnest(o_f, o_t, v_a, v_b) with ordinality u(f, t, a, b, o)) x) y
      group by y.run order by 1) p;
  end if;
end $f$;
