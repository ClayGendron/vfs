"""Protocol-checked verb dispatch against a :class:`~vfs.storage.StorageBackend`."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, assert_never

from vfs.paths import ROOT
from vfs.results import ErrorKind, Outcome, ResultError, classified
from vfs.storage.protocol import (
    StorageBackend,
    SupportsAcceptBody,
    SupportsExec,
    SupportsGrants,
    SupportsHistory,
    SupportsModes,
    SupportsMutation,
    SupportsPatternSearch,
    SupportsRankedSearch,
    SupportsTraversal,
    TransportError,
)
from vfs.storage.slicing import read_through

if TYPE_CHECKING:
    from vfs.authority import Authority
    from vfs.ops import Op


async def dispatch_storage(
    storage: StorageBackend, op: Op, authority: Authority, kwargs: dict[str, Any]
) -> Outcome | ResultError:
    """Await the method of ``storage`` that carries out ``op``, and return its answer.

    The error is returned alone where no method answered: the storage lacks it, or the transport failed.
    """
    try:
        match op:
            case "read":
                return await read_through(storage, authority, kwargs)
            case "stat":
                return await storage.stat(authority=authority, **kwargs)
            case "versions":
                if not isinstance(storage, SupportsHistory):
                    return _backend_unsupported(op)
                return await storage.versions(authority=authority, **kwargs)
            case "ls":
                return await storage.ls(authority=authority, **kwargs)
            case "tree":
                return await storage.tree(authority=authority, **kwargs)
            case "glob":
                if not isinstance(storage, SupportsPatternSearch):
                    return _backend_unsupported(op)
                return await storage.glob(authority=authority, **kwargs)
            case "grep":
                if not isinstance(storage, SupportsPatternSearch):
                    return _backend_unsupported(op)
                return await storage.grep(authority=authority, **kwargs)
            case "search":
                if not isinstance(storage, SupportsRankedSearch):
                    return _backend_unsupported(op)
                return await storage.search(authority=authority, **kwargs)
            case "write":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.write(authority=authority, **kwargs)
            case "edit":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.edit(authority=authority, **kwargs)
            case "delete":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.delete(authority=authority, **kwargs)
            case "restore":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.restore(authority=authority, **kwargs)
            case "destroy":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.destroy(authority=authority, **kwargs)
            case "accept_body":
                if not isinstance(storage, SupportsAcceptBody):
                    return _backend_unsupported(op)
                return await storage.accept_body(authority=authority, **kwargs)
            case "mkdir":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.mkdir(authority=authority, **kwargs)
            case "move":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.move(authority=authority, **kwargs)
            case "copy":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.copy(authority=authority, **kwargs)
            case "chmod":
                if not isinstance(storage, SupportsModes):
                    return _backend_unsupported(op)
                return await storage.chmod(authority=authority, **kwargs)
            case "traverse":
                if not isinstance(storage, SupportsTraversal):
                    return _backend_unsupported(op)
                return await storage.traverse(authority=authority, **kwargs)
            case "mkedge":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.mkedge(authority=authority, **kwargs)
            case "rmedge":
                if not isinstance(storage, SupportsMutation):
                    return _backend_unsupported(op)
                return await storage.rmedge(authority=authority, **kwargs)
            case "exec":
                if not isinstance(storage, SupportsExec):
                    return _backend_unsupported(op)
                return await storage.exec(authority=authority, **kwargs)
            case "grant":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.grant(authority=authority, **kwargs)
            case "revoke":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.revoke(authority=authority, **kwargs)
            case "grants":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.grants(authority=authority, **kwargs)
            case "set_posture":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.set_posture(authority=authority, **kwargs)
            case "add_member":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.add_member(authority=authority, **kwargs)
            case "remove_member":
                if not isinstance(storage, SupportsGrants):
                    return _backend_unsupported(op)
                return await storage.remove_member(authority=authority, **kwargs)
            case _:
                assert_never(op)
    except TransportError as exc:
        return classified(ErrorKind.backend_unavailable, ROOT, detail=f"the transport failed: {exc}")


def _backend_unsupported(op: Op) -> ResultError:
    """Return the ``unsupported`` error for a storage that lacks the methods ``op`` needs.

    The error names the root of the mount as the storage sees it, and the mount's path is put
    in front of it on the way out.
    """
    return classified(ErrorKind.unsupported, ROOT, detail=f"the storage does not implement {op!r}")
