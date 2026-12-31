-- Writes the test that finds the chunks whose words could together reach `p_need`, out of ANDs and ORs of whole bit strings.
-- p_ups[i][v] is the most that word i can add at level v, and p_shares[i][v] the share of chunks that stand there.
-- p_cuts are the levels told apart: a level between two cuts counts as the best of its group, so fewer cuts give fewer
-- operations and more chunks let through. The answer is a chain of lateral subqueries over the columns w.c12, w.c11, w.c10,
-- w.c22 ... (the word, then the string), the last of which gives `found`; how many operations it takes; and the share of chunks it is expected to find.
-- A chunk whose sum reaches the need is always found: every step rounds what is still needed down, never up.
create or replace function finer_filter(p_ups float8[], p_shares float8[], p_need float8, p_cuts int[], out chain text, out ops int, out share float8)
language plpgsql immutable set jit = off as $f$
declare
  c_most constant int := 10;                                 -- how many different needs one word may be asked
  c_level constant text[] := array['(w.c%s2 | w.c%s1 | w.c%s0)', '(w.c%s2 | w.c%s1)', '(w.c%s2 | (w.c%s1 & w.c%s0))', 'w.c%s2', '(w.c%s2 & (w.c%s1 | w.c%s0))', '(w.c%s2 & w.c%s1)', '(w.c%s2 & w.c%s1 & w.c%s0)'];
  c_level_ops constant int[] := array[2, 1, 2, 0, 2, 1, 2];
  n constant int := array_length(p_ups, 1); g constant int := cardinality(p_cuts);
  v_up float8[]; v_share float8[]; v_rest float8[];          -- by word and group, group 0 (no such word) first
  v_needs float8[]; v_from int[] := '{}'; v_to int[] := '{}'; -- the needs of all words, ascending within a word, and each word's slice
  v_new float8[]; v_text text[]; v_odds float8[]; v_used boolean[]; v_levels boolean[] := array_fill(false, array[n * g]);
  v_out text; v_o float8; v_last text; v_sub text; v_subo float8; v_v float8; i int; j int; r int; d int; lo int; hi int; v_columns text; v_name text; v_last_test text;
begin
  -- The groups of each word, and the most that the words after it can add.
  v_up := array_fill(0::float8, array[n * (g + 1)]); v_share := v_up; v_rest := array_fill(0::float8, array[n + 1]);
  for i in reverse n..1 loop
    v_o := 0;
    for j in 1..g loop
      v_up[(i - 1) * (g + 1) + j + 1] := p_ups[i][case when j = g then 7 else p_cuts[j + 1] - 1 end];
      v_subo := 0; for r in p_cuts[j]..(case when j = g then 7 else p_cuts[j + 1] - 1 end) loop v_subo := v_subo + p_shares[i][r]; end loop;
      v_share[(i - 1) * (g + 1) + j + 1] := v_subo; v_o := v_o + v_subo;
    end loop;
    v_share[(i - 1) * (g + 1) + 1] := greatest(0, 1 - v_o);
    v_rest[i] := v_rest[i + 1] + p_ups[i][7];
  end loop;
  ops := 0; share := 0; chain := null;
  if v_rest[1] < p_need then return; end if;
  -- Downwards: what each word can be asked for.
  v_needs := array[p_need]; v_from[1] := 1; v_to[1] := 1;
  for i in 1..n - 1 loop
    v_new := array(select distinct a.need - b.up from unnest(v_needs[v_from[i]:v_to[i]]) a(need), unnest(v_up[(i - 1) * (g + 1) + 1:i * (g + 1)]) b(up) where a.need - b.up > 0 and a.need - b.up <= v_rest[i + 1] order by 1);
    if cardinality(v_new) > c_most then v_new := array(select min(x) from (select x, ntile(c_most) over (order by x) t from unnest(v_new) u(x)) q group by t order by 1); end if;
    v_from[i + 1] := v_to[i] + 1; v_to[i + 1] := v_to[i] + cardinality(v_new); v_needs := v_needs || v_new;
  end loop;
  v_text := array_fill(null::text, array[cardinality(v_needs)]); v_odds := array_fill(0::float8, array[cardinality(v_needs)]);
  -- Upwards: the test of each word for each need, out of the tests of the word after it.
  chain := '';
  for i in reverse n..1 loop
    v_columns := null;
    for r in v_from[i]..v_to[i] loop
      v_out := null; v_o := 0; v_last := '';
      for j in 0..g loop
        v_v := v_needs[r] - v_up[(i - 1) * (g + 1) + j + 1];
        if v_v <= 0 then v_sub := 'all'; v_subo := 1;
        elsif i = n or v_v > v_rest[i + 1] then v_sub := null; v_subo := 0;
        else
          d := v_to[i + 1]; while v_needs[d] > v_v loop d := d - 1; end loop;
          v_sub := v_text[d]; v_subo := v_odds[d];
        end if;
        v_o := v_o + v_share[(i - 1) * (g + 1) + j + 1] * v_subo;
        if v_sub is not null and v_sub is distinct from v_last then
          if j = 0 then v_out := v_sub;
          else
            if not v_levels[(i - 1) * g + j] then v_levels[(i - 1) * g + j] := true; ops := ops + c_level_ops[p_cuts[j]]; end if;
            v_name := format('t%s_%s', i, j);
            if v_sub <> 'all' then v_name := '(' || v_name || ' & ' || v_sub || ')'; ops := ops + 1; end if;
            if v_out is not null then ops := ops + 1; end if;
            v_out := coalesce(v_out || ' | ', '') || v_name;
          end if;
          v_last := v_sub;
        end if;
      end loop;
      v_odds[r] := v_o;
      if v_out is not null then
        -- Two needs may come to the same test, which is then written once.
        if v_out !~ ' ' then v_text[r] := v_out;
        elsif r > v_from[i] and v_out = v_last_test then v_text[r] := v_text[r - 1];
        else v_columns := coalesce(v_columns || ', ', '') || format('%s e%s_%s', v_out, i, r); v_text[r] := format('e%s_%s', i, r); end if;
        v_last_test := v_out;
      end if;
    end loop;
    if v_columns is not null then chain := chain || format(E'\n  cross join lateral (select %s offset 0) x%s', v_columns, i); end if;
  end loop;
  share := v_odds[1];
  if v_text[1] is null then chain := null; return; end if;
  -- The levels that are used, each worked out once.
  v_columns := (select string_agg(format(replace(c_level[p_cuts[(o - 1) % g + 1]], '%s', '%1$s'), (o - 1) / g + 1) || format(' t%s_%s', (o - 1) / g + 1, (o - 1) % g + 1), ', ') from unnest(v_levels) with ordinality u(used, o) where used);
  chain := format(E'\n  cross join lateral (select %s offset 0) levels', v_columns) || chain || format(E'\n  cross join lateral (select %s found) found', v_text[1]);
end $f$;
