#!/usr/bin/env bash
# Install the dependencies and an extension another job built, with no build here. The CI workflows run it.
#
# Usage:
#   scripts/install_built.sh <folder> <uv sync arguments>...
#   scripts/install_built.sh dist/extension --all-extras --group dev
#
# It fails when the folder's library was built from other inputs than this checkout holds, or does not import.
# Run what follows with UV_NO_SYNC=1: a plain `uv run` would sync the project, and so build it.
set -euo pipefail
cd "$(dirname "$0")/.."

folder=${1:?usage: scripts/install_built.sh <folder> <uv sync arguments>...}
shift
uv sync --no-install-project "$@"
uv run --no-sync python scripts/built_extension.py install "$folder"
