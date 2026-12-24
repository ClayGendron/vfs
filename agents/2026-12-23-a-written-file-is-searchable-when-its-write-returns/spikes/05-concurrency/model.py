"""An executable model of the index's state: entry rows, the fresh tier, segments, and the calls that move them.

Every call is a list of atomic steps, and one step is one committed transaction (or, for a read-committed reader,
one statement). A step maps to the statement the README names. State is immutable, so a schedule can be replayed
and a whole configuration can be enumerated. A ``Design`` holds one switch a rule; the default is the recommended
design and every other value is one way the strawman, or a tempting shortcut, does it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple

FRESH, SEG = "fresh", "seg"
BIG = "big"  # a body the gram index does not take: it is always the scan side's


@dataclass(frozen=True)
class Design:
    reader: str = "home"  # home: the entry row names the one place that counts | flag: three-state flag alone
    flip: str = "stamp"  # stamp | version | none (what the compaction's flip is guarded on)
    reclaim: str = "exact"  # exact (entry, stamp) | entry (every fresh row of a folded entry) | watermark
    #                       | truncate (the table) | retire (dead rows alone, by TRUNCATE of the table they were left in)
    fold: str = "sealed"  # sealed: a fold takes segments no flip can still enter | any
    bound: bool = False  # True: a segment is live only while the base it was built on is current
    sweep: str = "set"  # set: a rebuild drops the segments it folded | below: every segment under its own number
    adopt: str = "stamp"  # stamp | version: what a rescan's adoption of a scan-side entry is guarded on
    delete: str = "demote"  # demote: a delete clears the home | keep: it changes deleted_at alone
    append_only: bool = False  # True: a rewrite leaves its entry's older fresh rows for the read to tell apart
    one_statement: bool = True  # fresh and scan sides read by one statement (matters at read committed alone)
    token: bool = True  # the reader re-reads the generation and the live set last (read committed alone)
    fence: bool = True  # a maintenance commit fails once its lease was taken
    seal_on_claim: bool = True  # a new holder's first commit seals what a dead one left open


FINAL = Design()


class Row(NamedTuple):
    ver: int
    body: str
    alive: bool
    home: tuple | None  # None: the scan side; (FRESH, stamp), an indexed_epoch of 0; (SEG, epoch)
    stamp: int = 0  # index_stamp: minted anew by every change of the text, wherever the text then lives


class Seg(NamedTuple):
    n: int
    state: str  # hidden | open | sealed | folded
    base: bool
    on: int  # the base it was built on (read by the `bound` variant)
    owner: str  # refresh | rebuild | batch
    docs: frozenset  # of (entry, body)
    into: int = 0  # what a fold replaced it with


class DB(NamedTuple):
    rows: tuple
    fresh: frozenset  # of (entry, stamp, body)
    segs: tuple
    next_epoch: int
    next_stamp: int
    gen: int
    leases: tuple  # (refresh holder, rebuild holder)
    cut: frozenset  # what a TRUNCATE removed from every snapshot, old ones included


class Proc(NamedTuple):
    kind: str
    args: tuple
    pc: int = 0
    loc: tuple = ()
    seen: tuple = ()  # an active reader's (bodies current while it ran, always alive) a file


class Broken(Exception):
    """The invariant does not hold."""


# ---------------------------------------------------------------------------
# What a reader is served
# ---------------------------------------------------------------------------


def base_of(segs: tuple) -> int:
    return next((s.n for s in segs if s.base and s.state in ("open", "sealed")), 0)


def live_segs(d: Design, segs: tuple) -> list:
    base = base_of(segs)
    live = [s for s in segs if s.state in ("open", "sealed")]
    return [s for s in live if s.n == base or s.on == base] if d.bound else live


def registry(d: Design, db: DB) -> tuple:
    """What one read of the registry tells a reader: the live segments, the base, and what each folded one became."""
    became = tuple((s.n, s.into) for s in db.segs if s.state == "folded" and s.into)
    return frozenset(s.n for s in live_segs(d, db.segs)), base_of(db.segs), became


def resolve(home_n: int, known: tuple) -> int:
    """The live segment that holds what *home_n* held; a number the registry has dropped was folded into the base."""
    live, base, became = known
    became = dict(became)
    while home_n in became:
        home_n = became[home_n]
    return home_n if home_n in live else base


def segment_hits(d: Design, rows: tuple, segs: list, known: tuple) -> list:
    hits = []
    for s in segs:
        for e, body in s.docs:
            row = rows[e]
            if not row.alive or row.home is None or row.home[0] != SEG:
                continue
            if d.reader == "home" and resolve(row.home[1], known) != s.n:
                continue
            hits.append((e, body))
    return hits


def fresh_hits(d: Design, rows: tuple, fresh: frozenset) -> list:
    hits = []
    for e, stamp, body in fresh:
        home = rows[e].home
        if rows[e].alive and home is not None and home[0] == FRESH and (d.reader != "home" or home[1] == stamp):
            hits.append((e, body))
    return hits


def scan_hits(rows: tuple) -> list:
    return [(e, r.body) for e, r in enumerate(rows) if r.alive and r.home is None]


def check(d: Design, db: DB) -> None:
    """The invariant at a commit boundary: one snapshot serves every live entry's current body exactly once."""
    hits = segment_hits(d, db.rows, live_segs(d, db.segs), registry(d, db))
    hits += fresh_hits(d, db.rows, db.fresh) + scan_hits(db.rows)
    for e, row in enumerate(db.rows):
        mine = [body for entry, body in hits if entry == e]
        want = [row.body] if row.alive else []
        if mine != want:
            kind = "missing" if len(mine) < len(want) else "twice" if len(mine) > 1 else "stale"
            raise Broken(f"{kind}: entry {e} holds {want}, a snapshot serves {mine}")


