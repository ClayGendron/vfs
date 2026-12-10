"""Probe 1: inspect environment packages, live signatures, lint ladder, and system cli refusal at 4cfbc4a."""

from __future__ import annotations

import asyncio
import importlib.util
import inspect
import tomllib
from pathlib import Path

from tests.lint.allowlist import UPWARD_IMPORT_ALLOWANCE
from tests.lint.test_code_shape import (
    ADAPTER_IMPORTERS,
    LAYERS,
    ImportEdge,
    _tree_modules,
    adapter_boundary_faults,
    import_edges,
    ladder_faults,
    ladder_shape_faults,
)
from vfs import (
    AsyncVirtualFileSystem,
    Authority,
    DatabaseStorage,
    InMemoryStorage,
    PostgresStorage,
    SQLiteStorage,
    VirtualFileSystem,
)
from vfs.embedding import (
    HashEmbeddingProvider,
    LangChainEmbeddingProvider,
    Model2VecEmbeddingProvider,
    OpenAIEmbeddingProvider,
)

REPO = Path(__file__).resolve().parents[3]


async def main() -> None:
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    print("=== 1. pyproject.toml dependencies ===")
    print("core:", pyproject["project"]["dependencies"])
    print("optional:", pyproject["project"]["optional-dependencies"])
    print("scripts:", pyproject["project"].get("scripts"))

    print("\n=== 2. Installed packages in .venv ===")
    for pkg in ("click", "typer", "mcp", "mcp_types", "jwt", "openai", "model2vec", "asyncpg", "psycopg", "uvicorn", "starlette"):
        spec = importlib.util.find_spec(pkg)
        print(f"  {pkg}: {'INSTALLED' if spec is not None else 'NOT installed'}")

    print("\n=== 3. Live constructor signatures ===")
    for cls in (
        SQLiteStorage,
        PostgresStorage,
        DatabaseStorage,
        InMemoryStorage,
        AsyncVirtualFileSystem,
        VirtualFileSystem,
        HashEmbeddingProvider,
        Model2VecEmbeddingProvider,
        OpenAIEmbeddingProvider,
        LangChainEmbeddingProvider,
    ):
        print(f"  {cls.__name__}{inspect.signature(cls.__init__)}")

    print("\n=== 4. Storage rebuild/refresh and AsyncVirtualFileSystem methods ===")
    print("  AsyncVirtualFileSystem has rebuild:", hasattr(AsyncVirtualFileSystem, "rebuild"))
    print("  AsyncVirtualFileSystem has refresh:", hasattr(AsyncVirtualFileSystem, "refresh"))
    print("  DatabaseStorage.rebuild:", inspect.signature(DatabaseStorage.rebuild))
    print("  DatabaseStorage.refresh:", inspect.signature(DatabaseStorage.refresh))

    print("\n=== 5. AsyncVirtualFileSystem.cli with Authority.system() ===")
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    try:
        res_sys = await fs.cli("echo hi", authority=Authority.system())
        print("  cli(Authority.system()):", {"success": res_sys.success, "exit_code": res_sys.exit_code, "errors": [(e.kind, e.message) for e in res_sys.errors]})
        res_anon = await fs.cli("echo hi", authority=Authority.anonymous())
        print("  cli(Authority.anonymous()):", {"success": res_anon.success, "exit_code": res_anon.exit_code, "stdout": res_anon.stdout})
    finally:
        await fs.close()

    print("\n=== 6. Layer ladder simulation for vfs.url, vfs.cli, vfs.mcp.__main__ ===")
    modules = _tree_modules() | {"vfs.url", "vfs.cli", "vfs.mcp.__main__"}
    # Insert vfs.url right above vfs.sync (before vfs.mcp), vfs.cli above vfs.mcp, vfs.mcp.__main__ above vfs.cli
    new_layers = []
    for rung in LAYERS:
        if rung == ("vfs.mcp",):
            new_layers.append(("vfs.url",))
            new_layers.append(rung)
            new_layers.append(("vfs.cli",))
            new_layers.append(("vfs.mcp.__main__",))
        else:
            new_layers.append(rung)
    new_layers_t = tuple(new_layers)
    shape_faults = ladder_shape_faults(modules, layers=new_layers_t)
    sim_edges = list(import_edges()) + [
        ImportEdge("vfs.url", "vfs.authority", "src/vfs/url.py", 1, False),
        ImportEdge("vfs.url", "vfs.base", "src/vfs/url.py", 2, False),
        ImportEdge("vfs.url", "vfs.embedding", "src/vfs/url.py", 3, False),
        ImportEdge("vfs.url", "vfs.storage.backends", "src/vfs/url.py", 4, False),
        ImportEdge("vfs.url", "vfs.storage.grants", "src/vfs/url.py", 5, False),
        ImportEdge("vfs.mcp", "vfs.url", "src/vfs/mcp/__init__.py", 1, False),
        ImportEdge("vfs.cli", "vfs.url", "src/vfs/cli.py", 1, False),
        ImportEdge("vfs.cli", "vfs.authority", "src/vfs/cli.py", 2, False),
        ImportEdge("vfs.cli", "vfs.base", "src/vfs/cli.py", 3, False),
        ImportEdge("vfs.cli", "vfs.paths", "src/vfs/cli.py", 4, False),
        ImportEdge("vfs.cli", "vfs.storage.protocol", "src/vfs/cli.py", 5, False),
        ImportEdge("vfs.cli", "vfs.mcp", "src/vfs/cli.py", 6, True),
        ImportEdge("vfs.mcp.__main__", "vfs.cli", "src/vfs/mcp/__main__.py", 1, False),
    ]
    l_faults = ladder_faults(sim_edges, allowance=UPWARD_IMPORT_ALLOWANCE, layers=new_layers_t)
    a_faults = adapter_boundary_faults(sim_edges)
    print("  shape_faults:", shape_faults)
    print("  ladder_faults:", l_faults)
    print("  adapter_boundary_faults:", a_faults)
    print("  ADAPTER_IMPORTERS:", sorted(ADAPTER_IMPORTERS))


if __name__ == "__main__":
    asyncio.run(main())
