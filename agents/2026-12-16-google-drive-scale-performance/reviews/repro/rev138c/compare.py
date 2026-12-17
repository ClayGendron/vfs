"""Compare a world's answers to the judge, and optionally to another run (the base, or the other engine)."""

from __future__ import annotations

import json
import sys

LIST, READ = 1, 2


def parent(p: str) -> str:
    return "/" if p.count("/") == 1 else p.rsplit("/", 1)[0]


def check(h: dict, other: dict | None, tag: str) -> list[str]:
    bad: list[str] = []
    live = set(h["live"])
    taken = {}
    for c, b in h.get("taken", []):
        taken.setdefault(c, set()).add(b)
    for caller, o in h["callers"].items():
        ranks = o["judge"]
        listed = {p for p, r in ranks.items() if r >= LIST}
        readable = {p for p, r in ranks.items() if r >= READ}
        dirs = set(o["ls"])
        # road: a directory with a listed descendant
        road = {d for d in dirs if any(q.startswith(d.rstrip("/") + "/") for q in listed)}
        for p, ok in o["stat"].items():
            want = p in listed or p in road or p == "/"
            if ok != want:
                bad.append(f"{tag} {caller} stat {p}: got {ok} judge {want} rank {ranks[p]}")
        for d, ls in o["ls"].items():
            kids = sorted(p for p in live if p != "/" and parent(p) == d and (p in listed or p in road))
            got = ls["whole"][0]
            if sorted(got) != kids and not ls["whole"][1]:
                bad.append(f"{tag} {caller} ls {d}: extra {sorted(set(got) - set(kids))} missing {sorted(set(kids) - set(got))}")
            for k, v in ls.items():
                if k != "whole" and v != got:
                    bad.append(f"{tag} {caller} ls {d} {k} differs from whole: {v} vs {got}")
        files_listed = {p for p in listed}
        g = set(o["glob"][0])
        if g - (listed | road):
            bad.append(f"{tag} {caller} glob extra {sorted(g - (listed | road))}")
        if listed - g - {"/"}:
            bad.append(f"{tag} {caller} glob missing {sorted(listed - g - {'/'})}")
        gr = set(o["grep"][0])
        rf = {p for p in readable if p not in dirs}
        if gr != rf:
            bad.append(f"{tag} {caller} grep extra {sorted(gr - rf)} missing {sorted(rf - gr)}")
        se = set(o["search"][0])
        if se - rf:
            bad.append(f"{tag} {caller} search extra {sorted(se - rf)}")
        if rf - se:
            bad.append(f"{tag} {caller} search missing {sorted(rf - se)}")
        t = set(o["tree"][0])
        if t - (listed | road):
            bad.append(f"{tag} {caller} tree extra {sorted(t - (listed | road))}")
        if (listed | road) - t - {"/"}:
            bad.append(f"{tag} {caller} tree missing {sorted((listed | road) - t - {'/'})}")
        if other is not None:
            oo = other["callers"][caller]
            for key in ("glob", "glob_a", "grep", "grep_count", "search", "search_scores", "tree", "trash", "traverse"):
                if o[key] != oo[key]:
                    bad.append(f"{tag} {caller} {key} differs from other: {o[key]} vs {oo[key]}")
            for d in o["ls"]:
                if o["ls"][d] != oo["ls"].get(d):
                    bad.append(f"{tag} {caller} ls {d} differs from other: {o['ls'][d]} vs {oo['ls'].get(d)}")
            if o["stat"] != oo["stat"]:
                bad.append(f"{tag} {caller} stat differs from other")
    # equality across callers when they own nothing
    return bad, {c: sorted(v) for c, v in taken.items()}


if __name__ == "__main__":
    h = json.load(open(sys.argv[1]))
    other = json.load(open(sys.argv[2])) if len(sys.argv) > 2 else None
    bad, taken = check(h, other, sys.argv[1].rsplit("/", 1)[-1])
    print("taken", taken, "restored", h["restored"], "live", len(h["live"]))
    for b in bad[:40]:
        print(b)
    print("problems", len(bad))