# ---------------------------------------------------------------------------
# Steps
# ---------------------------------------------------------------------------


def put(rows: tuple, e: int, **changes) -> tuple:
    return (*rows[:e], rows[e]._replace(**changes), *rows[e + 1 :])


def drop_rows(d: Design, fresh: frozenset, e: int) -> frozenset:
    return fresh if d.append_only else frozenset(f for f in fresh if f[0] != e)


def step(d: Design, db: DB, p: Proc) -> tuple[DB, Proc | None, str]:
    """Run *p*'s next atomic step: the state after it, the call's next state (None when it ended), and its label."""
    return STEPS[p.kind](d, db, p)


def derive(d: Design, db: DB, e: int, body: str, ver: int, stamp: int | None = None) -> DB:
    """The write's own rows: the entry row first, then its fresh rows, one transaction."""
    fresh = drop_rows(d, db.fresh, e)
    if stamp is None:
        stamp, db = db.next_stamp, db._replace(next_stamp=db.next_stamp + 1)
    if body == BIG:
        return db._replace(rows=put(db.rows, e, ver=ver, body=body, home=None, stamp=stamp), fresh=fresh)
    rows = put(db.rows, e, ver=ver, body=body, home=(FRESH, stamp), stamp=stamp)
    return db._replace(rows=rows, fresh=fresh | {(e, stamp, body)})


def do_write(d: Design, db: DB, p: Proc):
    e, body = p.args
    row = db.rows[e]
    if p.pc == 0:  # the write's snapshot read; its stamp is minted here, before the commit, as a sequence's value is
        loc = (row.ver, db.next_stamp)
        return db._replace(next_stamp=db.next_stamp + 1), p._replace(pc=1, loc=loc), f"write {e}={body}: reads v{row.ver}"
    ver, stamp = p.loc
    if not row.alive:
        return db, None, f"write {e}: refused, deleted"
    if row.ver != ver:
        return db, p._replace(pc=0, loc=()), f"write {e}: guard misses, redrives"
    return derive(d, db, e, body, ver + 1, stamp), None, f"write {e}={body}: commits v{ver + 1} stamp {stamp}"


def do_batch(d: Design, db: DB, p: Proc):
    bodies = p.args
    if p.pc == 0:  # nextval on the epoch identity, the snapshot read
        loc = (db.next_epoch, base_of(db.segs), tuple(r.ver for r in db.rows), db.next_stamp)
        return db._replace(next_epoch=db.next_epoch + 1, next_stamp=db.next_stamp + 1), p._replace(pc=1, loc=loc), f"batch: takes epoch {db.next_epoch}"
    n, on, vers, stamp = p.loc
    if any(not db.rows[e].alive for e, _ in bodies):
        return db, None, "batch: refused, a target is deleted"
    if any(db.rows[e].ver != vers[e] for e, _ in bodies):
        return db, p._replace(pc=0, loc=()), "batch: guard misses, redrives"
    rows, fresh = db.rows, db.fresh
    for e, body in bodies:
        home = None if body == BIG else (SEG, n)
        rows, fresh = put(rows, e, ver=vers[e] + 1, body=body, home=home, stamp=stamp), drop_rows(d, fresh, e)
    seg = Seg(n, "sealed", False, on, "batch", frozenset(b for b in bodies if b[1] != BIG))
    return db._replace(rows=rows, fresh=fresh, segs=(*db.segs, seg)), None, f"batch: commits files and segment {n}"


