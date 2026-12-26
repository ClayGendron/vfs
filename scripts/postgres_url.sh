#!/usr/bin/env bash
# Print the URL of a running test server by its container's own address. The CI workflow runs it.
#
# Usage:
#   scripts/postgres_url.sh <compose service> <driver>
#   scripts/postgres_url.sh postgres16 asyncpg
#
# A round trip through the published port passes docker's proxy and takes twice as long. The address is
# reached from Linux alone: Docker Desktop keeps it inside its virtual machine, so a Mac uses the port.
# It fails when there is not exactly one address, and never falls back to the port.
set -euo pipefail
cd "$(dirname "$0")/.."

usage="usage: scripts/postgres_url.sh <compose service> <driver>"
service=${1:?$usage}
driver=${2:?$usage}

# The profile lets the older versions' services be named too.
container=$(docker compose -f docker/compose.test.yml --profile every-version ps -q "$service")
if [ -z "$container" ]; then
    echo "the service $service runs no container" >&2
    exit 1
fi
address=$(docker inspect --format '{{range .NetworkSettings.Networks}}{{println .IPAddress}}{{end}}' "$container")
if [[ ! "$address" =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then
    echo "the container of $service must have one IPv4 address, and docker answers: '$address'" >&2
    exit 1
fi
echo "postgresql+$driver://vfs:vfs@$address:5432/vfs"
