create function vw_search(terms text[], k int, lo text[], hi text[], everything bool, corpus bool, out chunk int, out score bigint) returns setof record as 'MODULE_PATHNAME' language c stable parallel safe cost 10000 rows 1000;
create function vw_counters() returns text as 'MODULE_PATHNAME' language c volatile;
create function vw_write_posts(segment int) returns bigint as 'MODULE_PATHNAME' language c volatile strict;
create function vw_write_paths(segment int) returns bigint as 'MODULE_PATHNAME' language c volatile strict;
create function vw_write_dead(parts int[]) returns int as 'MODULE_PATHNAME' language c volatile;