def do_delete(d: Design, db: DB, p: Proc):
    (e,) = p.args
    row = db.rows[e]
    if not row.alive:
        return db, None, f"delete {e}: already deleted"
    home = None if d.delete == "demote" else row.home
    # A descendant of the deleted root takes no version bump, so the model gives none.
    return db._replace(rows=put(db.rows, e, alive=False, home=home)), None, f"delete {e}"


def do_restore(d: Design, db: DB, p: Proc):
    (e,) = p.args
    if db.rows[e].alive:
        return db, None, f"restore {e}: is live"
    return db._replace(rows=put(db.rows, e, alive=True)), None, f"restore {e}"


def do_touch(d: Design, db: DB, p: Proc):
    (e,) = p.args
    return db._replace(rows=put(db.rows, e, ver=db.rows[e].ver + 1)), None, f"move or chmod {e}: version alone"


def do_render(d: Design, db: DB, p: Proc):
    e, body = p.args
    if not db.rows[e].alive:
        return db, None, f"render {e}: deleted"
    return derive(d, db, e, body, db.rows[e].ver), None, f"render {e}={body}: new text, no version bump"


def do_steal(d: Design, db: DB, p: Proc):
    """The lease lapsed though its holder lives: the next claim takes it. Marked by a holder no one is."""
    (which,) = p.args
    held = db.leases[which]
    leases = tuple(("lapsed", held) if i == which and held is not None else x for i, x in enumerate(db.leases))
    return db._replace(leases=leases), None, f"lease {('refresh', 'rebuild')[which]} lapses"


def claim(d: Design, db: DB, which: int, token) -> DB | None:
    held = db.leases[which]
    if held is not None and held[0] != "lapsed":
        return None
    return db._replace(leases=tuple(token if i == which else x for i, x in enumerate(db.leases)))


def seal_left_open(d: Design, db: DB, which: int, token) -> DB | None:
    """The new holder's first fenced commit, apart from the claim so that the lease's row is always locked last."""
    if not fenced(d, db, which, token):
        return None
    if not d.seal_on_claim:
        return db
    owner = ("refresh", "rebuild")[which]
    segs = tuple(s._replace(state="sealed") if s.state == "open" and s.owner == owner else s for s in db.segs)
    return db._replace(segs=segs)


def fenced(d: Design, db: DB, which: int, token) -> bool:
    return not d.fence or db.leases[which] == token


