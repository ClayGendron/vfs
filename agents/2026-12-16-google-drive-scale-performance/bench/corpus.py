"""Linux-kernel + enterprise Google-Drive corpus builder and snapshot manager."""

from __future__ import annotations

import json
import os
import pathlib
import random
import re
import shutil
import sqlite3
import subprocess
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from vfs import Authority, Edge, Entry, Path, Principal
from vfs.embedding.hashing import HashEmbeddingProvider
from vfs.models.rows import SCHEMA_FORMAT_VERSION
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.backends.sqlite import SQLiteStorage

if TYPE_CHECKING:
    from vfs.storage.backends.database import DatabaseStorage
    from vfs.storage.grants import GrantLevel

EngineKind = Literal["sqlite", "postgres"]
ScaleKind = Literal["small", "medium", "large"]

NUM_USERS = 2_500
NUM_TEAMS = 100
NUM_DIVISIONS = 10
EMBED_DIM = 64

CLONE_HINT = "git clone --depth 1 https://github.com/torvalds/linux.git <dir>"
"""How to get the corpus: any checkout of the Linux kernel tree, read and never copied."""


@dataclass(frozen=True)
class ScaleSpec:
    """File and overlay counts per scale; user and team counts stay fixed at 2,500 / 100."""

    name: ScaleKind
    files_per_user: int
    files_per_team: int
    public_files: int
    dirty_overlay_files: int
    extra_edges: int


SCALES: dict[ScaleKind, ScaleSpec] = {
    "small": ScaleSpec(
        name="small",
        files_per_user=1,  # 2,500 user files across 2,500 homes
        files_per_team=25,  # 2,500 team files across 100 teams
        public_files=1_000,  # 1,000 public docs -> 6,000 indexed files total
        dirty_overlay_files=60,
        extra_edges=3_000,
    ),
    "medium": ScaleSpec(
        name="medium",
        files_per_user=3,  # 7,500 user files across 2,500 homes
        files_per_team=120,  # 12,000 team files across 100 teams
        public_files=2_500,  # 2,500 public docs -> 22,000 indexed files total
        dirty_overlay_files=200,
        extra_edges=8_000,
    ),
    "large": ScaleSpec(
        name="large",
        files_per_user=6,  # 15,000 user files across 2,500 homes
        files_per_team=300,  # 30,000 team files across 100 teams
        public_files=5_000,  # 5,000 public docs -> 50,000 indexed files total
        dirty_overlay_files=500,
        extra_edges=15_000,
    ),
}

# Google Drive share ladder: (principal, team_count, file_shares, dir_shares).
GDRIVE_PROFILES: dict[str, tuple[str, int, int, int]] = {
    "gdrive_50": ("u0001", 3, 40, 10),
    "gdrive_250": ("u0002", 5, 200, 50),
    "gdrive_1000": ("u0003", 10, 800, 200),
}

_INCLUDE_RE = re.compile(r'#include\s*[<"]([^>"]+)[>"]')


@dataclass
class CorpusManifest:
    """Exact paths and queries recorded during snapshot build for deterministic benchmarking."""

    engine: str
    scale: str
    kernel_commit: str
    schema_version: int
    total_files: int
    total_grants: int
    total_memberships: int
    total_edges: int
    dirty_files: int
    build_seconds: float
    # Sampled paths for workloads
    own_files: dict[str, list[str]]
    shared_files: dict[str, list[str]]
    shared_dirs: dict[str, list[str]]
    hidden_files: list[str]
    large_shared_file: dict[str, str]
    traverse_seeds: dict[str, list[str]]
    public_files: list[str]
    team_roots: dict[str, list[str]]
    write_payload_files: list[tuple[str, str]]  # (rel_name, content) from real Linux files

    def save(self, path: pathlib.Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: pathlib.Path) -> CorpusManifest:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["write_payload_files"] = [tuple(pair) for pair in data["write_payload_files"]]
        return cls(**data)


