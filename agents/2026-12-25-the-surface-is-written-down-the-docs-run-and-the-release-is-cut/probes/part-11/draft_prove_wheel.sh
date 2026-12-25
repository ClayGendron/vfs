#!/usr/bin/env bash
# Install one built file, or one version from the package index, in an environment of its own, and run tests against it.
#
# Usage:
#   scripts/prove_wheel.sh dist/vfs_py-0.1.0-cp311-abi3-manylinux_2_28_x86_64.whl 3.13 -m postgres
#   PROVE_SHORT=1 scripts/prove_wheel.sh dist/*.whl 3.13 tests/storage/test_short_set.py
#   scripts/prove_wheel.sh 0.1.0 3.13 tests/storage/test_short_set.py
#
# The first argument is a built file's path relative to the checkout's root, or a version on the index.
# PROVE_SHORT=1 installs only what the short set needs: four packages of the mcp extra and the dev
# group have no wheel for macOS on Intel.
# A built file's dependencies are held at the versions of uv.lock, those the suite is green on.
# A version from the index is resolved freely, as a reader's own install is.
# vfs is installed and imported before any test tool, so a dependency its metadata lacks fails there.
set -euo pipefail
cd "$(dirname "$0")/.."

what=$1
python=$2
shift 2

place=.venv-ci/proof
extras="[postgres,documents,mcp]"
tools=(--group dev)
if [ "${PROVE_SHORT:-}" = 1 ]; then
    extras="[postgres,documents]"
    tools=(pytest pytest-asyncio pytest-timeout pytest-xdist sybil)
fi
rm -rf "$place"
uv venv --no-project --python "$python" "$place"
run="$place/bin/python"
[ -d "$place/Scripts" ] && run="$place/Scripts/python"

held=()
case "$what" in
    *.whl | *.tar.gz)
        locked="$place/locked.txt"
        uv export --quiet --frozen --no-emit-project --no-hashes \
            --extra postgres --extra documents --extra mcp --group dev --output-file "$locked"
        held=(--constraint "$locked")
        # The source archive is the one file a reader compiles; every other install compiles nothing.
        [[ "$what" == *.whl ]] && held+=(--only-binary :all:)
        uv pip install --python "$place" "${held[@]}" "./${what}${extras}"
        ;;
    *)
        held=(--only-binary :all:)
        uv pip install --python "$place" "${held[@]}" --refresh-package vfs-py "vfs-py${extras}==${what}"
        ;;
esac
"$run" -I -c 'import vfs, vfs.native; print("vfs", vfs.__version__, vfs.__file__)'
uv pip install --python "$place" ${held[@]+"${held[@]}"} "${tools[@]}"

# A container that is healthy can still refuse its first login, so ask with the driver the tests use.
if [ -n "${VFS_TEST_POSTGRES_URL:-}" ]; then
    "$run" - "$VFS_TEST_POSTGRES_URL" <<'EOF'
import asyncio
import sys

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


async def main(url: str) -> None:
    last: Exception | None = None
    for _ in range(60):
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return
        except Exception as exc:
            last = exc
            await asyncio.sleep(2)
        finally:
            await engine.dispose()
    raise SystemExit(f"database never became ready: {last!r}")


asyncio.run(main(sys.argv[1]))
EOF
fi

VFS_TEST_INSTALLED=1 "$run" -m pytest --tb=short -p no:cacheprovider "$@"
