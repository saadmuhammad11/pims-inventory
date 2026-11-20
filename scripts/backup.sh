#!/bin/sh
# Runs inside the `backup` container (docker-compose.prod.yml). Not for the host:
# use ./run.sh backup  and  ./run.sh restore <file>.
#
#   backup.sh loop    once an hour: make today's backup if it is due and missing
#   backup.sh once    make a backup now
#
# A backup is two things, both under /backups (the ./backups folder on the host):
#   db/pims-YYYYMMDD-HHMMSS.dump   the whole database (pg_dump custom format)
#   photos/                        a mirror of the photo store
#   certs/                         the local certificate authority (mkcert mode)
# Photos are never changed or removed by the application, so copying the new
# files each time keeps a complete copy.
set -eu
umask 077   # backups hold the whole database: readable by the owner only

: "${BACKUP_HOUR_UTC:=21}"     # 21:00 UTC = 02:00 in Pakistan
: "${BACKUP_KEEP_DAYS:=30}"
export PGHOST="${POSTGRES_HOST:-db}" PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" PGDATABASE="$POSTGRES_DB"

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }

backup_once() {
  mkdir -p /backups/db /backups/photos
  stamp="$(date -u +%Y%m%d-%H%M%S)"
  target="/backups/db/pims-${stamp}.dump"
  # Written under a temporary name: a half-written file is never mistaken for a backup.
  if pg_dump --format=custom --no-owner --no-privileges --file="${target}.partial"; then
    mv "${target}.partial" "$target"
    log "database saved to db/pims-${stamp}.dump ($(du -h "$target" | cut -f1))"
  else
    rm -f "${target}.partial"
    log "ERROR: pg_dump failed - no database backup was made"
    return 1
  fi

  if [ -d /data/photos ]; then
    # Item photos only. Area-check photos (area-checks/) are deliberately not
    # backed up: they are deleted on a retention schedule, and a copy here
    # would outlive that. The records about them are in the database dump.
    for entry in /data/photos/* /data/photos/.[!.]*; do
      [ -e "$entry" ] || continue
      [ "$(basename "$entry")" = "area-checks" ] && continue
      cp -a -u "$entry" /backups/photos/
    done
    rm -rf /backups/photos/area-checks
    log "photos mirrored ($(find /backups/photos -type f | wc -l) files)"
  fi

  # The certificate authority the hospital's devices were told to trust.
  if [ -d /certs/ca ] && [ -n "$(ls -A /certs/ca 2>/dev/null)" ]; then
    mkdir -p /backups/certs && cp -a -u /certs/ca /backups/certs/ && log "certificate authority copied"
  fi

  # Old database dumps go; the newest one is always kept, whatever its age.
  newest="$(ls -1t /backups/db/pims-*.dump 2>/dev/null | head -n 1)"
  find /backups/db -name 'pims-*.dump' -mtime "+${BACKUP_KEEP_DAYS}" ! -path "$newest" -print -delete |
    while read -r old; do log "removed old backup $(basename "$old")"; done
}

case "${1:-loop}" in
  once)
    backup_once
    ;;
  loop)
    log "daily at ${BACKUP_HOUR_UTC}:00 UTC, keeping ${BACKUP_KEEP_DAYS} days, in ./backups"
    while true; do
      today="$(date -u +%Y%m%d)"
      hour="$(date -u +%H)"
      # Due once the hour has come; a machine that was off at that hour catches up.
      if [ "${hour#0}" -ge "$BACKUP_HOUR_UTC" ] && ! ls /backups/db/pims-"${today}"-*.dump >/dev/null 2>&1; then
        backup_once || true
      fi
      sleep 1800
    done
    ;;
  *)
    echo "usage: backup.sh [loop|once]" >&2
    exit 2
    ;;
esac
