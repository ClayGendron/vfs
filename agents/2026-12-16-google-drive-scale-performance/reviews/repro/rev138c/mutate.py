import shutil, sys, pathlib
src = pathlib.Path("/tmp/claude-0/s/369549116152/scratchpad/wt/pr138/src/vfs")
MUT = {
 "M1": ("storage/backends/database/roads.py", "past_open = case((child > open_stop, first_beneath(entry, \"everyone_level\", levels, child)), else_=false())", "past_open = false()"),
 "M2": ("storage/grants.py", "restated = union(union(self.unlabelled, self.widened), self.joined)", "restated = union(self.unlabelled, self.widened)"),
 "M3": ("storage/backends/database/rights.py", "        if subtract(rights.joined, rights.sealed):\n            return None\n", ""),
 "M4": ("storage/backends/database/ranges.py", "branches += _branches(entry, path, read.widened, profile, [ungranted, *others])", "branches += _branches(entry, path, read.widened, profile, [*others])"),
 "M5": ("storage/backends/database/roads.py", ".where(walk.c.n <= count)", ".where(walk.c.n < count)"),
 "FIX": ("storage/backends/database/roads.py", "past_own = case((child > own_stop,", "past_own = case((child.concat(_ZERO) > own_stop,"),
}
name = sys.argv[1]
dst = pathlib.Path(f"/tmp/claude-0/s/369549116152/scratchpad/agents/rev138c/mut_{name}/vfs")
if dst.parent.exists(): shutil.rmtree(dst.parent)
shutil.copytree(src, dst)
edits = [MUT[name]]
if name == "FIX":
    edits.append(("storage/backends/database/roads.py", "past_open = case((child > open_stop,", "past_open = case((child.concat(_ZERO) > open_stop,"))
for f, a, b in edits:
    p = dst / f; s = p.read_text(); assert s.count(a) == 1, (name, a); p.write_text(s.replace(a, b))
print("ok", dst.parent)
