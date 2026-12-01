#!/usr/bin/env bash
# Starts the whole PIMS Inventory system on one port (default 5000), over HTTPS.
#
#   ./run.sh          prepare the certificate, build, start, migrate, seed if
#                     empty, print the URLs
#   ./run.sh certs    refresh the certificate only (after the machine's address
#                     changed, or a provided certificate was renewed) and
#                     reload nginx - no rebuild, no downtime
#   ./run.sh logs     follow the logs (./run.sh logs backend for one service)
#   ./run.sh status   show the containers
#   ./run.sh backup   back up the database and photos into ./backups now
#   ./run.sh restore backups/db/pims-YYYYMMDD-HHMMSS.dump
#                     replace the database with that backup (asks first)
#   ./stop.sh         stop everything (data is kept)
set -euo pipefail

cd "$(dirname "$0")"
PORT="${APP_PORT:-5000}"
export APP_PORT="$PORT"
# The backend image runs as the calling user.
export HOST_UID="${HOST_UID:-$(id -u)}" HOST_GID="${HOST_GID:-$(id -g)}"
COMPOSE=(docker compose -f docker-compose.prod.yml)
HEALTH_URL="https://localhost:${PORT}/api/v1/health/ready"
HEALTH_TIMEOUT=180
# The certificate tool image (mkcert + openssl): scripts/certs.
CERT_TOOL=pims-certs

if [ -t 1 ]; then BOLD=$'\033[1m' RED=$'\033[31m' YELLOW=$'\033[33m' GREEN=$'\033[32m' OFF=$'\033[0m'
else BOLD='' RED='' YELLOW='' GREEN='' OFF=''; fi
step() { printf '\n%s==> %s%s\n' "$BOLD" "$*" "$OFF"; }
warn() { printf '%s!!  %s%s\n' "$YELLOW" "$*" "$OFF"; }
die()  { printf '\n%sERROR: %s%s\n' "$RED" "$*" "$OFF" >&2; exit 1; }

# Reads KEY from .env (last definition wins, surrounding quotes removed).
env_value() {
  local line
  line="$(grep -E "^$1=" .env 2>/dev/null | tail -n 1)" || true
  line="${line#*=}"; line="${line%\"}"; line="${line#\"}"; line="${line%\'}"; line="${line#\'}"
  printf '%s' "$line"
}

# Sets KEY in .env, in place if it is there (even empty), else at the end.
set_env_value() {
  if grep -qE "^$1=" .env; then
    (umask 077
     awk -v key="$1" -v value="$2" 'index($0, key "=") == 1 { print key "=" value; next } { print }' .env >.env.tmp &&
       cat .env.tmp >.env && rm -f .env.tmp)
  else
    printf '%s=%s\n' "$1" "$2" >>.env
  fi
  chmod 600 .env
}

# The secret that signs sign-in tokens: made here when .env has none or still
# has the placeholder from .env.example. A real one is never replaced (that
# would sign everyone out).
ensure_jwt_secret() {
  local current
  current="$(env_value JWT_SECRET)"
  if [ -n "$current" ] && [[ "$current" != change-me* ]]; then
    return
  fi
  set_env_value JWT_SECRET "$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  echo "Generated the token signing secret and saved it in .env (JWT_SECRET)."
}

# The address other devices reach this machine by: the source address of the
# default route (never 127.0.0.1 or a docker bridge).
lan_ip() {
  local ip=""
  if command -v ip >/dev/null 2>&1; then
    ip="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for (i = 1; i < NF; i++) if ($i == "src") {print $(i + 1); exit}}')"
  fi
  if [ -z "$ip" ] && command -v route >/dev/null 2>&1 && command -v ipconfig >/dev/null 2>&1; then  # macOS
    ip="$(ipconfig getifaddr "$(route -n get default 2>/dev/null | awk '/interface:/{print $2}')" 2>/dev/null || true)"
  fi
  if [ -z "$ip" ] && command -v hostname >/dev/null 2>&1; then
    ip="$(hostname -I 2>/dev/null | tr ' ' '\n' | grep -Ev '^(127\.|172\.(1[6-9]|2[0-9]|3[01])\.|$)' | grep -v ':' | head -n 1)"
  fi
  printf '%s' "$ip"
}

