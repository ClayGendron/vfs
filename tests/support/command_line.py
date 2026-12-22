"""Helpers the tests of the vfs commands share: a clean environment and a record of each store's close."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import vfs.command_line

if TYPE_CHECKING:
    import pytest

    from vfs.base import AsyncVirtualFileSystem

VFS_ENV_KEYS = (
    "VFS_URL",
    "VFS_SCHEMA",
    "VFS_EMBEDDER",
    "VFS_JWT_ISSUER",
    "VFS_JWT_AUDIENCE",
    "VFS_JWT_PUBLIC_KEY_FILE",
    "VFS_JWT_LEEWAY",
    "VFS_PYTHON_IMAGE",
)


def clear_vfs_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove every ``VFS_*`` variable a command reads, so an ambient one never leaks into a test."""
    for key in VFS_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def track_closes(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    """Wrap the kernel every command opens so each records ``True`` when ``close()`` runs."""
    closed_flags: list[bool] = []
    real_router = vfs.command_line.kernel_from_url

    def spy_router_track_close(*args: Any, **kwargs: Any) -> AsyncVirtualFileSystem:
        fs = real_router(*args, **kwargs)
        orig_close = fs.close

        async def _tracked_close() -> None:
            closed_flags.append(True)
            await orig_close()

        monkeypatch.setattr(fs, "close", _tracked_close)
        return fs

    monkeypatch.setattr(vfs.command_line, "kernel_from_url", spy_router_track_close)
    return closed_flags
