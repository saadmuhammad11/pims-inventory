# Running PIMS Inventory in production

For whoever looks after the server. Everyday use is three commands:

```
./run.sh          start (or update) the whole system on port 5000
./run.sh logs     watch the logs          ./run.sh status   what is running
./stop.sh         stop it (data is kept)
```

## What runs

`./run.sh` starts `docker-compose.prod.yml`:

| Container | What it does | Reachable from |
|---|---|---|
| `web` | nginx: serves the web app, forwards `/api` to the backend | the network, **port 5000** |
| `backend` | the API (2 worker processes) | inside docker only |
| `scheduler` | daily alert check (07:00) and housekeeping (03:30) | inside docker only |
| `db` | PostgreSQL 16 | inside docker only |
| `backup` | daily database dump and photo mirror into `./backups` | inside docker only |

Only port 5000 is published. The data lives in two docker volumes:
`pims_pgdata` (database) and `pims_photos` (photos). `./stop.sh` never removes
them. **`docker compose down -v` would - do not use `-v`.**

`make up` starts the *development* setup instead (hot reload, ports 5173 and
8000, same data). Use one or the other, not both at once.

## Before real use

1. **Change the placeholder secrets in `.env`.** `./run.sh` warns while they are
   still there.
   - `JWT_SECRET`: `openssl rand -hex 32`. Changing it signs everyone out.
   - `SEED_*_PASSWORD`: only used when the database is first created. If the
     system has already been started, change the passwords in the app instead
     (Users -> Reset password, or the user menu -> Change password).
   - `POSTGRES_PASSWORD`: set it **before the first start**. Postgres stores it
     when the database is created; changing `.env` later does not change it.
     To change it afterwards:
     `docker compose -f docker-compose.prod.yml exec db psql -U pims -c "ALTER USER pims PASSWORD 'new-password'"`,
     then put the same value in `.env` and run `./run.sh`.
2. **Decide about the API docs page.** `/api/v1/docs` loads its scripts from a
   public CDN in the browser of whoever opens it. No hospital data is sent,
   but it needs internet access. Set `API_DOCS_ENABLED=false` in `.env` once
   the mobile app is built; `/api/v1/openapi.json` stays available.
3. **Firewall.** If `ufw` is active: `sudo ufw allow 5000/tcp`.
4. **Give the server a fixed address** (a DHCP reservation or static IP), so
   the URL people bookmark and the mobile app's server setting keep working.
5. **Set up an off-machine copy of `./backups`** (see below).

## Backups

The `backup` container makes a backup every day at `BACKUP_HOUR_UTC`
(default 21 = 02:00 in Pakistan), and catches up if the machine was off:

```
backups/
  db/pims-YYYYMMDD-HHMMSS.dump    the whole database (kept BACKUP_KEEP_DAYS, default 30)
  photos/                         a mirror of every photo
```

```
./run.sh backup                   make one now
```

`./backups` is on the **same disk** as the live data. A backup that only
exists there does not survive a disk failure, theft or fire. Copy the folder
to another machine or an external disk on a schedule, for example nightly:

```
rsync -a --delete /path/to/PIMS/backups/ backupuser@nas:/srv/pims-backups/
```

The dumps contain everything, including password hashes: keep the copies as
private as the server.

### Photos

Photos are files in the `pims_photos` volume; the database only holds their
names. The application never changes or deletes a photo once it belongs to an
item, so the mirror in `backups/photos` (new files copied each day) is a
complete backup. A database backup without the photos restores every record
but shows "No image" where the pictures were - back up both.

### Restoring

```
./run.sh restore backups/db/pims-20261117-210003.dump
```

It asks you to type `RESTORE`, takes a backup of the current state first,
replaces the database with the file, brings an older backup up to the current
schema, and copies back any photos that are missing. Everything recorded after
that backup was made is gone from the live system (it is still in the backup
taken just before the restore).

**Moving to a new machine:** install Docker, copy the project folder with its
`.env` and `backups/`, run `./run.sh`, then
`./run.sh restore backups/db/<latest>.dump`.

**Practise a restore** on a spare machine before you need one. A backup that
has never been restored is a hope, not a backup.

## Updating

After changing code or pulling a new version: `./run.sh`. It rebuilds the
images, restarts what changed and applies database migrations. Take
`./run.sh backup` first.

## When something is wrong

| Symptom | Look at |
|---|---|
| Page does not load from another device | Same network? `sudo ufw allow 5000/tcp`? Is the server's IP still the one printed by `./run.sh`? |
| "Cannot reach the server" in the app | `./run.sh status`, then `./run.sh logs backend` |
| Sign-in says "Too many failed attempts" | Wait 15 minutes, or an admin resets the password. Limits: `LOGIN_*` in `.env` |
| Photo upload fails | 15 MB limit (`PHOTO_MAX_UPLOAD_MB`); HEIC is not accepted; disk full? `df -h` |
| No alerts appear | `./run.sh logs scheduler` - look for `alert_check_done` |
| No new files in `backups/db` | `./run.sh logs backup` |
| Disk filling up | `docker system df`; old images: `docker image prune` |

Every API response carries an `X-Request-ID`; the same id is on that request's
lines in `./run.sh logs backend`.

## Settings

All in `.env`, documented in `.env.example`. After changing one: `./run.sh`.

## Known limits

- **No HTTPS.** Traffic on the hospital network is not encrypted. Putting a
  TLS certificate on the server (and setting `HSTS_ENABLED=true`) is the most
  valuable next step for security.
- One server, no failover. Recovery is by restoring a backup.
- AI auto-fill needs a vision model served on this machine (`AI_VLM_*`).
- PDF reports print non-Latin text (e.g. Urdu) as `?`.