# Every IPv4 address of this machine's real network interfaces, the main one
# first. Docker's own bridges and loopback are left out.
lan_ips() {
  {
    lan_ip; echo
    if command -v ip >/dev/null 2>&1; then
      ip -4 -o addr show scope global 2>/dev/null |
        awk '$2 !~ /^(docker|br-|veth|virbr|cni|flannel|podman)/ { split($4, a, "/"); print a[1] }'
    fi
  } | awk 'NF && !seen[$0]++'
}

# --- HTTPS ----------------------------------------------------------------------------
# CERT_MODE=mkcert (default): a certificate authority private to this machine
#   signs a certificate for its addresses; every device trusts that CA once
#   (the /setup page). CERT_MODE=provided: the certificate and key named by
#   TLS_CERT_FILE / TLS_KEY_FILE (a real domain, issued by PIMS IT).
# Either way nginx serves ./certs/live/cert.pem + key.pem.
tls_settings() {
  CERT_MODE="$(env_value CERT_MODE)"
  CERT_MODE="${CERT_MODE:-mkcert}"
  case "$CERT_MODE" in
    mkcert|provided) ;;
    *) die "CERT_MODE in .env is '${CERT_MODE}'. Use mkcert or provided." ;;
  esac
  # HSTS makes a certificate problem impossible to click past. That is right
  # for a real domain and wrong for a private CA a new phone does not trust yet.
  NGINX_HSTS=""
  if [ "$(env_value HSTS_ENABLED)" = "true" ] && [ "$CERT_MODE" = "provided" ]; then
    NGINX_HSTS="max-age=31536000"
  fi
  export NGINX_HSTS
  if [ "$CERT_MODE" = "mkcert" ]; then CURL_TLS=(--cacert certs/ca/rootCA.pem); else CURL_TLS=(--insecure); fi
}

cert_names() {
  local host
  host="$(hostname 2>/dev/null || true)"
  {
    echo localhost; echo 127.0.0.1
    lan_ips
    # The name alone, and as phones find it on the local network (mDNS).
    if [ -n "$host" ]; then echo "$host"; [[ "$host" == *.* ]] || echo "${host}.local"; fi
    env_value TLS_EXTRA_NAMES | tr ', ' '\n\n'
  } | awk 'NF && !seen[$0]++'
}

# Built once, and again only when scripts/certs changes - so refreshing a
# certificate later needs neither a rebuild nor internet access.
build_cert_tool() {
  local want have
  want="$(cat scripts/certs/Dockerfile scripts/certs/certs.sh | cksum | tr -d ' ')"
  have="$(docker image inspect -f '{{ index .Config.Labels "pims.source" }}' "$CERT_TOOL" 2>/dev/null || true)"
  [ "$want" = "$have" ] && return
  docker build -q --label "pims.source=${want}" -t "$CERT_TOOL" scripts/certs >/dev/null ||
    die "Could not build the certificate tool (scripts/certs). It needs internet access the first time."
}

prepare_certificate() {
  # Created here, as this user: docker would otherwise create them as root.
  mkdir -p certs/live certs/public certs/ca
  build_cert_tool
  if [ "$CERT_MODE" = "mkcert" ]; then
    local names=() name
    while IFS= read -r name; do names+=("$name"); done < <(cert_names)
    docker run --rm --hostname pims-inventory -u "${HOST_UID}:${HOST_GID}" -v "$PWD/certs:/certs" "$CERT_TOOL" mkcert "${names[@]}" ||
      die "Could not create the HTTPS certificate."
  else
    local cert key
    cert="$(env_value TLS_CERT_FILE)"; key="$(env_value TLS_KEY_FILE)"
    [ -n "$cert" ] && [ -n "$key" ] || die "CERT_MODE=provided needs TLS_CERT_FILE and TLS_KEY_FILE in .env."
    [ -f "$cert" ] || die "TLS_CERT_FILE: no such file: $cert"
    [ -f "$key" ] || die "TLS_KEY_FILE: no such file: $key"
    [ -r "$key" ] || die "TLS_KEY_FILE ($key) is not readable by $USER. Copy it somewhere this user can read (chmod 600), e.g. ./certs/provided/."
    docker run --rm -u "${HOST_UID}:${HOST_GID}" -v "$PWD/certs:/certs" \
      -v "$(realpath "$cert"):/in/cert.pem:ro" -v "$(realpath "$key"):/in/key.pem:ro" "$CERT_TOOL" provided ||
      die "The provided certificate cannot be used (see above). Nothing was changed."
  fi
  secure_ca
}