def do_refresh(d: Design, db: DB, p: Proc):
    if p.pc == 0:
        token = ("holder", db.next_epoch)
        taken = claim(d, db, 0, token)
        if taken is None:
            return db, None, "refresh: lease held, refused"
        return taken._replace(next_epoch=db.next_epoch + 1), p._replace(pc=9, loc=(token,)), "refresh: claims"
    token = p.loc[0]
    if p.pc == 9:
        done = seal_left_open(d, db, 0, token)
        if done is None:
            return db, None, "refresh: lease lost, stops"
        return done, p._replace(pc=1), "refresh: seals what was left open"
    if p.pc == 1:  # one guarded transaction an entry the scan side holds though the index would take it
        todo = [e for e, r in enumerate(db.rows) if r.alive and r.home is None and r.body != BIG]
        if todo and fenced(d, db, 0, token):
            e = todo[0]
            return derive(d, db, e, db.rows[e].body, db.rows[e].ver), p, f"refresh: derives {e} from its body"
        p = p._replace(pc=2)
    if p.pc == 2:  # the scan, on one snapshot: the fresh rows that are their entry's own
        n = db.next_epoch
        picks = []
        for e, stamp, body in sorted(db.fresh):
            home = db.rows[e].home
            own = home is not None and home[0] == FRESH and (d.reader != "home" or home[1] == stamp)
            if db.rows[e].alive and own:
                picks.append((e, stamp, db.rows[e].ver, body))
        dead = tuple(f[:2] for f in sorted(db.fresh) if db.rows[f[0]].home != (FRESH, f[1]))
        mark = max((stamp for _, stamp, _ in db.fresh), default=-1)
        loc = (token, n, base_of(db.segs), tuple(picks), dead, mark, 0)
        return db._replace(next_epoch=n + 1), p._replace(pc=3, loc=loc), f"refresh: scans {[(x[0], x[1]) for x in picks]}"
    token, n, on, picks, dead, mark, at = p.loc
    if p.pc == 3:  # the segment's rows and its registry row
        if not picks:
            return db, p._replace(pc=6), "refresh: nothing to fold"
        seg = Seg(n, "open", False, on, "refresh", frozenset((e, body) for e, _, _, body in picks))
        return db._replace(segs=(*db.segs, seg)), p._replace(pc=4), f"refresh: registers segment {n}, open"
    if p.pc == 4:  # one slice of flips; the model's slice is one entry
        if at == len(picks):
            p = p._replace(pc=5)
        else:
            if not fenced(d, db, 0, token):
                return db, None, "refresh: lease lost, stops"
            e, stamp, ver, _ = picks[at]
            row = db.rows[e]
            fits = {"stamp": row.home == (FRESH, stamp), "version": row.ver == ver and row.alive, "none": row.alive}
            nxt = p._replace(loc=(*p.loc[:-1], at + 1))
            if not fits[d.flip]:
                return db, nxt, f"refresh: flip of {e} misses"
            return db._replace(rows=put(db.rows, e, home=(SEG, n)), gen=db.gen + 1), nxt, f"refresh: flips {e} to {n}"
    if p.pc == 5:
        if not fenced(d, db, 0, token):
            return db, None, "refresh: lease lost, stops"
        segs = tuple(s._replace(state="sealed") if s.n == n and s.state == "open" else s for s in db.segs)
        return db._replace(segs=segs), p._replace(pc=6), f"refresh: seals {n}"
    if p.pc == 6:  # the sweep of what the flips and the writes left behind
        folded = {(e, stamp) for e, stamp, _, _ in picks}
        if d.reclaim == "exact":
            now = {f[:2] for f in db.fresh if f[:2] in dead or (f[:2] in folded and db.rows[f[0]].home != (FRESH, f[1]))}
            fresh = frozenset(f for f in db.fresh if f[:2] not in now)
        elif d.reclaim == "retire":
            now = frozenset(f for f in db.fresh if db.rows[f[0]].home != (FRESH, f[1]))
            db, fresh = db._replace(cut=db.cut | {f[:2] for f in now}), db.fresh - now
        elif d.reclaim == "entry":
            fresh = frozenset(f for f in db.fresh if f[0] not in {e for e, _ in folded})
        elif d.reclaim == "watermark":
            fresh = frozenset(f for f in db.fresh if f[1] > mark)
        else:  # truncate: the rows leave every snapshot, those already open included
            db = db._replace(cut=db.cut | {f[:2] for f in db.fresh})
            fresh = frozenset()
        leases = (None, db.leases[1]) if db.leases[0] == token else db.leases
        return db._replace(fresh=fresh, leases=leases), None, f"refresh: sweeps ({d.reclaim}), releases"
    raise AssertionError(p)


