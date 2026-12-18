"""What M6 (two arms on the generic floor) would compile to: a 64-subject view, a full chunk, both directions."""
from sqlalchemy.dialects.sqlite import aiosqlite as sq_aio
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import traverse as T
from vfs.storage.backends.database.dialects import GENERIC, membership_budget
from vfs.storage.backends.database.rights import Resolution, Visibility
from vfs.storage.grants import OwnerArm, Rights, cover
from tests.support.vids import TEST_MINT
tables = build_vfs_tables(); cap = 32_766
mb = membership_budget(GENERIC, cap)
arms = tuple(OwnerArm(f"g{s:02d}", tuple(f"/s{s:02d}/p{k}" for k in range(8))) for s in range(64))
view = Visibility(Resolution({"list": Rights("list", cover("/grant"), arms)}), "list", tables, GENERIC, mb, cap)
site = T.Site(tables, GENERIC, mb, mint=TEST_MINT)
req = T.GraphRequest("neighborhood", 1, (), (), False, None, frozenset({"path", "kind"}))
extra = view.filter_binds(include_directories=True)
cols = [tables.entry.c.entry_id, tables.entry.c.path, tables.entry.c.kind]
print("generic mb", mb, "extra", extra, "arms_together", T.arms_together(site, req, extra_binds=extra))
chunk = T.frontier_budget(site, req, extra_binds=extra, arms=2)
stmts, folded = T._hop_statements(site, req, ("outbound", "inbound"), [f"i{n}" for n in range(chunk)], cols, view)
c = stmts[0].compile(dialect=sq_aio.dialect(), compile_kwargs={"render_postcompile": True})
print("M6 shape: statements", len(stmts), "folded", folded, "chunk", chunk, "wire binds", len(c.positiontup), "cap", cap)
