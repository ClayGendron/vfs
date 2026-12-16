"""What a folder made beside a removal leaves under the name: every interleaving of five calls, walked.

Run from the repository root:

    uv run --no-sync python <this file>

A model, not the code: no statement is sent and nothing of ``src/`` is imported. Each step below
stands for one statement or one transaction of part 3's decision 12, decision 15 and part 2's
decision 12, and is atomic in the model. The walk visits every state the five calls can reach,
each call stopping at any step as a process that dies, and checks three properties in each.

The five calls, all on one name, whose folder is the one path ``P``:

- ``R`` removes the session of life ``L0``: close; the ending by name (delete the folder whatever
  its life, purge a row a slice, and run both once more when a live folder stands); free.
- ``S`` is an ``fs.session`` call whose ``open_session`` found the session of ``L0`` before the close.
- ``N`` is an ``fs.session`` call that makes the name again once it is free, as life ``L1``.
- ``Y`` is a second ``fs.session`` call that finds ``N``'s session.
- ``W`` is a handle of ``L0`` kept from before: it writes one file by path and deletes it.

``S``, ``N`` and ``Y`` run decision 12 as amended on 2026-12-13: ``open_session`` answers the life
``L``; the folder's life ``F`` is read; ``F`` equal to ``L`` returns the handle; no folder goes to
the make; a folder of another life is ended by ``F`` only after ``life_of`` read again still answers
``L``, and otherwise ``open_session`` and the steps run again. After the make ``life_of`` is read
once more, as before. The steps run at most twice; a call that needs a third answers
``vfs.unavailable``. A second ``open_session`` finds the life that stands, or makes ``L1`` when the
name is free and ``N`` has not yet made it.

The properties:

- ``reach``: while a live folder carries ``L1``, no row at or beneath ``P`` is a file written into
  a folder of another life, live or in the trash, so a handle of ``L1`` can neither read nor restore one.
- ``kept``: once a call returned a handle of ``L1``, the live folder at ``P`` carries ``L1`` in every
  later state. A state that fails it is a folder of the life that stands ended wrongly.
- ``ended``: in a final state where no call died, no row of a folder made for ``L0`` stands at or
  beneath ``P`` unless ``R`` left the row closing; a final state where a call died is counted apart.

Five designs are walked: the one decided; the order as committed at ``c4764840``, which ends a
folder of another life with no second read of the life; and three that each leave out one part.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from typing import NamedTuple

L0, L1 = "L0", "L1"


class Ent(NamedTuple):
    rid: int
    kind: str  # "folder" or "file"
    life: str  # a folder's life; for a file, the life of the folder it was written into
    deleted: bool


@dataclass(frozen=True)
class Design:
    name: str
    life_check: bool = True  # the folder carries a life, and a call compares it with life_of
    clean_make: bool = True  # make refuses while any row stands at or beneath P
    read_after_make: bool = True  # a call reads life_of after its make and ends its own folder when stale
    recheck: bool = True  # a folder of another life is ended only after life_of again answers open_session's life


@dataclass(frozen=True)
class State:
    row0: str  # live, closing, marker
    row1: str  # absent, live
    ents: tuple[Ent, ...]
    next_rid: int
    pcs: tuple[tuple[str, str], ...]  # (call, pc)
    regs: tuple[tuple[str, str | None], ...]  # (call.register, value)
    died: frozenset[str]
    returned: frozenset[str]
    r_runs: int


def pc(state: State, call: str) -> str:
    return dict(state.pcs)[call]


def reg(state: State, key: str) -> str | None:
    return dict(state.regs).get(key)


def with_pc(state: State, call: str, value: str) -> State:
    return replace(state, pcs=tuple((c, value if c == call else p) for c, p in state.pcs))


def with_reg(state: State, key: str, value: str | None) -> State:
    regs = dict(state.regs)
    regs[key] = value
    return replace(state, regs=tuple(sorted(regs.items())))


# ---------------------------------------------------------------------------
# The storage and the store, as the steps see them
# ---------------------------------------------------------------------------


def live_folder(state: State) -> Ent | None:
    return next((e for e in state.ents if e.kind == "folder" and not e.deleted), None)


def folder_life(state: State, design: Design) -> str | None:
    folder = live_folder(state)
    if folder is None:
        return None
    return folder.life if design.life_check else "any"


def life_of(state: State) -> str | None:
    if state.row1 == "live":
        return L1
    return L0 if state.row0 == "live" else None


def delete_folder(state: State, life: str | None, design: Design) -> State:
    folder = live_folder(state)
    if folder is None or (life is not None and design.life_check and folder.life != life):
        return state
    return replace(state, ents=tuple(e._replace(deleted=True) for e in state.ents))


def purge_slice(state: State) -> tuple[State, bool]:
    """Remove one deleted row, files before the folder; answer whether any row is left."""
    if live_folder(state) is not None:
        return state, True
    deleted = sorted((e for e in state.ents if e.deleted), key=lambda e: e.kind != "file")
    if not deleted:
        return state, bool(state.ents)
    ents = tuple(e for e in state.ents if e.rid != deleted[0].rid)
    return replace(state, ents=ents), bool(ents)


def make(state: State, life: str, design: Design) -> tuple[State, str | None]:
    folder = live_folder(state)
    if folder is not None:
        return state, folder.life if design.life_check else life
    if design.clean_make and state.ents:
        return state, None
    ent = Ent(state.next_rid, "folder", life, False)
    return replace(state, ents=(*state.ents, ent), next_rid=state.next_rid + 1), life


# ---------------------------------------------------------------------------
# The five calls, one step at a time
# ---------------------------------------------------------------------------


def step_remover(state: State, design: Design) -> State | None:
    at = pc(state, "R")
    if at == "close":
        return with_pc(replace(state, row0="closing"), "R", "delete")
    if at == "delete":
        return with_pc(delete_folder(state, None, design), "R", "purge")
    if at == "purge":
        stands = live_folder(state) is not None
        after, left = purge_slice(state)
        if not left:
            return with_pc(after, "R", "free")
        if not stands:
            return with_pc(after, "R", "purge")
        if state.r_runs == 1:
            return with_pc(replace(after, r_runs=2), "R", "delete")
        return with_pc(after, "R", "stuck")
    if at == "free":
        return with_pc(replace(state, row0="marker"), "R", "done")
    return None


def open_session(state: State, call: str) -> tuple[State, str | None] | None:
    """Part 2's ``open_session``: the life of the row found or made, ``None`` for a refusal, ``None`` overall to wait."""
    if call == "S" and reg(state, "S.run") is None:
        return state, (L0 if state.row0 == "live" else None)
    if call == "N" and reg(state, "N.run") is None and state.row0 != "marker":
        return None
    if call == "Y" and reg(state, "Y.run") is None and state.row1 != "live":
        return None
    found = life_of(state)
    if found is not None:
        return state, found
    if state.row0 == "marker" and state.row1 == "absent":
        return replace(state, row1="live"), L1
    return state, None