def do_rebuild(d: Design, db: DB, p: Proc):
    mode = p.args[0]  # merge: every segment into a base | tier: every delta into one delta | rescan: every body again
    if p.pc == 0:
        token = ("holder", db.next_epoch)
        taken = claim(d, db, 1, token)
        if taken is None:
            return db, None, "rebuild: lease held, refused"
        loc = (token, db.next_epoch + 1, None, (), (), 0)
        return taken._replace(next_epoch=db.next_epoch + 2), p._replace(pc=9, loc=loc), "rebuild: claims"
    token, n, folds, docs, adopt, at = p.loc
    if p.pc == 9:
        done = seal_left_open(d, db, 1, token)
        if done is None:
            return db, None, "rebuild: lease lost, stops"
        return done, p._replace(pc=1), "rebuild: seals what was left open"
    if p.pc == 1:  # the set to fold is chosen once, first
        states = ("sealed",) if d.fold == "sealed" else ("sealed", "open")
        folds = tuple(s.n for s in live_segs(d, db.segs) if s.state in states and not (mode == "tier" and s.base))
        if not folds:
            db = db._replace(leases=(db.leases[0], None)) if db.leases[1] == token else db
            return db, None, "rebuild: nothing to fold, releases"
        return db, p._replace(pc=2, loc=(token, n, folds, docs, adopt, 0)), f"rebuild: will fold {list(folds)}"
    if p.pc == 2:  # one membership read a slice, each on a snapshot of its own; the model's slice is one entry
        if at < len(db.rows):
            row, new = db.rows[at], ()
            if row.alive and row.body != BIG:
                if row.home is not None and row.home[0] == SEG:
                    src = resolve(row.home[1], registry(d, db))
                    if src in folds:
                        held = next(s for s in db.segs if s.n == src).docs
                        new = tuple(x for x in held if x[0] == at) if mode != "rescan" else ((at, row.body),)
                    elif mode == "rescan" and d.fold == "any":
                        new = ((at, row.body),)
                elif mode == "rescan":
                    new, adopt = ((at, row.body),), (*adopt, (at, row.home, row.stamp, row.ver))
            loc = (token, n, folds, (*docs, *new), adopt, at + 1)
            return db, p._replace(loc=loc), f"rebuild: reads entry {at}, takes {list(new)}"
        p = p._replace(pc=3)
    if p.pc == 3:  # publish: the folded rows of the registry and the new base's own, no entry row
        if not fenced(d, db, 1, token):
            return db, None, "rebuild: lease lost, stops"
        states = {s.n: s.state for s in db.segs}
        if any(states[x] not in ("open", "sealed") for x in folds):
            return db, None, "rebuild: a folded segment is gone, stops"
        gone = {*folds} if mode == "tier" else {*folds, base_of(db.segs)}
        segs = tuple(s._replace(state="folded", into=n) if s.n in gone else s for s in db.segs)
        segs = (*segs, Seg(n, "open" if adopt else "sealed", mode != "tier", n, "rebuild", frozenset(docs)))
        out = db._replace(segs=segs, gen=db.gen + 1)
        return out, p._replace(pc=4, loc=(token, n, folds, docs, adopt, 0)), f"rebuild: publishes base {n}"
    if p.pc == 4:
        if at < len(adopt):
            if not fenced(d, db, 1, token):
                return db, None, "rebuild: lease lost, stops"
            e, home, stamp, ver = adopt[at]
            row = db.rows[e]
            nxt = p._replace(loc=(token, n, folds, docs, adopt, at + 1))
            same = row.stamp == stamp if d.adopt == "stamp" else row.ver == ver
            if row.home != home or not row.alive or not same:
                return db, nxt, f"rebuild: adoption of {e} misses"
            return db._replace(rows=put(db.rows, e, home=(SEG, n)), gen=db.gen + 1), nxt, f"rebuild: adopts {e}"
        p = p._replace(pc=5)
    if p.pc == 5:  # reclaim, and the seal of the base it adopted into
        dead = {s.n for s in db.segs if s.state == "folded"} if d.sweep == "set" else {s.n for s in db.segs if s.n < n}
        own = db.leases[1] == token
        # A folded segment's documents go; its registry row stays while what it became is not the base.
        known = registry(d, db)
        kept = {x for x in dead if d.sweep == "set" and resolve(x, known) != known[1]}
        segs = tuple(s._replace(docs=frozenset()) if s.n in kept else s for s in db.segs if s.n not in dead - kept)
        if own or not d.fence:
            segs = tuple(s._replace(state="sealed") if s.n == n else s for s in segs)
        leases = (db.leases[0], None) if own else db.leases
        return db._replace(segs=segs, leases=leases), None, f"rebuild: drops {sorted(dead)}, releases"
    raise AssertionError(p)


