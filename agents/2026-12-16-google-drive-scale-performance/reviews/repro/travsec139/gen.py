import random
TYPES = ("a", "b", "c")


def gen_case(seed: int, hub) -> dict:
    if hub == "dense":
        return gen_dense(seed)
    if hub == "densefs":
        case = gen_dense(seed)
        r = random.Random(seed + 99)
        for q in case["queries"]:
            if r.random() < 0.5:
                q["types"] = r.choice([["fs"], ["fs", "a"], ["fs", "b", "c"]])
                q["not"] = []
        return case
    rng = random.Random(seed)
    dirs = ["/p", "/q", "/r", "/pub", "/r/x", "/r/x/y", "/r/x/y/z", "/q/s", "/p/t", "/pub/u"]
    files: list[str] = []
    nfiles = rng.randint(45, 70)
    for i in range(nfiles):
        d = rng.choice(dirs)
        files.append(f"{d}/f{i:03d}.md")
    files.append("/r/x/y/z/deep.md")
    nodes = dirs + files
    edges = []
    nedges = rng.randint(30, 140)
    for _ in range(nedges):
        s = rng.choice(nodes)
        t = rng.choice(nodes) if rng.random() > 0.06 else s  # self loops
        edges.append((s, t, rng.choice(TYPES)))
    # parallel edges of different types
    for _ in range(rng.randint(0, 8)):
        s, t, ty = rng.choice(edges)
        edges.append((s, t, rng.choice([x for x in TYPES if x != ty])))
    # cycles
    cyc = rng.sample(nodes, rng.randint(2, 6))
    for i in range(len(cyc)):
        edges.append((cyc[i], cyc[(i + 1) % len(cyc)], "a"))
    if hub:
        h = rng.choice(files)
        for i in range(2000):
            files.append(f"/hub/h{i:04d}.md")
        for i in range(2000):
            if i % 2:
                edges.append((h, f"/hub/h{i:04d}.md", rng.choice(TYPES)))
            else:
                edges.append((f"/hub/h{i:04d}.md", h, rng.choice(TYPES)))
        # chain from some hub leaves
        for i in range(0, 2000, 97):
            edges.append((f"/hub/h{i:04d}.md", rng.choice(nodes), "b"))
    edges = list(dict.fromkeys(edges))
    deleted = rng.sample([f for f in files if not f.startswith("/hub")], rng.randint(0, 4))
    deleted_dirs = ["/q/s"] if rng.random() < 0.3 else []
    # grants
    filesonly = [f for f in files if not f.startswith("/hub") and f not in deleted]
    small = [(p, rng.choice(["list", "read"])) for p in rng.sample(nodes, rng.randint(1, 5))]
    big = [(p, rng.choice(["list", "read"])) for p in rng.sample(filesonly, min(len(filesonly), rng.randint(34, 44)))]
    if hub and rng.random() < 0.5:
        big += [(f"/hub/h{i:04d}.md", "read") for i in range(0, 2000, 3)]
    roady = [("/r/x/y/z/deep.md", "read")] + ([(rng.choice(filesonly), "list")] if rng.random() < 0.5 else [])
    team = [(rng.choice(dirs), rng.choice(["list", "read"]))]
    pub_posture = rng.choice([None, "list", "read"])
    return {
        "seed": seed,
        "dirs": dirs,
        "files": files,
        "edges": edges,
        "deleted": deleted,
        "deleted_dirs": deleted_dirs,
        "grants": {"small": small, "big": big, "roady": roady, "team": team},
        "pub_posture": pub_posture,
        "queries": gen_queries(rng, nodes, hub),
    }


