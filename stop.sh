#!/usr/bin/env bash
# Stops the PIMS Inventory system. Nothing is deleted: the database and the
# photos live in docker volumes and are there again on the next ./run.sh.
set -euo pipefail
cd "$(dirname "$0")"

command -v docker >/dev/null 2>&1 || { echo "ERROR: Docker is not installed." >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "ERROR: Docker is not running." >&2; exit 1; }

docker compose -f docker-compose.prod.yml down --remove-orphans
echo
echo "Stopped. Data is kept (volumes pims_pgdata and pims_photos). Start again with ./run.sh"
