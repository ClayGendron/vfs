"""When a decorator reads hints at definition time, is a later-defined type visible?"""

import inspect
import sys
import typing

seen = {}


def tool(fn):
    try:
        seen[fn.__name__] = typing.get_type_hints(fn)
    except Exception as e:  # noqa: BLE001
        seen[fn.__name__] = f"{type(e).__name__}: {e}"
    return fn


if sys.version_info >= (3, 14):
    exec(
        "@tool\nasync def uses_later(item: Later) -> str:\n    return ''\n",
        globals(),
    )


class Later:
    pass


print(sys.version.split()[0])
print("at decoration:", seen.get("uses_later", "(pre-3.14 would be a NameError at def time)"))
if "uses_later" in globals():
    print("after module load:", typing.get_type_hints(globals()["uses_later"]))


async def summary_wraps(text: str) -> str:
    """Count the words in a text, treating any run of whitespace
    as one separator.

    Args:
        text: The text to count.
    """
    return text


doc = inspect.getdoc(summary_wraps)
print("first line:", repr(doc.splitlines()[0]))
print("first paragraph:", repr(doc.split("\n\n")[0]))