# The certificate authority's private key can sign for any website on every
# device that trusts it. It lives in ONE place, ./certs/ca (this user only:
# folder 700, key 600), and is deliberately not in ./backups - copy it
# separately with `./run.sh ca-export <folder>` (see docs/OPERATIONS.md).
secure_ca() {
  [ -d certs/ca ] || return 0
  chmod 700 certs/ca
  [ -f certs/ca/rootCA-key.pem ] && chmod 600 certs/ca/rootCA-key.pem
  # Backups made before 2026-11-24 carried a copy: remove it once it is known
  # to be the same key as ./certs/ca (otherwise leave it and say so).
  if [ -d backups/certs/ca ]; then
    if [ -f certs/ca/rootCA-key.pem ] && [ -f backups/certs/ca/rootCA-key.pem ] &&
       cmp -s certs/ca/rootCA-key.pem backups/certs/ca/rootCA-key.pem &&
       cmp -s certs/ca/rootCA.pem backups/certs/ca/rootCA.pem; then
      rm -rf backups/certs
      echo "Removed the old copy of the certificate authority from ./backups (it is in ./certs/ca)"
    else
      warn "./backups/certs/ca differs from ./certs/ca. It is NOT removed: decide which one your"
      warn "devices trust, keep it in ./certs/ca, and delete ./backups/certs yourself."
    fi
  fi
}

