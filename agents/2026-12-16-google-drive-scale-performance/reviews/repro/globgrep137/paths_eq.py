import posixpath, random
from vfs.paths import Path, ROOT, compute_parent_dir, split_path, parse_kind, extract_extension
from vfs.storage.backends.database.descent import ancestor_chain, targets_with_ancestors
rng = random.Random(3)
seg = lambda: "".join(rng.choice("ab.é_ %-日0") for _ in range(rng.randint(1, 5)))
bad = 0
cases = [Path("/")] + [Path("/" + "/".join(seg() for _ in range(rng.randint(1, 7)))) for _ in range(20000)]
for p in cases:
    d, n = posixpath.split(str(p))
    ref_dir = d or "/"
    if str(compute_parent_dir(p)) != ref_dir or tuple(split_path(p)) != (ref_dir, n) or p.name != n: bad += 1; print("split", p)
    chain, node = [], ref_dir
    while node != "/":
        chain.append(node); node = posixpath.split(node)[0] or "/"
    if [str(x) for x in ancestor_chain(p)] != chain[::-1]: bad += 1; print("chain", p)
    if type(compute_parent_dir(p)) is not Path or type(split_path(p).directory) is not Path: bad += 1
batch = rng.sample(cases, 500)
ref = {str(t) for t in batch} | {a for t in batch for a in [str(x) for x in ancestor_chain(t)]} | {"/"}
print("targets_with_ancestors equal:", targets_with_ancestors(batch) == ref, "mismatches:", bad)
