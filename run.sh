#!/usr/bin/env bash
# Starts the whole PIMS Inventory system on one port (default 5000).
#
#   ./run.sh          build, start, migrate, seed if empty, print the URLs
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
HEALTH_URL="http://localhost:${PORT}/api/v1/health/ready"
HEALTH_TIMEOUT=180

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

# Alembic's log lines, without the colour codes.
migrate() {
  "${COMPOSE[@]}" exec -T backend alembic upgrade head 2>&1 | sed 's/\x1b\[[0-9;]*m//g' |
    grep -E 'Running upgrade|ERROR|Error|Traceback' | sed -E 's/^.*(Running upgrade)/    \1/; s/ +\[alembic.*$//' || true
  "${COMPOSE[@]}" exec -T backend alembic current 2>/dev/null | grep -q '(head)' ||
    { show_failure; die "Database migrations did not complete. Run: ${COMPOSE[*]} exec backend alembic upgrade head"; }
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
  "${COMPOSE[@]}" stop web backend scheduler

  step "Restoring $file"
  "${COMPOSE[@]}" exec -T db sh -c '
    set -e
    psql -q -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$POSTGRES_DB\" WITH (FORCE)"
    psql -q -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$POSTGRES_DB\" OWNER \"$POSTGRES_USER\""
    pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-privileges --exit-on-error' <"$file" ||
    die "The restore failed part-way. The database may be incomplete: restore again, e.g. from the backup just taken (see ./backups/db)."
  echo "Database restored"

  step "Starting the application"
  "${COMPOSE[@]}" up -d
  wait_for_backend
  # A backup from an older version is brought up to the current schema.
  migrate
  if [ -d backups/photos ] && [ -n "$(ls -A backups/photos 2>/dev/null)" ]; then
    # Only adds files that are missing; never overwrites or removes a photo.
    "${COMPOSE[@]}" exec -T backend sh -c 'ls /data/photos >/dev/null' &&
      "${COMPOSE[@]}" cp backups/photos/. backend:/data/photos/ >/dev/null 2>&1 &&
      echo "Photos from backups/photos copied back where missing"
  fi
  printf '\n%s%sRestored.%s Everyone must sign in again if the backup predates their session.\n\n' "$BOLD" "$GREEN" "$OFF"
}

# --- sub-commands ---------------------------------------------------------------------
case "${1:-start}" in
  logs)    check_docker; shift; exec "${COMPOSE[@]}" logs -f --tail=100 "$@" ;;
  status)  check_docker; exec "${COMPOSE[@]}" ps ;;
  backup)  check_docker; step "Backing up the database and photos into ./backups"; backup_now
           echo "Copy ./backups to another disk or machine as well: a backup on the same disk does not survive that disk."; exit 0 ;;
  restore) check_docker; shift; restore "$@"; exit 0 ;;
  start)   ;;
  *)       die "Unknown command '$1'. Use: ./run.sh [logs [service] | status | backup | restore <file>]" ;;
esac

step "Checking Docker"
check_docker
echo "Docker $(docker version --format '{{.Server.Version}}'), Compose $(docker compose version --short)"

step "Checking configuration"
if [ ! -f .env ]; then
  cp .env.example .env
  warn "Created .env from .env.example."
  warn "It contains PLACEHOLDER passwords and secrets. Before real use, edit .env and change"
  warn "POSTGRES_PASSWORD, JWT_SECRET (openssl rand -hex 32) and the SEED_*_PASSWORD values."
else
  echo ".env found"
fi
MISSING="$(comm -23 <(grep -oE '^[A-Z][A-Z0-9_]*=' .env.example | sort -u) <(grep -oE '^[A-Z][A-Z0-9_]*=' .env | sort -u) | tr -d '=' | tr '\n' ' ')"
if [ -n "$MISSING" ]; then
  echo "Settings in .env.example that your .env does not have (defaults are used): ${MISSING}"
fi
mkdir -p backups
if [ "$(env_value POSTGRES_PASSWORD)" = "change-me" ] || [[ "$(env_value SEED_ADMIN_PASSWORD)" == change-me* ]]; then
  warn ".env still has placeholder passwords (POSTGRES_PASSWORD / SEED_*_PASSWORD). Change them before real use."
fi
if [[ "$(env_value JWT_SECRET)" == change-me* ]]; then
  warn "JWT_SECRET in .env is the placeholder. Generate one with: openssl rand -hex 32"
fi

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

step "Building and starting containers (the first run takes a few minutes)"
"${COMPOSE[@]}" up -d --build --remove-orphans

step "Waiting for the database and the backend"
wait_for_backend
echo "Backend is up"

step "Applying database migrations"
migrate
echo "Database schema is up to date"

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

step "Waiting for the application on port ${PORT}"
deadline=$((SECONDS + HEALTH_TIMEOUT))
until curl -fsS --max-time 3 "$HEALTH_URL" >/dev/null 2>&1; do
  if [ $SECONDS -ge $deadline ]; then
    show_failure
    die "No healthy answer from ${HEALTH_URL} within ${HEALTH_TIMEOUT}s. See the logs above (or ./run.sh logs)."
  fi
  sleep 2
done
curl -fsS --max-time 3 "http://localhost:${PORT}/" | grep -q '<div id="root"' ||
  { show_failure; die "The API answers but the web app is not being served on port ${PORT}."; }
echo "Healthy: $(curl -fsS --max-time 3 "$HEALTH_URL")"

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
LAN_IP="$(lan_ip)"

printf '\n%s%s  PIMS Inventory is running%s\n\n' "$BOLD" "$GREEN" "$OFF"
printf '  Local URL:    %shttp://localhost:%s%s\n' "$BOLD" "$PORT" "$OFF"
if [ -n "$LAN_IP" ]; then
  printf '  Network URL:  %shttp://%s:%s%s   (open this on phones/laptops on the same network)\n' "$BOLD" "$LAN_IP" "$PORT" "$OFF"
else
  warn "Could not detect this machine's network address (no default route?). Other devices need its IP: http://<this-machine-ip>:${PORT}"
fi
if [ "$(env_value API_DOCS_ENABLED)" = "false" ]; then
  printf '  API docs:     switched off (API_DOCS_ENABLED=false). OpenAPI: http://%s:%s/api/v1/openapi.json\n' "${LAN_IP:-localhost}" "$PORT"
else
  printf '  API docs:     http://%s:%s/api/v1/docs   (the page needs internet access to load)\n' "${LAN_IP:-localhost}" "$PORT"
fi
printf '\n  Admin login:  %s / %s\n' "$(env_value SEED_ADMIN_USERNAME)" "$(env_value SEED_ADMIN_PASSWORD)"
if [ "$SEEDED" = "0" ]; then
  echo "                (from .env - applies only if it has not been changed in the app since first start)"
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
printf '  Logs: ./run.sh logs     Stop: ./stop.sh\n\n'