def do_reader(d: Design, db: DB, p: Proc):
    """A read-committed reader: each statement sees the state it runs at. Results merge by entry, the later wins."""
    if p.pc == 0:
        token = (db.gen, registry(d, db))
        return db, p._replace(pc=1, loc=(token, ())), "reader: reads the registry"
    token, got = p.loc
    if p.pc == 1:
        segs = [s for s in db.segs if s.n in token[1][0]]
        got = _merge(got, segment_hits(d, db.rows, segs, token[1]))
        return db, p._replace(pc=2, loc=(token, got)), "reader: reads the segments"
    if p.pc == 2:
        got = _merge(got, fresh_hits(d, db.rows, db.fresh))
        if d.one_statement:
            got = _merge(got, scan_hits(db.rows))
            return db, p._replace(pc=4, loc=(token, got)), "reader: reads the fresh and scan sides"
        return db, p._replace(pc=3, loc=(token, got)), "reader: reads the fresh side"
    if p.pc == 3:
        got = _merge(got, scan_hits(db.rows))
        return db, p._replace(pc=4, loc=(token, got)), "reader: reads the scan side"
    if d.token and (db.gen, registry(d, db)) != token:
        return db, Proc("reader", ()), "reader: the index moved, redrives"
    judge(got, p.seen)
    return db, None, "reader: answers"


def do_snapshot(d: Design, db: DB, p: Proc):
    """A repeatable-read or WAL reader: one snapshot, which a TRUNCATE alone can reach into."""
    if p.pc == 0:
        return db, p._replace(pc=1, loc=(db,)), "snapshot reader: opens its snapshot"
    then = p.loc[0]
    seen = then._replace(fresh=frozenset(f for f in then.fresh if f[:2] not in db.cut))
    check(d, seen)
    return db, None, "snapshot reader: answers"


def _merge(got: tuple, hits: list) -> tuple:
    entries = [e for e, _ in hits]
    if len(entries) != len(set(entries)):
        raise Broken(f"twice: one statement serves an entry twice, {sorted(hits)}")
    return tuple(sorted({**dict(got), **dict(hits)}.items()))


def judge(got: tuple, seen: tuple) -> None:
    hits = dict(got)
    for e, (bodies, always) in enumerate(seen):
        if e in hits and hits[e] not in bodies:
            raise Broken(f"stale: the reader answers entry {e} with {hits[e]}, never current while it ran")
        if e not in hits and always:
            raise Broken(f"missing: entry {e} was live the whole read and the reader answers without it")


STEPS = {
    "write": do_write,
    "batch": do_batch,
    "delete": do_delete,
    "restore": do_restore,
    "touch": do_touch,
    "render": do_render,
    "steal": do_steal,
    "refresh": do_refresh,
    "rebuild": do_rebuild,
    "reader": do_reader,
    "snapshot": do_snapshot,
}


# ---------------------------------------------------------------------------
# A schedule's one move
# ---------------------------------------------------------------------------


def observe(db: DB, procs: tuple) -> tuple:
    """Record what is current for each read-committed reader that has begun."""
    out = []
    for p in procs:
        if p is not None and p.kind == "reader" and p.pc:
            was = p.seen or tuple((frozenset(), True) for _ in db.rows)
            now = tuple((b | {r.body} if r.alive else b, a and r.alive) for (b, a), r in zip(was, db.rows, strict=True))
            p = p._replace(seen=now)
        out.append(p)
    return tuple(out)


def move(d: Design, db: DB, procs: tuple, i: int, crash: bool = False) -> tuple[DB, tuple, str]:
    """Run call *i*'s next step, or kill it; its lease then lapses, as the heartbeat's silence makes it."""
    p = procs[i]
    if crash:
        which = {"refresh": 0, "rebuild": 1}[p.kind]
        token = p.loc[0]
        if db.leases[which] == token:
            db = db._replace(leases=tuple(("lapsed", x) if j == which else x for j, x in enumerate(db.leases)))
        return db, (*procs[:i], None, *procs[i + 1 :]), f"{p.kind}: crashes"
    db, nxt, label = step(d, db, p)
    procs = observe(db, (*procs[:i], nxt, *procs[i + 1 :]))
    check(d, db)
    return db, procs, label


def start(files: int, homes: str = "base") -> DB:
    """*files* entries already indexed in base 1, or on the scan side."""
    home = (SEG, 1) if homes == "base" else None
    rows = tuple(Row(1, f"{'abcdef'[e]}0", True, home) for e in range(files))
    docs = frozenset((e, r.body) for e, r in enumerate(rows)) if homes == "base" else frozenset()
    return DB(rows, frozenset(), (Seg(1, "sealed", True, 1, "rebuild", docs),), 2, 1, 0, (None, None), frozenset())