ca_export() {
  local dest="${1:-}"
  [ -n "$dest" ] || die "Where to? Usage: ./run.sh ca-export /media/usb/pims-ca   (an encrypted disk, kept locked away)"
  [ -f certs/ca/rootCA-key.pem ] || die "There is no local certificate authority in ./certs/ca (CERT_MODE=provided?)."
  case "$(realpath -m "$dest")" in
    "$PWD"/backups|"$PWD"/backups/*) die "Not inside ./backups: the point is to keep it apart from the backups." ;;
  esac
  (umask 077; mkdir -p "$dest")
  chmod 700 "$dest"
  cp -p certs/ca/rootCA.pem certs/ca/rootCA-key.pem "$dest"/
  chmod 600 "$dest"/rootCA-key.pem
  echo "Certificate authority copied to $dest (key mode 600). Keep that copy locked away."
}

# Web push (VAPID) keys: made once, kept in .env. New keys would silently cut
# off every device that has notifications switched on, so they are never replaced.
ensure_push_keys() {
  local public private keys
  if [ "$(env_value WEB_PUSH_ENABLED)" = "false" ]; then
    echo "Push notifications are switched off (WEB_PUSH_ENABLED=false). Notifications appear in the app only."
    return
  fi
  public="$(env_value VAPID_PUBLIC_KEY)"; private="$(env_value VAPID_PRIVATE_KEY)"
  if [ -n "$public" ] && [ -n "$private" ]; then
    echo "Push notification keys found in .env"
    return
  fi
  [ -z "$public" ] && [ -z "$private" ] ||
    die "Only one of VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY is set in .env. Set both, or clear both to have new ones made."
  build_cert_tool
  keys="$(docker run --rm "$CERT_TOOL" vapid)" || die "Could not generate the push notification keys."
  set_env_value VAPID_PUBLIC_KEY "$(printf '%s\n' "$keys" | sed -n 's/^VAPID_PUBLIC_KEY=//p')"
  set_env_value VAPID_PRIVATE_KEY "$(printf '%s\n' "$keys" | sed -n 's/^VAPID_PRIVATE_KEY=//p')"
  echo "Generated push notification keys and saved them in .env (VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY)."
  echo "Keep .env: with different keys, every device has to turn notifications on again."
}

reload_web() {
  [ -n "$("${COMPOSE[@]}" ps -q web 2>/dev/null)" ] || return 0
  "${COMPOSE[@]}" exec -T web nginx -s reload >/dev/null 2>&1 || true
}

check_docker() {
  command -v docker >/dev/null 2>&1 ||
    die "Docker is not installed. Install Docker Engine: https://docs.docker.com/engine/install/"
  docker compose version >/dev/null 2>&1 ||
    die "The Docker Compose plugin is missing ('docker compose' does not work). Install docker-compose-plugin."
  if ! docker info >/dev/null 2>&1; then
    if docker info 2>&1 | grep -qi 'permission denied'; then
      die "Docker is running but this user may not use it. Run: sudo usermod -aG docker $USER  (then log out and in again)"
    fi
    die "Docker is installed but not running. Start it with: sudo systemctl start docker"
  fi
}

wait_for_backend() {
  local deadline=$((SECONDS + HEALTH_TIMEOUT))
  until "${COMPOSE[@]}" exec -T backend python -c \
    "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/health', timeout=2)" >/dev/null 2>&1; do
    if [ $SECONDS -ge $deadline ]; then
      show_failure
      die "The backend did not start within ${HEALTH_TIMEOUT}s. See the logs above (or ./run.sh logs backend)."
    fi
    sleep 2
  done
}

show_failure() {
  printf '\n%s---- container status ----%s\n' "$BOLD" "$OFF"
  "${COMPOSE[@]}" ps -a || true
  for service in db backend web; do
    printf '\n%s---- last 40 log lines: %s ----%s\n' "$BOLD" "$service" "$OFF"
    "${COMPOSE[@]}" logs --no-color --tail=40 "$service" 2>&1 || true
  done
}

# Brings the database up to the schema of the code. "$@" is how to reach a
# backend container: `exec -T backend` for the running one, or
# `run --rm --no-deps -T backend` for a one-off container of the image just
# built (used at start, so the new code never serves on the old schema).
# Prints Alembic's log lines without the colour codes.
migrate() {
  "${COMPOSE[@]}" "$@" alembic upgrade head 2>&1 | sed 's/\x1b\[[0-9;]*m//g' |
    grep -E 'Running upgrade|ERROR|Error|Traceback' | sed -E 's/^.*(Running upgrade)/    \1/; s/ +\[alembic.*$//' || true
  "${COMPOSE[@]}" "$@" alembic current 2>/dev/null | grep -q '(head)' ||
    { show_failure; die "Database migrations did not complete. Run: ${COMPOSE[*]} $* alembic upgrade head"; }
}

backup_now() {
  mkdir -p backups
  "${COMPOSE[@]}" run --rm --no-deps -T backup once
}

restore() {
  local file="${1:-}"
  [ -n "$file" ] || die "Which backup? Usage: ./run.sh restore backups/db/pims-YYYYMMDD-HHMMSS.dump
       Available:
$(ls -1t backups/db/pims-*.dump 2>/dev/null | head -n 10 | sed 's/^/         /' || true)"
  [ -f "$file" ] || die "No such file: $file"
  head -c 5 "$file" | grep -q '^PGDMP' || die "$file is not a database backup made by this system (pg_dump custom format)."
  [ -n "$("${COMPOSE[@]}" ps -q db 2>/dev/null)" ] || die "The system is not running. Start it first: ./run.sh"

  printf '\n%sThis REPLACES the whole database with the contents of:%s\n    %s  (%s)\n' "$BOLD" "$OFF" "$file" "$(du -h "$file" | cut -f1)"
  echo "Everything recorded since that backup was made will be gone from the live system."
  echo "(A fresh backup of the current state is taken first, so this can itself be undone.)"
  if [ "${2:-}" != "--yes" ]; then
    printf '\nType RESTORE to continue: '
    read -r answer
    [ "$answer" = "RESTORE" ] || die "Cancelled. Nothing was changed."
  fi

  step "Backing up the current state first"
  backup_now

  step "Stopping the application (the database stays up)"
  "${COMPOSE[@]}" stop web backend scheduler worker

  step "Restoring $file"
  "${COMPOSE[@]}" exec -T db sh -c '
    set -e
    psql -q -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE)"
    psql -q -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$POSTGRES_DB\" OWNER \"$POSTGRES_USER\""
    pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --exit-on-error' <"$file" ||
    die "The restore failed part-way. The database may be incomplete: restore again, e.g. from the backup just taken (see ./backups/db)."
  echo "Database restored"

  # A backup from an older version is brought up to the current schema
  # before the application starts: new code never serves an old schema
  # (the same order as a normal start).
  step "Bringing the restored database up to date"
  migrate run --rm --no-deps -T backend

  local photos_failed=0
  if [ -d backups/photos ] && [ -n "$(ls -A backups/photos 2>/dev/null)" ]; then
    # Item photos are copied back over the photo store: a file that is
    # already there is replaced by the same picture (a stored photo never
    # changes), and nothing is removed. Area-check photos are never copied
    # back - they are deleted on a retention schedule and must not return.
    # The copy runs in a one-off backend container as the backend's own user,
    # so the files belong to the user that reads them (`docker cp` would
    # make them root's, unreadable by the API).
    step "Copying item photos back from backups/photos"
    if "${COMPOSE[@]}" run --rm --no-deps -T -u "${HOST_UID}:${HOST_GID}" \
        -v "$PWD/backups/photos:/restore:ro" --entrypoint /bin/sh backend -c '
          set -e
          n=0
          for entry in /restore/* /restore/.[!.]*; do
            [ -e "$entry" ] || continue
            [ "$(basename "$entry")" = "area-checks" ] && continue
            cp -a "$entry" /data/photos/
            n=$((n + 1))
          done
          echo "Item photos copied back ($(find /data/photos -path /data/photos/area-checks -prune -o -type f -print | wc -l) files in the store)"'; then
      :
    else
      photos_failed=1
    fi
  fi

  step "Starting the application"
  "${COMPOSE[@]}" up -d
  wait_for_backend
  if [ "$photos_failed" = "1" ]; then
    die "The database was restored and the system is running, but copying the item photos back FAILED (see the error above).
       Items will show missing photos until it succeeds. Fix the cause, then run the restore again."
  fi
  printf '\n%s%sRestored.%s Everyone must sign in again if the backup predates their session.\n\n' "$BOLD" "$GREEN" "$OFF"
}

# --- sub-commands ---------------------------------------------------------------------
case "${1:-start}" in
  logs)    check_docker; shift; exec "${COMPOSE[@]}" logs -f --tail=100 "$@" ;;
  status)  check_docker; exec "${COMPOSE[@]}" ps ;;
  backup)  check_docker; step "Backing up the database and photos into ./backups"; backup_now
           echo "Copy ./backups to another disk or machine as well: a backup on the same disk does not survive that disk."; exit 0 ;;
  restore) check_docker; tls_settings; shift; restore "$@"; exit 0 ;;
  certs)   check_docker; tls_settings; step "Refreshing the HTTPS certificate (${CERT_MODE})"
           prepare_certificate; reload_web; echo "nginx reloaded"; exit 0 ;;
  ca-export) shift; ca_export "$@"; exit 0 ;;
  start)   ;;
  *)       die "Unknown command '$1'. Use: ./run.sh [certs | logs [service] | status | backup | restore <file> | ca-export <folder>]" ;;
esac

step "Checking Docker"
check_docker
echo "Docker $(docker version --format '{{.Server.Version}}'), Compose $(docker compose version --short)"

step "Checking configuration"
if [ ! -f .env ]; then
  (umask 077 && cp .env.example .env)
  warn "Created .env from .env.example."
  warn "It contains PLACEHOLDER passwords. Before real use, edit .env and change"
  warn "POSTGRES_PASSWORD and the SEED_*_PASSWORD values."
else
  echo ".env found"
fi
# It holds the signing secret, the push keys and the database password.
chmod 600 .env
ensure_jwt_secret
MISSING="$(comm -23 <(grep -oE '^[A-Z][A-Z0-9_]*=' .env.example | sort -u) <(grep -oE '^[A-Z][A-Z0-9_]*=' .env | sort -u) | tr -d '=' | tr '\n' ' ')"
if [ -n "$MISSING" ]; then
  echo "Settings in .env.example that your .env does not have (defaults are used): ${MISSING}"
fi
mkdir -p backups
if [ "$(env_value POSTGRES_PASSWORD)" = "change-me" ] || [[ "$(env_value SEED_ADMIN_PASSWORD)" == change-me* ]]; then
  warn ".env still has placeholder passwords (POSTGRES_PASSWORD / SEED_*_PASSWORD). Change them before real use."
fi

tls_settings
if [ "$(env_value HSTS_ENABLED)" = "true" ] && [ "$CERT_MODE" != "provided" ]; then
  warn "HSTS_ENABLED=true is meant for CERT_MODE=provided (a real domain). With the local"
  warn "certificate authority a device that does not trust it yet could not reach /setup."
fi

step "Preparing the HTTPS certificate (CERT_MODE=${CERT_MODE})"
prepare_certificate

step "Checking push notification keys"
ensure_push_keys

step "Checking port ${PORT}"
port_users() {
  if command -v ss >/dev/null 2>&1; then ss -H -ltnp "sport = :${PORT}" 2>/dev/null
  elif command -v lsof >/dev/null 2>&1; then lsof -nP -iTCP:"${PORT}" -sTCP:LISTEN 2>/dev/null | tail -n +2
  fi
}
OURS="$("${COMPOSE[@]}" ps -q web 2>/dev/null || true)"
HOLDER="$(docker ps --filter "publish=${PORT}" --format '{{.ID}} {{.Names}}' | head -n 1)"
if [ -n "$HOLDER" ] && [ -n "$OURS" ] && [[ "$OURS" == "${HOLDER%% *}"* ]]; then
  echo "Port ${PORT} is held by this system's own web container (it will be updated in place)."
elif [ -n "$HOLDER" ]; then
  die "Port ${PORT} is already used by another Docker container: ${HOLDER#* }
       Stop it (docker stop ${HOLDER#* }) or start PIMS on another port: APP_PORT=5050 ./run.sh"
elif [ -n "$(port_users)" ]; then
  echo "Port ${PORT} is already in use by:"
  port_users | sed 's/^/    /'
  PROCESS="$(port_users | grep -o 'users:(("[^"]*",pid=[0-9]*' | head -n 1 | sed 's/users:(("//; s/",pid=/ (pid /; s/$/)/')"
  die "Free port ${PORT}${PROCESS:+ (used by ${PROCESS})} or start PIMS on another port: APP_PORT=5050 ./run.sh
       (If no process name is shown above, run: sudo ss -ltnp 'sport = :${PORT}')"
else
  echo "Port ${PORT} is free"
fi

step "Fetching large Python packages"
# The link here gives each connection only a few kB/s: the image build, which
# uses one connection per package, would need over an hour for the image
# libraries. This fetches them in many pieces at once into backend/wheelhouse
# (resumable, checked against uv.lock); the build then installs from there.
# Not fatal: without them the build downloads everything itself, slowly.
mkdir -p backend/wheelhouse
# The container sees only what it needs - the lock file and the wheelhouse,
# not the project (which holds .env and the CA's private key) - runs as the
# operator, not root, and uses the backend's pinned base image.
if docker run --rm -u "$(id -u):$(id -g)" \
  -v "$PWD/scripts/fetch_wheels.py:/work/scripts/fetch_wheels.py:ro" \
  -v "$PWD/backend/uv.lock:/work/backend/uv.lock:ro" \
  -v "$PWD/backend/wheelhouse:/work/backend/wheelhouse" \
  python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b python /work/scripts/fetch_wheels.py; then
  echo "Large packages are ready"
else
  echo "Some packages could not be fetched ahead: the build will download them itself"
fi

step "Building (the first run takes a few minutes)"
"${COMPOSE[@]}" build

# The schema is brought up to date BEFORE the new code starts: a one-off
# container of the image just built runs the migrations while whatever was
# running keeps serving. Migrations only ever add (see CLAUDE.md), so the old
# code works on the new schema for the moment that takes.
step "Applying database migrations"
"${COMPOSE[@]}" up -d --wait db ||
  { show_failure; die "The database did not start. See the logs above (or ./run.sh logs db)."; }
migrate run --rm --no-deps -T backend
echo "Database schema is up to date"

step "Starting containers"
"${COMPOSE[@]}" up -d --remove-orphans
# The backup container reads its script once, when it starts, and compose
# does not restart a service whose settings did not change: without this it
# would go on running an old copy of scripts/backup.sh.
"${COMPOSE[@]}" up -d --force-recreate --no-deps backup >/dev/null 2>&1 ||
  warn "Could not restart the backup service. Check: ./run.sh status"
# A web container that was already running keeps serving the certificate it
# loaded at start: make it read the current one.
reload_web

step "Waiting for the backend"
wait_for_backend
echo "Backend is up"

step "Checking seed data"
USERS="$("${COMPOSE[@]}" exec -T backend python -c "
from sqlalchemy import func, select
from app.db.session import get_sessionmaker
from app.models import User
with get_sessionmaker()() as db:
    print(db.scalar(select(func.count()).select_from(User)))
" 2>/dev/null | tr -dc '0-9')"
if [ -z "$USERS" ]; then
  show_failure
  die "Could not read the database to check for seed data."
elif [ "$USERS" = "0" ]; then
  echo "The database is empty: loading departments, categories and the SEED_* users"
  "${COMPOSE[@]}" exec -T backend python -m app.scripts.seed 2>&1 | grep -E 'seed_|ERROR|Error' || true
  SEEDED=1
else
  echo "The database already has ${USERS} user(s): seed skipped"
  SEEDED=0
fi
# The area-check checklist, shifts and settings: filled only where empty, so
# an existing installation gets them and an administrator's changes are kept.
"${COMPOSE[@]}" exec -T backend python -m app.scripts.area_check_defaults 2>&1 |
  grep -E 'seeded|ERROR|Error' || true

step "Waiting for the application on port ${PORT}"
deadline=$((SECONDS + HEALTH_TIMEOUT))
until curl -fsS "${CURL_TLS[@]}" --max-time 3 "$HEALTH_URL" >/dev/null 2>&1; do
  if [ $SECONDS -ge $deadline ]; then
    show_failure
    die "No healthy answer from ${HEALTH_URL} within ${HEALTH_TIMEOUT}s. See the logs above (or ./run.sh logs)."
  fi
  sleep 2
done
curl -fsS "${CURL_TLS[@]}" --max-time 3 "https://localhost:${PORT}/" | grep -q '<div id="root"' ||
  { show_failure; die "The API answers but the web app is not being served on port ${PORT}."; }
echo "Healthy over HTTPS: $(curl -fsS "${CURL_TLS[@]}" --max-time 3 "$HEALTH_URL")"
PLAIN="$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "http://localhost:${PORT}/" || true)"
if [ "$PLAIN" = "308" ]; then
  echo "Plain HTTP: not served (http:// is redirected to https://)"
else
  warn "Expected http://localhost:${PORT}/ to redirect to HTTPS, got status ${PLAIN:-none}."
fi

LAN_IP="$(lan_ip)"

printf '\n%s%s  PIMS Inventory is running%s\n\n' "$BOLD" "$GREEN" "$OFF"
printf '  Local URL:    %shttps://localhost:%s%s\n' "$BOLD" "$PORT" "$OFF"
if [ -n "$LAN_IP" ]; then
  printf '  Network URL:  %shttps://%s:%s%s   (open this on phones/laptops on the same network)\n' "$BOLD" "$LAN_IP" "$PORT" "$OFF"
  OTHERS="$(lan_ips | grep -vx "$LAN_IP" | sed "s|.*|https://&:${PORT}|" | paste -sd' ' -)"
  [ -z "$OTHERS" ] || printf '                also: %s\n' "$OTHERS"
else
  warn "Could not detect this machine's network address (no default route?). Other devices need its IP: https://<this-machine-ip>:${PORT}"
fi
if [ "$(env_value API_DOCS_ENABLED)" = "false" ]; then
  printf '  API docs:     switched off (API_DOCS_ENABLED=false). OpenAPI: https://%s:%s/api/v1/openapi.json\n' "${LAN_IP:-localhost}" "$PORT"
else
  printf '  API docs:     https://%s:%s/api/v1/docs   (the page needs internet access to load)\n' "${LAN_IP:-localhost}" "$PORT"
fi

if [ "$CERT_MODE" = "mkcert" ]; then
  printf '\n  %sHTTPS certificate: local authority (mkcert)%s\n' "$BOLD" "$OFF"
  printf '    Every phone and PC must trust it ONCE, or the browser shows a warning and\n'
  printf '    notifications cannot be switched on. On each device open:\n'
  printf '        %shttps://%s:%s/setup%s\n' "$BOLD" "${LAN_IP:-localhost}" "$PORT" "$OFF"
  printf '    Root CA file:  %s/certs/ca/rootCA.pem\n' "$PWD"
  printf '                   (rootCA-key.pem beside it is the secret half: never copy or share it)\n'
else
  printf '\n  HTTPS certificate: provided (TLS_CERT_FILE). After renewing it: ./run.sh certs\n'
fi
# Who can sign in, never with what: passwords are not printed.
SEED_USERS="$(grep -E '^SEED_[A-Z0-9_]*USERNAME=' .env 2>/dev/null | cut -d= -f2- | tr -d '"'"'"'"' | awk 'NF' | paste -sd' ' - | sed 's/ /, /g' || true)"
printf '\n  Seeded users: %s\n' "${SEED_USERS:-(none named in .env)}"
echo "                dev passwords: see .env"
if [ "$SEEDED" = "0" ]; then
  echo "                (they apply only where a password has not been changed in the app since first start)"
fi

# --- firewall ---------------------------------------------------------------------
if command -v ufw >/dev/null 2>&1; then
  UFW_STATUS="$(sudo -n ufw status 2>/dev/null || true)"
  if [ -z "$UFW_STATUS" ] && [ "$(systemctl is-active ufw 2>/dev/null || true)" = "active" ]; then
    printf '\n'
    warn "The ufw firewall service is active, but its rules cannot be read without sudo."
    echo "    Check:  sudo ufw status | grep ${PORT}"
    echo "    Allow:  sudo ufw allow ${PORT}/tcp"
  elif echo "$UFW_STATUS" | grep -q '^Status: active'; then
    printf '\n'
    if echo "$UFW_STATUS" | grep -Eq "^${PORT}(/tcp)?[[:space:]].*ALLOW"; then
      echo "  Firewall:     ufw is active and port ${PORT} is allowed."
    else
      warn "ufw is active and has no rule allowing port ${PORT}."
      echo "    Allow it with:  sudo ufw allow ${PORT}/tcp"
      echo "    (Docker publishes ports past ufw on most setups, so it may work anyway - but add the rule to be sure.)"
    fi
  fi
fi

printf '\n  Backups:      daily into ./backups (keep a copy elsewhere).  Now: ./run.sh backup\n'
if [ -s backups/last-failure ]; then
  warn "The last backup attempt FAILED: $(cut -d' ' -f2- backups/last-failure)  (./run.sh logs backup)"
fi
printf '  Logs: ./run.sh logs     Stop: ./stop.sh\n\n'