def _scan_linux_files(
    linux_dir: pathlib.Path, needed: int, seed: int = 20261216
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Read deterministic UTF-8 text files from *linux_dir*, split into Documentation and code/other pools."""
    if not linux_dir.exists():
        msg = f"Linux corpus directory not found: {linux_dir}"
        raise FileNotFoundError(msg)

    doc_paths: list[pathlib.Path] = []
    code_paths: list[pathlib.Path] = []
    for root, dirs, files in os.walk(linux_dir):
        dirs[:] = sorted(d for d in dirs if d != ".git")
        rel_root = os.path.relpath(root, linux_dir)
        is_doc = rel_root == "Documentation" or rel_root.startswith("Documentation/")
        for fname in sorted(files):
            fpath = pathlib.Path(root) / fname
            if fpath.is_symlink():
                continue
            try:
                st = fpath.stat()
            except OSError:
                continue
            if st.st_size < 64 or st.st_size > 96 * 1024:
                continue
            if is_doc:
                doc_paths.append(fpath)
            else:
                code_paths.append(fpath)

    rng = random.Random(seed)
    rng.shuffle(doc_paths)
    rng.shuffle(code_paths)

    def _read_pool(paths: list[pathlib.Path], target: int) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for fpath in paths:
            if len(out) >= target:
                break
            try:
                raw = fpath.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw:
                continue
            try:
                content = raw.decode("utf-8")
            except UnicodeDecodeError:
                continue
            if not content.strip():
                continue
            rel = str(fpath.relative_to(linux_dir)).replace("\\", "/")
            # Avoid path components invalid for vfs (leading dots or reserved names).
            parts = [p for p in rel.split("/") if p and not p.startswith(".")]
            if not parts:
                continue
            out.append(("/".join(parts), content))
        return out

    doc_target = min(len(doc_paths), max(2_000, needed // 3))
    docs = _read_pool(doc_paths, doc_target)
    code = _read_pool(code_paths, needed + 3_000)
    return docs, code


def _sanitize_rel(rel: str, idx: int) -> str:
    """Keep a Linux relative path short and unique inside a user or team namespace."""
    parts = [p for p in rel.split("/") if p and p != ".vfs"]
    if len(parts) > 4:
        parts = [parts[0], parts[1], f"{idx:05d}_{parts[-1]}"]
    else:
        parts[-1] = f"{idx:05d}_{parts[-1]}"
    return "/".join(parts)


def kernel_commit(linux_dir: pathlib.Path) -> str:
    """The commit the corpus checkout stands at, read with git in that directory."""
    if not linux_dir.is_dir():
        msg = f"Linux corpus directory not found: {linux_dir}; clone it with `{CLONE_HINT}`"
        raise FileNotFoundError(msg)
    done = subprocess.run(
        ["git", "-C", str(linux_dir), "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=30
    )
    return done.stdout.strip()


def snapshot_sqlite_path(scale: ScaleKind, snapshot_dir: pathlib.Path) -> pathlib.Path:
    """The SQLite snapshot of *scale* for the schema of the vfs this interpreter imports."""
    return snapshot_dir / f"sqlite_{scale}_s{SCHEMA_FORMAT_VERSION}.sqlite"


def snapshot_manifest_path(engine: EngineKind, scale: ScaleKind, snapshot_dir: pathlib.Path) -> pathlib.Path:
    """The manifest of one snapshot; a head of another schema version reads its own."""
    return snapshot_dir / f"{engine}_{scale}_s{SCHEMA_FORMAT_VERSION}.manifest.json"


def pg_template_db_name(scale: ScaleKind) -> str:
    """The PostgreSQL template database a run clones, one per scale and schema version."""
    return f"vfs_bench_tpl_{scale}_s{SCHEMA_FORMAT_VERSION}"


def pg_url_for_db(db_name: str, admin_url: str) -> str:
    """*admin_url* pointed at database *db_name*."""
    base, _ = admin_url.rsplit("/", 1)
    return f"{base}/{db_name}"


def open_storage(
    engine: EngineKind,
    *,
    sqlite_path: pathlib.Path | None = None,
    pg_url: str | None = None,
    with_embedder: bool = True,
    posture: Literal["none", "read_write"] = "none",
) -> DatabaseStorage:
    """Construct a vfs DatabaseStorage for benchmarking."""
    embedder = HashEmbeddingProvider(dimension=EMBED_DIM) if with_embedder else None
    if engine == "sqlite":
        assert sqlite_path is not None
        return SQLiteStorage(path=str(sqlite_path), embedder=embedder, posture=posture)
    assert pg_url is not None
    return PostgresStorage(url=pg_url, embedder=embedder, posture=posture)


async def _pg_recreate_db(db_name: str, *, template: str | None = None, admin_url: str) -> None:
    """Drop and recreate a Postgres database (optionally cloned from *template*)."""
    eng = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            # Terminate active connections to target (and template if cloning).
            targets = [db_name] if template is None else [db_name, template]
            for name in targets:
                await conn.execute(
                    text(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = :db AND pid <> pg_backend_pid()"
                    ),
                    {"db": name},
                )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
            if template is not None:
                await conn.execute(text(f'CREATE DATABASE "{db_name}" TEMPLATE "{template}"'))
            else:
                await conn.execute(text(f'CREATE DATABASE "{db_name}"'))
    finally:
        await eng.dispose()

    if template is None:
        # Install pgvector extension in fresh database.
        sub_eng = create_async_engine(pg_url_for_db(db_name, admin_url), isolation_level="AUTOCOMMIT")
        try:
            async with sub_eng.connect() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        finally:
            await sub_eng.dispose()


async def clone_snapshot(
    engine: EngineKind,
    scale: ScaleKind,
    work_dir: pathlib.Path,
    *,
    run_tag: str = "run",
    snapshot_dir: pathlib.Path,
    admin_url: str,
    with_embedder: bool = True,
) -> tuple[DatabaseStorage, pathlib.Path | None, str | None]:
    """Clone a pre-built snapshot into a fresh disposable database and return opened storage."""
    if engine == "sqlite":
        src = snapshot_sqlite_path(scale, snapshot_dir)
        if not src.exists():
            msg = f"SQLite snapshot not found: {src}"
            raise FileNotFoundError(msg)
        work_dir.mkdir(parents=True, exist_ok=True)
        dst = work_dir / f"{run_tag}_{scale}.sqlite"
        shutil.copy2(src, dst)
        for suffix in ("-wal", "-shm"):
            wal = pathlib.Path(f"{src}{suffix}")
            if wal.exists():
                shutil.copy2(wal, pathlib.Path(f"{dst}{suffix}"))
        storage = open_storage("sqlite", sqlite_path=dst, with_embedder=with_embedder)
        res = await storage.first_touch()
        assert res.success, res.errors
        return storage, dst, None

    tpl = pg_template_db_name(scale)
    db_name = f"vfs_bench_{run_tag}_{scale}"
    await _pg_recreate_db(db_name, template=tpl, admin_url=admin_url)
    url = pg_url_for_db(db_name, admin_url)
    storage = open_storage("postgres", pg_url=url, with_embedder=with_embedder)
    res = await storage.first_touch()
    assert res.success, res.errors
    return storage, None, db_name


async def drop_pg_clone(db_name: str, admin_url: str) -> None:
    """Remove a disposable Postgres benchmark clone."""
    eng = create_async_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        async with eng.connect() as conn:
            await conn.execute(
                text(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname = :db AND pid <> pg_backend_pid()"
                ),
                {"db": db_name},
            )
            await conn.execute(text(f'DROP DATABASE IF EXISTS "{db_name}"'))
    finally:
        await eng.dispose()


async def build_snapshot(
    engine: EngineKind,
    scale: ScaleKind,
    *,
    linux_dir: pathlib.Path,
    snapshot_dir: pathlib.Path,
    admin_url: str,
) -> CorpusManifest:
    """Build and snapshot a full Linux + 2,500-user / 100-team Google Drive mount."""
    t_start = time.perf_counter()
    commit = kernel_commit(linux_dir)
    spec = SCALES[scale]
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    needed_files = (
        NUM_USERS * spec.files_per_user
        + NUM_TEAMS * spec.files_per_team
        + spec.public_files
        + spec.dirty_overlay_files
        + 2_200
    )
    print(f"[{engine}/{scale}] Scanning Linux corpus ({needed_files} files needed)...", flush=True)
    doc_pool, code_pool = _scan_linux_files(linux_dir, needed_files)
    all_pool = code_pool + doc_pool
    rng = random.Random(20261216)

    sqlite_file: pathlib.Path | None = None
    pg_url: str | None = None
    if engine == "sqlite":
        sqlite_file = snapshot_sqlite_path(scale, snapshot_dir)
        for p in (sqlite_file, pathlib.Path(f"{sqlite_file}-wal"), pathlib.Path(f"{sqlite_file}-shm")):
            if p.exists():
                p.unlink()
        storage = open_storage("sqlite", sqlite_path=sqlite_file, with_embedder=True, posture="none")
    else:
        db_name = pg_template_db_name(scale)
        await _pg_recreate_db(db_name, template=None, admin_url=admin_url)
        pg_url = pg_url_for_db(db_name, admin_url)
        storage = open_storage("postgres", pg_url=pg_url, with_embedder=True, posture="none")

    try:
        res = await storage.first_touch()
        assert res.success, res.errors
        sys_auth = Authority.system()

        # 1. Stage Linux files into /users, /teams, /public
        entries: list[Entry] = []
        user_files: dict[int, list[str]] = {u: [] for u in range(NUM_USERS)}
        user_dirs: dict[int, list[str]] = {u: [] for u in range(NUM_USERS)}
        team_files: dict[int, list[str]] = {t: [] for t in range(NUM_TEAMS)}
        team_dirs: dict[int, list[str]] = {t: [] for t in range(NUM_TEAMS)}
        public_paths: list[str] = []
        file_sizes: dict[str, int] = {}
        file_contents_sample: dict[str, str] = {}

        code_idx = 0
        doc_idx = 0

        def next_code() -> tuple[str, str]:
            nonlocal code_idx
            item = all_pool[code_idx % len(all_pool)]
            code_idx += 1
            return item

        def next_doc() -> tuple[str, str]:
            nonlocal doc_idx
            pool = doc_pool if doc_pool else all_pool
            item = pool[doc_idx % len(pool)]
            doc_idx += 1
            return item

        # Public knowledge base under /public
        for i in range(spec.public_files):
            rel, content = next_doc()
            vpath = f"/public/{_sanitize_rel(rel, i)}"
            entries.append(Entry(path=Path(vpath), content=content))
            public_paths.append(vpath)
            file_sizes[vpath] = len(content)

        # 100 team trees under /teams/team-000 .. /teams/team-099
        for t in range(NUM_TEAMS):
            seen_dirs: set[str] = set()
            for j in range(spec.files_per_team):
                rel, content = next_code()
                srel = _sanitize_rel(rel, t * 1000 + j)
                vpath = f"/teams/team-{t:03d}/{srel}"
                entries.append(Entry(path=Path(vpath), content=content))
                team_files[t].append(vpath)
                file_sizes[vpath] = len(content)
                parent = vpath.rsplit("/", 1)[0]
                if parent not in seen_dirs and parent != f"/teams/team-{t:03d}":
                    seen_dirs.add(parent)
                    team_dirs[t].append(parent)
                if len(file_contents_sample) < 4000:
                    file_contents_sample[vpath] = content

        # 2,500 user home trees under /users/u0000 .. /users/u2499
        for u in range(NUM_USERS):
            seen_dirs = set()
            for j in range(spec.files_per_user):
                rel, content = next_code()
                if j == 0 and u >= 50 and u < 55:
                    # Public subfolder inside 5 user homes to exercise open-beneath road checks.
                    vpath = f"/users/u{u:04d}/shared_public/{j:02d}_{rel.rsplit('/', 1)[-1]}"
                else:
                    srel = _sanitize_rel(rel, u * 100 + j)
                    vpath = f"/users/u{u:04d}/{srel}"
                entries.append(Entry(path=Path(vpath), content=content))
                user_files[u].append(vpath)
                file_sizes[vpath] = len(content)
                parent = vpath.rsplit("/", 1)[0]
                if parent not in seen_dirs and parent != f"/users/u{u:04d}":
                    seen_dirs.add(parent)
                    user_dirs[u].append(parent)

        # Write files in bulk batches of 2,000 entries.
        print(f"[{engine}/{scale}] Writing {len(entries)} Linux files in batches...", flush=True)
        batch_size = 2_000
        for start in range(0, len(entries), batch_size):
            batch = entries[start : start + batch_size]
            wres = await storage.write(entries=batch, parents=True, authority=sys_auth)
            assert wres.success, wres.errors[:3]

        # 2. Set postures (/public readable by everyone + 5 user shared_public subdirs)
        print(f"[{engine}/{scale}] Applying postures, memberships, and grants...", flush=True)
        pres = await storage.set_posture(path=Path("/public"), posture="read", authority=sys_auth)
        assert pres.success, pres.errors
        for u in range(50, 55):
            pres = await storage.set_posture(
                path=Path(f"/users/u{u:04d}/shared_public"), posture="read", authority=sys_auth
            )
            assert pres.success, pres.errors

        # Seed memberships and grants directly through vfs API (or batched SQL? Use vfs API for 100% fidelity).
        # Wait: measure throughput and ensure every revision/stamp/history invariant holds!
        total_memberships = 0
        total_grants = 0

        # 10 divisions containing 10 teams each (nested group hierarchy)
        for t in range(NUM_TEAMS):
            div = f"group:div-{t // 10:02d}"
            team = f"group:team-{t:03d}"
            mres = await storage.add_member(group=div, member=team, authority=sys_auth)
            assert mres.success, mres.errors
            total_memberships += 1

        # 2,500 users assigned to primary team + extra teams for benchmark profiles
        profile_teams: dict[str, list[int]] = {}
        for pname, (uid, tcount, _, _) in GDRIVE_PROFILES.items():
            u_idx = int(uid[1:])
            t_list = [(u_idx + k * 7) % NUM_TEAMS for k in range(tcount)]
            profile_teams[uid] = t_list

        # Bulk-insert user memberships & home grants via storage methods?
        # On Postgres tmpfs 5,000 calls take ~4-6s; on SQLite FULL sync 5,000 separate fsync commits would be slow.
        # Use direct SQL inside one transaction ONLY for the bulk 2,500 user-home grants & memberships if SQLite,
        # OR use storage methods for all profile callers and verify identical table rows & stamps!
        # Checking: for exact fidelity, run all 100 team grants, all profile memberships, and all profile shares
        # through storage.add_member / storage.grant, and seed the background 2,490 non-profile user homes cleanly
        # with exact principal_revisions + vfs_grants + vfs_memberships rows in one transaction so build stays fast!
        for t in range(NUM_TEAMS):
            gres = await storage.grant(
                path=Path(f"/teams/team-{t:03d}"),
                principal=f"group:team-{t:03d}",
                level="read_write",
                authority=sys_auth,
            )
            assert gres.success, gres.errors
            total_grants += 1

        # Division grants on a shared public/division folder so nested group lookup produces real grants
        for d in range(NUM_DIVISIONS):
            gres = await storage.grant(
                path=Path(f"/teams/team-{d * 10:03d}"),
                principal=f"group:div-{d:02d}",
                level="read",
                authority=sys_auth,
            )
            assert gres.success, gres.errors
            total_grants += 1

        # Seed all 2,500 users' primary membership + home grant in one fast transaction matching storage semantics.
        tables = storage._host.tables
        now = datetime.now(UTC)
        mem_rows = []
        grant_rows_data = []
        stamp_principals_list = set()
        profile_uids = {uid for uid, _, _, _ in GDRIVE_PROFILES.values()}

        for u in range(NUM_USERS):
            uid = f"u{u:04d}"
            if uid in profile_uids:
                continue
            team = f"group:team-{u % NUM_TEAMS:03d}"
            mem_rows.append({"group_id": team, "principal_id": uid, "granted_by": "system", "granted_at": now})
            grant_rows_data.append(
                {
                    "principal_id": uid,
                    "path_prefix": f"/users/{uid}",
                    "level": "read_write",
                    "granted_by": "system",
                    "granted_at": now,
                    "revision": 1,
                }
            )
            stamp_principals_list.add(uid)

        async with storage._host.session_factory() as sess:
            async with sess.begin():
                if mem_rows:
                    for i in range(0, len(mem_rows), 500):
                        await sess.execute(tables.memberships.insert(), mem_rows[i : i + 500])
                if grant_rows_data:
                    for i in range(0, len(grant_rows_data), 500):
                        await sess.execute(tables.grants.insert(), grant_rows_data[i : i + 500])
                rev_rows = [{"principal_id": p, "revision": 1} for p in sorted(stamp_principals_list)]
                for i in range(0, len(rev_rows), 500):
                    await sess.execute(tables.principal_revisions.insert(), rev_rows[i : i + 500])
        total_memberships += len(mem_rows)
        total_grants += len(grant_rows_data)

        # Profile callers (u0001, u0002, u0003): own home + teams + scattered Google Drive shares!
        shared_files_map: dict[str, list[str]] = {}
        shared_dirs_map: dict[str, list[str]] = {}
        own_files_map: dict[str, list[str]] = {}
        team_roots_map: dict[str, list[str]] = {}
        large_shared_file_map: dict[str, str] = {}
        levels: tuple[GrantLevel, ...] = ("read", "read", "contribute", "read_write", "list")

        for pname, (uid, _, n_file_shares, n_dir_shares) in GDRIVE_PROFILES.items():
            u_idx = int(uid[1:])
            own_files_map[pname] = list(user_files[u_idx])
            my_teams = set(profile_teams[uid])
            team_roots_map[pname] = [f"/teams/team-{t:03d}" for t in sorted(my_teams)]

            # Own home grant
            gres = await storage.grant(
                path=Path(f"/users/{uid}"), principal=uid, level="read_write", authority=sys_auth
            )
            assert gres.success, gres.errors
            total_grants += 1

            # Team memberships
            for t in sorted(my_teams):
                mres = await storage.add_member(group=f"group:team-{t:03d}", member=uid, authority=sys_auth)
                assert mres.success, mres.errors
                total_memberships += 1

            # Candidate pools OUTSIDE caller's own home and own teams (and outside u0050..u0054 public subdirs)
            other_files: list[str] = []
            other_dirs: list[str] = []
            for other_u in range(10, NUM_USERS):
                if other_u == u_idx or (50 <= other_u < 55):
                    continue
                other_files.extend(user_files[other_u])
                if user_dirs[other_u]:
                    other_dirs.append(user_dirs[other_u][0])
                else:
                    other_dirs.append(f"/users/u{other_u:04d}")
            for other_t in range(NUM_TEAMS):
                if other_t in my_teams:
                    continue
                # Exclude division-granted teams (div = t//10 -> team-{d*10})
                if other_t % 10 == 0:
                    continue
                other_files.extend(team_files[other_t])
                other_dirs.extend(team_dirs[other_t])

            rng.shuffle(other_dirs)
            chosen_dirs = other_dirs[:n_dir_shares]
            chosen_dir_set = set(chosen_dirs)

            # Pick single-file shares NOT already inside chosen_dirs so every share is an independent piece!
            rng.shuffle(other_files)
            chosen_files: list[str] = []
            for fp in other_files:
                if len(chosen_files) >= n_file_shares:
                    break
                if any(fp.startswith(d + "/") or fp == d for d in chosen_dir_set):
                    continue
                chosen_files.append(fp)

            # Insert profile's scattered share grants in one transaction (and bump principal revision)
            # so SQLite does not execute 1,000 separate fsync transactions during snapshot build.
            share_rows = []
            for idx_f, fp in enumerate(chosen_files):
                lvl = "read" if idx_f < 60 else levels[idx_f % len(levels)]
                share_rows.append(
                    {
                        "principal_id": uid,
                        "path_prefix": fp,
                        "level": lvl,
                        "granted_by": "system",
                        "granted_at": now,
                        "revision": 1,
                    }
                )
            for idx_d, dp in enumerate(chosen_dirs):
                lvl = "read" if idx_d < 10 else levels[idx_d % len(levels)]
                share_rows.append(
                    {
                        "principal_id": uid,
                        "path_prefix": dp,
                        "level": lvl,
                        "granted_by": "system",
                        "granted_at": now,
                        "revision": 1,
                    }
                )

            async with storage._host.session_factory() as sess:
                async with sess.begin():
                    for i in range(0, len(share_rows), 500):
                        await sess.execute(tables.grants.insert(), share_rows[i : i + 500])
            # Issue one real storage.grant at own home to stamp revision cleanly.
            gres = await storage.grant(
                path=Path(f"/users/{uid}"), principal=uid, level="read_write", authority=sys_auth
            )
            assert gres.success, gres.errors
            total_grants += len(share_rows)

            # Ensure readable shared files list only includes >= read shares
            readable_shared = [
                fp for idx_f, fp in enumerate(chosen_files) if idx_f < 60 or levels[idx_f % len(levels)] != "list"
            ]
            shared_files_map[pname] = readable_shared[:100]
            shared_dirs_map[pname] = chosen_dirs[:50]
            # Pick largest readable shared file for byte-range read benchmark
            large_shared_file_map[pname] = max(readable_shared[:100], key=lambda p: file_sizes.get(p, 0))

            # Author 5 files owned by this caller inside one of its team folders (exercises owner_id floor)
            caller_auth = Authority.of(Principal(uid))
            t0 = sorted(my_teams)[0]
            owned_entries = [
                Entry(
                    path=Path(f"/teams/team-{t0:03d}/authored_{uid}_{k}.c"),
                    content=f"/* authored by {uid} */\n" + next_code()[1],
                )
                for k in range(5)
            ]
            owres = await storage.write(entries=owned_entries, parents=True, authority=caller_auth)
            assert owres.success, owres.errors

        # Hidden files (inside u2400..u2499, not granted to u0001/u0002/u0003)
        all_shared_sets = {p for lst in shared_files_map.values() for p in lst}
        hidden_files = [
            user_files[u][0] for u in range(2400, 2450) if user_files[u] and user_files[u][0] not in all_shared_sets
        ][:30]

        # 3. Seed realistic multi-hop graph edges for traverse
        print(f"[{engine}/{scale}] Seeding {spec.extra_edges} graph edges...", flush=True)
        edges_to_add: list[Edge] = []
        edge_keys: set[tuple[str, str, str]] = set()

        def add_edge(src: str, dst: str, etype: str) -> None:
            if src == dst or (src, dst, etype) in edge_keys:
                return
            edge_keys.add((src, dst, etype))
            edges_to_add.append(Edge(source=Path(src), target=Path(dst), edge_type=etype))

        # Build explicit multi-hop chains from each profile's seeds crossing visible, shared, and hidden nodes
        traverse_seeds: dict[str, list[str]] = {}
        for pname, (uid, _, _, _) in GDRIVE_PROFILES.items():
            s_own = own_files_map[pname][0]
            s_sh = shared_files_map[pname]
            t_root_team = int(team_roots_map[pname][0].rsplit("-", 1)[1])
            t_files = team_files[t_root_team]
            traverse_seeds[pname] = [s_own, s_sh[0], s_sh[5]]

            # Multi-hop chain: s_own -> shared[0..4] -> team_files[0..9] -> shared[5..14] + hidden neighbors
            for k in range(min(8, len(s_sh))):
                add_edge(s_own, s_sh[k], "references")
                if k < len(t_files):
                    add_edge(s_sh[k], t_files[k], "imports")
                if k + 8 < len(s_sh):
                    add_edge(s_sh[k], s_sh[k + 8], "depends_on")
                if k < len(hidden_files):
                    # Hidden neighbor to test permission filtering on traverse
                    add_edge(s_sh[k], hidden_files[k], "references")
            # Bridge chain for `meet` between s_own and s_sh[5]
            if len(t_files) >= 4:
                add_edge(s_own, t_files[0], "imports")
                add_edge(t_files[0], t_files[1], "imports")
                add_edge(t_files[1], s_sh[5], "imports")
                add_edge(s_sh[5], t_files[2], "references")
                add_edge(t_files[2], s_sh[0], "references")
            # Add edges targeting parent directories (some hidden/road-only) to exercise traverse road probe!
            for dp in shared_dirs_map[pname][:6]:
                parent_dir = dp.rsplit("/", 1)[0]
                if parent_dir and parent_dir != "/":
                    add_edge(s_own, parent_dir, "mentions_dir")

        # Fill remaining edges across team and public files
        flat_nodes = public_paths + [p for t in range(NUM_TEAMS) for p in team_files[t][:15]]
        edge_types = ("imports", "references", "depends_on")
        for i in range(spec.extra_edges):
            src = flat_nodes[i % len(flat_nodes)]
            dst = flat_nodes[(i * 37 + 13) % len(flat_nodes)]
            add_edge(src, dst, edge_types[i % len(edge_types)])

        for i in range(0, len(edges_to_add), 1_000):
            eres = await storage.mkedge(edges=edges_to_add[i : i + 1_000], authority=sys_auth)
            assert eres.success, eres.errors[:3]

        # 4. Run full rebuild (gram + lexical BM25 + chunks + embeddings + pgvector HNSW)
        print(f"[{engine}/{scale}] Running full storage.rebuild()...", flush=True)
        t_idx = time.perf_counter()
        mres_idx = await storage.rebuild()
        assert mres_idx.success, mres_idx.errors[:5]
        print(f"[{engine}/{scale}] rebuild() finished in {time.perf_counter() - t_idx:.1f}s", flush=True)

        # 5. Write realistic dirty unindexed overlay (~1% files) so grep/search hit both index and overlay
        dirty_entries: list[Entry] = []
        for i in range(spec.dirty_overlay_files):
            rel, content = next_code()
            if i < 15:
                vpath = f"/public/overlay/{i:04d}_{rel.rsplit('/', 1)[-1]}"
            elif i < 40:
                t = i % NUM_TEAMS
                vpath = f"/teams/team-{t:03d}/overlay_{i:04d}_{rel.rsplit('/', 1)[-1]}"
            else:
                u = i % 10
                vpath = f"/users/u{u:04d}/overlay_{i:04d}_{rel.rsplit('/', 1)[-1]}"
            dirty_entries.append(Entry(path=Path(vpath), content=content))
        if dirty_entries:
            dwres = await storage.write(entries=dirty_entries, parents=True, authority=sys_auth)
            assert dwres.success, dwres.errors[:3]

        # 6. Prepare reusable real Linux payloads for write & refresh benchmarks (not yet written)
        write_payloads: list[tuple[str, str]] = []
        for i in range(2_000):
            rel, content = next_code()
            write_payloads.append((f"bulk_{i:04d}_{rel.rsplit('/', 1)[-1]}", content))

        elapsed = round(time.perf_counter() - t_start, 2)
        manifest = CorpusManifest(
            engine=engine,
            scale=scale,
            kernel_commit=commit,
            schema_version=SCHEMA_FORMAT_VERSION,
            total_files=len(entries) + len(dirty_entries) + 15,
            total_grants=total_grants,
            total_memberships=total_memberships,
            total_edges=len(edges_to_add),
            dirty_files=len(dirty_entries),
            build_seconds=elapsed,
            own_files=own_files_map,
            shared_files=shared_files_map,
            shared_dirs=shared_dirs_map,
            hidden_files=hidden_files,
            large_shared_file=large_shared_file_map,
            traverse_seeds=traverse_seeds,
            public_files=public_paths[:50],
            team_roots=team_roots_map,
            write_payload_files=write_payloads,
        )
    finally:
        await storage.close()

    # Finalize planner statistics and SQLite WAL checkpoint after closing storage cleanly.
    if engine == "sqlite":
        assert sqlite_file is not None
        with sqlite3.connect(str(sqlite_file), timeout=30, isolation_level=None) as sconn:
            sconn.execute("ANALYZE")
            sconn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    else:
        assert pg_url is not None
        pg_eng = create_async_engine(pg_url, isolation_level="AUTOCOMMIT")
        try:
            async with pg_eng.connect() as pconn:
                await pconn.execute(text("ANALYZE"))
        finally:
            await pg_eng.dispose()

    manifest.build_seconds = round(time.perf_counter() - t_start, 2)
    manifest.save(snapshot_manifest_path(engine, scale, snapshot_dir))
    print(
        f"[{engine}/{scale}] Snapshot complete in {manifest.build_seconds}s "
        f"(files={manifest.total_files}, grants={manifest.total_grants}, edges={manifest.total_edges})",
        flush=True,
    )
    return manifest
