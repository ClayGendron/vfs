"""What `vfs serve --embedder langchain:<factory>` says for each way a factory can fail, by the table decided.

The resolver below is the shape of the decision. It is put in the place of `embedder_from_spec` and reached
through the product's own `open_kernel`, so the exit line is the one a command prints.
"""

from __future__ import annotations

import importlib
import inspect
import io
import sys
import tempfile
from pathlib import Path

from vfs import command_line, url
from vfs.embedding import EmbeddingProvider

FORM = "langchain:<module>.<factory>"


def missing_name(exc: ImportError) -> str:
    cause = exc.__cause__
    name = exc.name or (cause.name if isinstance(cause, ImportError) else None)
    return f": the import of {name!r} failed" if name else ""


def resolve(spec: str) -> EmbeddingProvider:
    dotted = spec.partition(":")[2].strip()
    module_name, _, attribute = dotted.rpartition(".")
    if not module_name or not all(part.isidentifier() for part in dotted.split(".")):
        raise ValueError(f"invalid embedder factory {dotted!r}: expected '{FORM}'")
    try:
        factory = getattr(importlib.import_module(module_name), attribute, None)
    except ModuleNotFoundError as exc:
        if exc.name == module_name or module_name.startswith(f"{exc.name}."):
            msg = f"embedder module {module_name!r} was not found: install it or put its folder on PYTHONPATH"
        else:
            msg = f"embedder module {module_name!r} could not be imported{missing_name(exc)}"
        raise ImportError(msg) from exc
    except ImportError as exc:
        raise ImportError(f"embedder module {module_name!r} could not be imported{missing_name(exc)}") from exc
    except Exception as exc:
        raise ValueError(f"embedder module {module_name!r} raised {type(exc).__name__} when imported") from exc
    if not callable(factory):
        raise ValueError(f"module {module_name!r} has no callable {attribute!r}")
    try:
        provider = factory()
    except ImportError as exc:
        raise ImportError(f"embedder factory {dotted!r} could not import what it needs{missing_name(exc)}") from exc
    except Exception as exc:
        raise ValueError(f"embedder factory {dotted!r} raised {type(exc).__name__}") from exc
    if not isinstance(provider, EmbeddingProvider):
        if inspect.iscoroutine(provider):
            provider.close()
        kind = type(provider).__name__
        raise ValueError(f"embedder factory {dotted!r} returned {kind}: wrap it in LangChainEmbeddingProvider")
    return provider


BODIES = {
    "acme_good": "from vfs.embedding import HashEmbeddingProvider as make",
    "acme_key": "import os\nKEY = os.environ['ACME_KEY']",
    "acme_syntax": "def make(:\n",
    "acme_value": "raise ValueError('bad token sk-123')",
    "acme_two_lines": "raise ImportError('one\\ntwo sk-123')",
    "acme_needs": "import acme_not_installed",
    "acme_name": "from json import acme_absent",
    "acme_lazy": "def __getattr__(name):\n    raise KeyError(name)",
    "acme_none": "make = 3",
    "acme_raises": "def make():\n    raise RuntimeError('sk-123')",
    "acme_extra": "def make():\n    try:\n        import acme_not_installed\n    except ImportError as exc:\n        raise ImportError('install acme[x]') from exc",
    "acme_async": "async def make():\n    pass",
    "acme_bare": "def make():\n    return object()",
}


def ask(spec: str) -> str:
    stderr = io.StringIO()
    options = command_line.StorageArgs(url=None, schema=None, embedder=spec, posture="none")
    try:
        kernel = command_line.open_kernel("sqlite+aiosqlite://", options, prog="vfs", stderr=stderr)
    except Exception as exc:
        return f"ESCAPED {type(exc).__name__}: {str(exc).splitlines()[0]}"
    said = stderr.getvalue().rstrip("\n")
    return "opened" if kernel is not None else f"{said.count(chr(10)) + 1} line: {said!r}"


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        sys.path.insert(0, folder)
        for name, body in BODIES.items():
            Path(folder, f"{name}.py").write_text(body)
        url.embedder_from_spec = resolve
        for name in (*BODIES, "acme_nowhere", "acme_good.below"):
            print(f"- {name}: {ask(f'langchain:{name}.make')}")
        for spec in ("langchain", "langchain:make", "langchain:a..b", "langchain:a.b-c", "langchain:class.make"):
            print(f"- the string {spec!r}: {ask(spec)}")


main()