def again(state: State, call: str, target: str) -> State:
    """The steps run once more from *target*, or the call answers ``vfs.unavailable`` after its second run."""
    if reg(state, f"{call}.run") == "2":
        return with_pc(state, call, "unavailable")
    return with_pc(with_reg(state, f"{call}.run", "2"), call, target)


def step_session_call(state: State, call: str, design: Design) -> State | None:
    at = pc(state, call)
    life = reg(state, f"{call}.L")
    if at == "open":
        opened = open_session(state, call)
        if opened is None:
            return None
        state, found = opened
        if reg(state, f"{call}.run") is None:
            state = with_reg(state, f"{call}.run", "1")
        if found is None:
            return with_pc(state, call, "refused")
        return with_pc(with_reg(state, f"{call}.L", found), call, "folder")
    if at == "folder":
        seen = folder_life(state, design)
        state = with_reg(state, f"{call}.F", seen)
        if seen is not None and (seen == life or not design.life_check):
            return with_pc(state, call, "returned")
        if seen is None:
            return with_pc(state, call, "make")
        return with_pc(state, call, "recheck" if design.recheck else "end_other")
    if at == "recheck":
        if life_of(state) == life:
            return with_pc(state, call, "end_other")
        return again(state, call, "open")
    if at == "end_other":
        return with_pc(delete_folder(state, reg(state, f"{call}.F"), design), call, "purge_other")
    if at == "purge_other":
        stands = live_folder(state) is not None
        after, left = purge_slice(state)
        return with_pc(after, call, "purge_other" if left and not stands else "make")
    if at == "make":
        assert life is not None
        after, made = make(state, life, design)
        after = with_reg(after, f"{call}.G", made)
        if not design.read_after_make:
            return with_pc(after, call, "returned" if made == life else "unavailable")
        return with_pc(after, call, "reread")
    if at == "reread":
        if life_of(state) != life:
            return with_pc(state, call, "end_mine")
        made = reg(state, f"{call}.G")
        if made == life:
            return with_pc(state, call, "returned")
        return again(state, call, "folder") if made is not None else with_pc(state, call, "purge_left")
    if at == "purge_left":
        stands = live_folder(state) is not None
        after, left = purge_slice(state)
        return with_pc(after, call, "purge_left") if left and not stands else again(after, call, "folder")
    if at == "end_mine":
        return with_pc(delete_folder(state, life, design), call, "purge_mine")
    if at == "purge_mine":
        stands = live_folder(state) is not None
        after, left = purge_slice(state)
        return with_pc(after, call, "purge_mine") if left and not stands else again(after, call, "open")
    return None


