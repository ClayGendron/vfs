"""Which revisions each minor of mcp-types knows, and which mcp-types each minor of the SDK pins.

The first half runs once for each release, in an environment of its own:
    for v in 2.0.1 2.1.0 2.1.1 2.2.0 2.3.0; do uv run --no-project --with mcp-types==$v python <this file>; done
The second half reads the PyPI JSON of each SDK release (network) and prints its mcp-types requirement.
"""

import importlib.metadata as md
import json
import urllib.request

import mcp_types.version as version

print("mcp-types", md.version("mcp-types"), "knows", version.KNOWN_PROTOCOL_VERSIONS)

if md.version("mcp-types") == "2.3.0":
    for release in ("2.0.0", "2.0.1", "2.1.0", "2.1.1", "2.2.0", "2.3.0"):
        with urllib.request.urlopen(f"https://pypi.org/pypi/mcp/{release}/json", timeout=30) as reply:
            info = json.load(reply)["info"]
        print("mcp", release, "requires", [r for r in info["requires_dist"] or [] if r.startswith("mcp-types")])
