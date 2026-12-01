#!/bin/sh
# Runs inside the `backup` container (docker-compose.prod.yml). Not for the host:
# use ./run.sh backup  and  ./run.sh restore <file>.
#
#   backup.sh loop    every half hour: make the scheduled backup if it is due
#   backup.sh once    make a backup now
#
# A backup is these, all under /backups (the ./backups folder on the host):
#   db/pims-YYYYMMDD-HHMMSS.dump   the whole database (pg_dump custom format)
#   photos/                        a mirror of the item photos
#   last-success                   when a backup last succeeded (seconds since
#                                  1970, UTC) - the container's health check
#                                  and anything that watches backups read it
#   last-failure                   only while the latest attempt failed: the
#                                  same kind of timestamp, a space, the reason
#
# This file is read by the shell once, when the container starts: after
# changing it the container must be recreated (./run.sh does that every time).
set -eu
umask 077   # backups hold the whole database: readable by the owner only

: "${BACKUP_HOUR_UTC:=21}"     # 21:00 UTC = 02:00 in Pakistan
: "${BACKUP_KEEP_DAYS:=30}"
export PGHOST="${POSTGRES_HOST:-db}" PGPORT="${POSTGRES_PORT:-5432}"
export PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD" PGDATABASE="$POSTGRES_DB"

SUCCESS=/backups/last-success
FAILURE=/backups/last-failure
PHOTOS_PENDING=/backups/.photos-pending

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup: $*"; }

# Leaves the reason where a person or a program can find it.
failed() {
  log "ERROR: $*"
  echo "$(date -u +%s) $*" >"$FAILURE" 2>/dev/null || true
  return 1
}

backup_once() {
  mkdir -p /backups/db /backups/photos
  # Folders made before this script set its umask.
  chmod 700 /backups/db /backups/photos 2>/dev/null || true
  stamp="$(date -u +%Y%m%d-%H%M%S)"
  target="/backups/db/pims-${stamp}.dump"
  # Written under a temporary name: a half-written file is never mistaken for a backup.
  if ! pg_dump --format=custom --no-owner --no-privileges --file="${target}.partial"; then
    rm -f "${target}.partial"
    failed "pg_dump failed - no database backup was made"
    return 1
  fi
  # A dump that cannot be read back is not a backup.
  if ! pg_restore --list "${target}.partial" >/dev/null 2>&1; then
    rm -f "${target}.partial"
    failed "the database dump could not be read back - no database backup was made"
    return 1
  fi
  # This function is called as `backup_once || true`, where `set -e` does
  # not apply: every step that matters is checked by hand.
  if ! mv "${target}.partial" "$target"; then
    rm -f "${target}.partial"
    failed "the database dump could not be put in place - no database backup was made"
    return 1
  fi
  log "database saved to db/pims-${stamp}.dump ($(du -h "$target" | cut -f1)), read back and checked"

  mirror_photos || return 1

  # Old database dumps go; the newest one is always kept, whatever its age.
  newest="$(ls -1t /backups/db/pims-*.dump 2>/dev/null | head -n 1)"
  find /backups/db -name 'pims-*.dump' -mtime "+${BACKUP_KEEP_DAYS}" ! -path "$newest" -print -delete |
    while read -r old; do log "removed old backup $(basename "$old")"; done

  mark_success
}

# Item photos only. Area-check photos (area-checks/) are deliberately not
# backed up: they are deleted on a retention schedule, and a copy here would
# outlive that. The records about them are in the database dump.
# Files are only ever added to the mirror: one that has gone from the live
# store stays here, so a damaged or emptied store cannot empty the backup as
# well. While a copy has failed, PHOTOS_PENDING exists and the loop tries the
# photos again every half hour (without another database dump).
mirror_photos() {
  [ -d /data/photos ] || return 0
  for entry in /data/photos/* /data/photos/.[!.]*; do
    [ -e "$entry" ] || continue
    [ "$(basename "$entry")" = "area-checks" ] && continue
    if ! cp -a -u "$entry" /backups/photos/; then
      touch "$PHOTOS_PENDING" 2>/dev/null || true
      failed "the database was saved, but copying the photos failed"
      return 1
    fi
  done
  rm -rf /backups/photos/area-checks
  chmod -R go-rwx /backups/photos 2>/dev/null || true
  rm -f "$PHOTOS_PENDING"
  log "photos mirrored ($(find /backups/photos -type f | wc -l) files)"

  # The certificate authority is deliberately NOT backed up here: its private
  # key can sign for any website on every device that trusts it, and backups
  # get copied to other disks. It lives in ./certs/ca only; the operator keeps
  # a separate copy with `./run.sh ca-export` (docs/OPERATIONS.md).
}

mark_success() {
  if ! date -u +%s >"$SUCCESS"; then
    failed "the backup was made, but its success could not be recorded in last-success"
    return 1
  fi
  rm -f "$FAILURE"
}

# The stamp (YYYYMMDDHHMMSS, as a number) of the newest dump; 0 with none.
newest_stamp() {
  name="$(ls -1 /backups/db/pims-*.dump 2>/dev/null | sort | tail -n 1)"
  [ -n "$name" ] || { echo 0; return; }
  name="$(basename "$name" .dump)"; name="${name#pims-}"
  echo "${name%-*}${name#*-}" | sed 's/^0*//; s/^$/0/'
}

# The scheduled moment most recently passed, as the same kind of number:
# today at BACKUP_HOUR_UTC once that hour has come, otherwise yesterday's.
last_due_stamp() {
  now="$(date -u +%s)"
  hour="$(date -u +%H)"
  if [ "${hour#0}" -ge "$BACKUP_HOUR_UTC" ]; then day="$(date -u +%Y%m%d)"
  else day="$(date -u -d "@$((now - 86400))" +%Y%m%d)"; fi
  printf '%s%02d0000\n' "$day" "$BACKUP_HOUR_UTC"
}

case "${1:-loop}" in
  once)
    backup_once
    ;;
  loop)
    log "daily at ${BACKUP_HOUR_UTC}:00 UTC, keeping ${BACKUP_KEEP_DAYS} days, in ./backups"
    mkdir -p /backups/db
    # First start with this version: take the age of the newest dump, so the
    # health check has something to measure from (now, where there is none -
    # a new installation gets a day's grace).
    if [ ! -f "$SUCCESS" ]; then
      newest="$(ls -1t /backups/db/pims-*.dump 2>/dev/null | head -n 1)"
      if [ -n "$newest" ]; then date -u -r "$newest" +%s >"$SUCCESS"; else date -u +%s >"$SUCCESS"; fi
    fi
    while true; do
      # Due when no dump has been made since the scheduled moment that last
      # passed. So a backup made by hand earlier in the day does not replace
      # the night's, a machine that was off at that hour catches up when it
      # is back, and a failed attempt is tried again half an hour later.
      if [ "$(newest_stamp)" -lt "$(last_due_stamp)" ]; then
        backup_once || true
      elif [ -f "$PHOTOS_PENDING" ]; then
        # Tonight's dump is made; only the photo copy failed. Try that again.
        { mirror_photos && mark_success; } || true
      fi
      sleep 1800
    done
    ;;
  *)
    echo "usage: backup.sh [loop|once]" >&2
    exit 2
    ;;
esac