def step_old_handle(state: State) -> State | None:
    at = pc(state, "W")
    if at == "write":
        folder = live_folder(state)
        if folder is None:
            return with_pc(state, "W", "done")
        ent = Ent(state.next_rid, "file", folder.life, False)
        state = replace(state, ents=(*state.ents, ent), next_rid=state.next_rid + 1)
        return with_pc(with_reg(state, "W.rid", str(ent.rid)), "W", "delete")
    if at == "delete":
        rid = int(reg(state, "W.rid") or -1)
        ents = tuple(e._replace(deleted=True) if e.rid == rid else e for e in state.ents)
        return with_pc(replace(state, ents=ents), "W", "done")
    return None


FINAL = {"done", "stuck", "refused", "returned", "unavailable"}


def successors(state: State, design: Design) -> list[State]:
    out: list[State] = []
    for call, at in state.pcs:
        if at in FINAL or call in state.died:
            continue
        if call == "R":
            nxt = step_remover(state, design)
        elif call == "W":
            nxt = step_old_handle(state)
        else:
            nxt = step_session_call(state, call, design)
        if nxt is not None:
            if pc(nxt, call) == "returned":
                nxt = replace(nxt, returned=nxt.returned | {call})
            out.append(nxt)
        if call in {"S", "N", "Y"} and at != "open":
            out.append(replace(state, died=state.died | {call}))
    return out


# ---------------------------------------------------------------------------
# The walk
# ---------------------------------------------------------------------------


class Count(NamedTuple):
    states: int
    finals: int
    reach: int
    kept: int
    ended_no_death: int
    ended_after_death: int
    ended_beside_l1: int
    example: str


def walk(design: Design, *, folder_stands: bool) -> Count:
    ents = (Ent(0, "folder", L0, False),) if folder_stands else ()
    start = State(
        row0="live", row1="absent", ents=ents, next_rid=1,
        pcs=(("R", "close"), ("S", "open"), ("N", "open"), ("Y", "open"), ("W", "write")),
        regs=(), died=frozenset(), returned=frozenset(), r_runs=1,
    )
    seen = {start}
    queue: deque[tuple[State, tuple[str, ...]]] = deque([(start, ())])
    reach = kept = ended_no_death = ended_after_death = ended_beside_l1 = finals = 0
    example = ""
    while queue:
        state, trail = queue.popleft()
        folder = live_folder(state)
        if folder is not None and folder.life == L1 and any(e.kind == "file" and e.life != L1 for e in state.ents):
            reach += 1
            example = example or "reach: " + " / ".join(trail)
        if any(reg(state, f"{c}.L") == L1 for c in state.returned) and (folder is None or folder.life != L1):
            kept += 1
            example = example or "kept: " + " / ".join(trail)
        nexts = successors(state, design)
        if not nexts:
            finals += 1
            stale = any(e.life == L0 for e in state.ents)
            if stale and pc(state, "R") != "stuck":
                if state.died:
                    ended_after_death += 1
                    if any(reg(state, f"{c}.L") == L1 for c in state.returned):
                        ended_beside_l1 += 1
                        example = example or "ended beside a handle of L1: " + " / ".join(trail)
                else:
                    ended_no_death += 1
                    example = example or "ended: " + " / ".join(trail)
        for nxt in nexts:
            if nxt not in seen:
                seen.add(nxt)
                moved = next((c for (c, a), (_, b) in zip(state.pcs, nxt.pcs, strict=True) if a != b), None)
                label = f"{moved}.{pc(state, moved)}" if moved else f"dies:{','.join(sorted(nxt.died - state.died))}"
                queue.append((nxt, (*trail, label)))
    return Count(len(seen), finals, reach, kept, ended_no_death, ended_after_death, ended_beside_l1, example)


def main() -> None:
    designs = [
        Design("as decided: a folder carries its life, is made only into an empty path, and is read after"),
        Design("as committed at c4764840: a folder of another life ended with no second read of the life", recheck=False),
        Design("no life on the folder: a call takes any folder that stands", life_check=False),
        Design("a folder made over the rows of an ended folder", clean_make=False),
        Design("no read after the make", read_after_make=False),
    ]
    starts = {
        True: "the session of L0 stands with its folder",
        False: "the row of L0 was just made and its folder is not yet made, so S makes it",
    }
    for design in designs:
        print(f"## {design.name}\n")
        for folder_stands, words in starts.items():
            count = walk(design, folder_stands=folder_stands)
            print(f"### {words}\n")
            print(f"- states reached: {count.states}; final states: {count.finals}")
            print(f"- reach, a file of another life beside a folder of L1: {count.reach} states")
            print(f"- kept, a handle of L1 returned and its folder not standing: {count.kept} states")
            print(f"- ended, a row of L0 left in a final state where no call died: {count.ended_no_death}")
            print(f"- the same, where a call died: {count.ended_after_death}")
            print(f"- of those, where a call of L1 had returned a handle: {count.ended_beside_l1}")
            if count.example:
                print(f"- the first path to a failure, each step named by the call and the step it ran: {count.example}")
            print()


if __name__ == "__main__":
    main()