def gen_dense(seed: int) -> dict:
    rng = random.Random(seed * 7919 + 13)
    dirs = ["/p", "/q", "/r", "/pub", "/r/x", "/r/x/y", "/r/x/y/z", "/q/s", "/p/t", "/pub/u", "/h", "/h/k"]
    files = [f"{rng.choice(dirs)}/f{i:03d}.md" for i in range(rng.randint(36, 48))]
    files.append("/r/x/y/z/deep.md")
    nodes = dirs + files
    hot = rng.sample(nodes, rng.randint(10, 18))
    edges = []
    for _ in range(rng.randint(60, 160)):
        pool = hot if rng.random() < 0.7 else nodes
        s = rng.choice(pool)
        t = rng.choice(pool) if rng.random() > 0.05 else s
        edges.append((s, t, rng.choice(TYPES)))
    for _ in range(rng.randint(2, 10)):
        s, t, ty = rng.choice(edges)
        edges.append((t, s, ty))
        edges.append((s, t, rng.choice([x for x in TYPES if x != ty])))
    edges = list(dict.fromkeys(edges))
    deleted = rng.sample(files, rng.randint(0, 3))
    deleted_dirs = ["/h/k"] if rng.random() < 0.3 else []
    live = [f for f in files if f not in deleted]
    big = [(p, rng.choice(["list", "read", "read"])) for p in rng.sample(live, min(len(live), rng.randint(33, 40)))]
    small = [(p, rng.choice(["list", "read"])) for p in rng.sample(live, rng.randint(4, 12))]
    small += [(rng.choice(dirs), "list")] if rng.random() < 0.5 else []
    roady = [("/r/x/y/z/deep.md", "read")] + [(p, "read") for p in rng.sample(live, rng.randint(3, 10))]
    team = [(rng.choice(dirs), rng.choice(["list", "read"]))] + [(p, "read") for p in rng.sample(live, 5)]
    pub_posture = rng.choice([None, "list", "read"])
    weights = {i: (round(rng.random(), 3), round(rng.random(), 3)) for i in range(len(edges)) if rng.random() < 0.5}
    queries = []
    for caller in CALLERS:
        for _ in range(50):
            method = rng.choice(["outbound", "inbound", "neighborhood", "meet", "meet"])
            k = rng.choice([2, 2, 3]) if method == "meet" else rng.choice([1, 1, 2])
            seeds = rng.sample(hot if rng.random() < 0.8 else nodes, k)
            queries.append(
                {
                    "caller": caller,
                    "method": method,
                    "seeds": seeds,
                    "depth": rng.choice([1, 2, 3, 4, 5, 6, 7, None]),
                    "limit": rng.choice([None, None, None, 1, 2, 4, 7]),
                    "types": rng.choice([[], [], [], ["a"], ["a", "b"]]),
                    "not": rng.choice([[], [], [], ["c"]]),
                    "minimal": rng.random() < 0.3,
                }
            )
    return {
        "seed": seed,
        "dirs": dirs,
        "files": files,
        "edges": edges,
        "weights": weights,
        "deleted": deleted,
        "deleted_dirs": deleted_dirs,
        "grants": {"small": small, "big": big, "roady": roady, "team": team},
        "pub_posture": pub_posture,
        "deep_posture": rng.choice([None, "/r/x/y", "/h/k"]),
        "queries": queries,
    }


CALLERS = ("system", "small", "big", "roady", "gm", "anon")


def gen_queries(rng: random.Random, nodes: list[str], hub: bool) -> list[dict]:
    qs = []
    per = 10 if hub else 40
    for caller in CALLERS:
        for _ in range(per):
            method = rng.choice(["outbound", "inbound", "neighborhood", "meet"])
            if method == "meet":
                seeds = rng.sample(nodes, rng.choice([2, 2, 2, 3]))
            else:
                seeds = rng.sample(nodes, rng.choice([1, 1, 1, 2, 3]))
            qs.append(
                {
                    "caller": caller,
                    "method": method,
                    "seeds": seeds,
                    "depth": rng.choice([1, 2, 2, 3, 3, 4, 6, 7, None]),
                    "limit": rng.choice([None, None, None, 1, 2, 3, 5, 8]),
                    "types": rng.choice([[], [], ["a"], ["a", "b"], ["c"]]),
                    "not": rng.choice([[], [], [], ["c"], ["a"]]),
                    "minimal": rng.random() < 0.3,
                }
            )
    return qs


