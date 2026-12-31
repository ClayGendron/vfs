"""Whether decision 10's one set of path ranges admits exactly the files that vfs's own rule admits.

The rule is `Rights.admits` over a row's path, owner and everyone level. The set is the regions the posture rows open at the level, less the
sealed region, joined with the caller's spans and, for each owner arm, the files that owner has inside it. The worlds are those of the parity
test, with a region sealed and a folder joined after it in some, and in some a posture change in flight: rows beneath it still bear the old level.
    python three_ways_become_one_set.py WORLDS
"""
import random, sys
from tests.support.grant_worlds import LAYOUTS, SUBJECT_SETS, random_world
from vfs.storage.grants import LEVEL_RANK, GrantRow, contains, cover, cover_all, level_at, normalise, posture_regions, postures_of, resolve, subtract, union
def closure(world, who):
    seen, todo = set(), list(world.member_of.get(who, ()))
    while todo:
        g = todo.pop()
        if g not in seen: seen.add(g); todo += world.member_of.get(g, ())
    return frozenset(seen)
rng = random.Random(7); judged = wrong = visible = by_owner_alone = stale = sealed_rows = 0
for n in range(int(sys.argv[1])):
    layout = LAYOUTS[n % 2]; world = random_world(rng, layout); new = postures_of(world.grants); labels = {p: LEVEL_RANK[level_at(new, p)] for p in layout.files}; pending = ()
    if n % 3 == 0:  # a posture row was written and its relabel has reached some of the files beneath it
        at = rng.choice(sorted(new)); old = {**new, at: rng.choice(("none", "list", "read", "read_write"))}; pending = (at,)
        for p in layout.files:
            if rng.random() < 0.6: stale += labels[p] != LEVEL_RANK[level_at(old, p)]; labels[p] = LEVEL_RANK[level_at(old, p)]
    for who in SUBJECT_SETS:
        closures = {w: closure(world, w) for w in who}; names = set(who).union(*closures.values())
        rows = [r for r in world.grants if r.principal_id in names or (r.principal_id == "*" and pending)]
        for level in ("list", "read"):
            rights = resolve(closures, rows, level, pending=pending); region = None
            if n % 2 == 0: rights = rights.sealed_at("/a"); region = cover("/a")
            if n % 4 == 0: rights = rights.with_folder("/a/b", itself=False)
            opened = normalise(s for rung, spans in posture_regions(new).items() if LEVEL_RANK[rung] >= LEVEL_RANK[level] for s in spans)
            everyone = subtract(opened, rights.sealed) if rights.sealed else opened
            ranges = union(everyone, rights.spans)
            arms = {a.owner: subtract(cover_all(a.prefixes), rights.sealed) if rights.sealed else cover_all(a.prefixes) for a in rights.owner_arms}
            for p in layout.files:
                owner = world.owners[p]; mine = owner in arms and contains(arms[owner], p); held = contains(ranges, p) or mine
                want = rights.admits(p, owner, labels[p]); judged += 1; wrong += held != want; visible += want; by_owner_alone += want and not contains(ranges, p); sealed_rows += bool(region) and contains(region, p)
print({"worlds": int(sys.argv[1]), "files judged": judged, "wrong": wrong, "readable": visible, "readable by ownership alone": by_owner_alone, "rows with a stale level": stale, "judged inside a sealed region": sealed_rows})
