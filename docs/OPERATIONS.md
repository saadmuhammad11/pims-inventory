# Running PIMS Inventory in production

For whoever looks after the server. Everyday use is three commands:

```
./run.sh          start (or update) the whole system on port 5000 (HTTPS)
./run.sh logs     watch the logs          ./run.sh status   what is running
./run.sh certs    refresh the HTTPS certificate and reload nginx
./stop.sh         stop it (data is kept)
```

## What runs

`./run.sh` starts `docker-compose.prod.yml`:

| Container | What it does | Reachable from |
|---|---|---|
| `web` | nginx: serves the web app over HTTPS, forwards `/api` to the backend | the network, **port 5000** |
| `backend` | the API (2 worker processes); sends push notifications out | inside docker only |
| `scheduler` | daily alert check (07:00), housekeeping (03:30), area-check rounds (every minute) | inside docker only |
| `worker` | sends area-check photos to the vision model | inside docker only |
| `db` | PostgreSQL 16 | inside docker only |
| `backup` | daily database dump and photo mirror into `./backups` | inside docker only |

Only port 5000 is published, and it speaks HTTPS only (plain `http://` is
redirected). The data lives in two docker volumes: `pims_pgdata` (database)
and `pims_photos` (photos). `./stop.sh` never removes them.
**`docker compose down -v` would - do not use `-v`.**

Two things live in the project folder, not in a volume, and matter as much:

- **`./certs`** - the HTTPS certificate, and with `CERT_MODE=mkcert` the
  certificate authority every device was told to trust (`certs/ca`).
  `certs/ca/rootCA-key.pem` is a secret: anyone holding it can impersonate any
  website to those devices. It lives only in `certs/ca` (folder mode 700, key
  600, readable by the user that runs PIMS - `./run.sh` re-applies that at
  every start) and is **not** in `./backups`. Keep one separate copy with
  `./run.sh ca-export` (see "The certificate authority" under Backups).
- **`.env`** - passwords, `JWT_SECRET`, and the push keys (`VAPID_*`).
  `./run.sh` keeps it readable by its owner only (mode 600).

Every container has a memory limit and rotated logs (5 files of 20 MB each,
so `./run.sh logs` reaches back that far and no further). The limits are in
`docker-compose.prod.yml` (`mem_limit`): backend 8 GB, database 4 GB, worker
4 GB, scheduler 2 GB, backup 1 GB, web 512 MB - far above what each uses
(`docker stats`), there only to stop a runaway. The machine is shared with
the model servers; if it runs out of memory altogether the worker is the
first PIMS container the kernel stops and the database the last.

HTTPS itself - the local certificate authority, setting up devices, and
moving to a real domain - is described in the README, section "HTTPS".

`make up` starts the *development* setup instead (hot reload, ports 5173 and
8000, same data). Use one or the other, not both at once.

## Before real use

1. **Change the placeholder passwords in `.env`.** `./run.sh` warns while they
   are still there. It never prints a password: at the end it lists the
   seeded user names and points at `.env`.
   - `JWT_SECRET`: nothing to do. `./run.sh` generates one the first time
     (when it is missing or still the placeholder) and never replaces a real
     one. To change it yourself: `openssl rand -hex 32`; that signs everyone out.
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
   If the address does change, `./run.sh` (or `./run.sh certs`) issues a
   certificate for the new one; devices keep trusting it, but everyone has a
   new URL - which browsers treat as a new site (sign in, install the app and
   turn notifications on again).
5. **Set up an off-machine copy of `./backups`** (see below), and keep a copy
   of `.env` somewhere safe.
6. **Trust the certificate on every device** that will use the system: open
   `https://<server>:5000/setup` on it. Or plan the move to a real domain
   (README, "HTTPS"), after which no device needs this.
7. **Push notifications.** Set `VAPID_SUBJECT` in `.env` to
   `mailto:<a mailbox PIMS IT reads>`. The server must be able to make
   outbound HTTPS connections to the push services in `PUSH_ALLOWED_HOSTS`
   (Google, Mozilla, Apple, Microsoft); if the hospital firewall blocks them,
   notifications still appear in the app but are not pushed. To not use push
   at all, set `WEB_PUSH_ENABLED=false`.

8. **Area checks.** In the app, *Area Checks > Checklist settings*: give every
   location an area type, and set each person's usual location and shifts
   (*People*). Everyone is asked at every shift until that is done. The
   vision model (`AI_VLM_*`) must be running for photos to be analysed.

## Backups

The `backup` container makes a backup every day at `BACKUP_HOUR_UTC`
(default 21 = 02:00 in Pakistan), and catches up if the machine was off. A
backup made by hand during the day does not replace the night's one. Each
dump is read back (`pg_restore --list`) before it counts.

```
backups/
  db/pims-YYYYMMDD-HHMMSS.dump    the whole database (kept BACKUP_KEEP_DAYS, default 30)
  photos/                         a mirror of every item photo
  last-success                    when a backup last succeeded (seconds since 1970, UTC)
  last-failure                    only while the latest attempt failed: when, and why
```

**Is it working?** `./run.sh status` shows the `backup` container as
`healthy` while the last successful backup is less than 26 hours old, and
`unhealthy` after that. A failed attempt is tried again every half hour, its
reason is in `backups/last-failure` and in `./run.sh logs backup`, and
`./run.sh` prints a warning while that file is there. Look at the status
after the first night, and from time to time.

The mirror in `photos/` only ever gains files: a photo removed from the live
store (an upload that was never attached to an item) stays in the mirror.

Area-check photos are **not** in the backup, on purpose: they are deleted on
a retention schedule and a copy here would outlive it. The records about them
(checks, flags, decisions, issues) are in the database dump.

`.env` is **not** in the backup (it holds the database password in clear).
Keep your own copy: without its `VAPID_*` keys every device has to turn
notifications on again.

### The certificate authority (CERT_MODE=mkcert)

**It is not in `./backups`, on purpose.** Backups get copied to other disks
and machines; the CA's private key, `certs/ca/rootCA-key.pem`, can make a
certificate for any website - banking and email included - that every phone
and PC which trusted PIMS's certificate will accept. So it lives in one
place, `./certs/ca` (folder 700, key 600, the PIMS user only), and you keep
**one** separate copy yourself:

```
./run.sh ca-export /media/<encrypted-usb>/pims-ca
```

Use an encrypted USB stick or disk that is locked away and read by trusted
people only - never a shared folder, a stick that goes around, or a cloud
drive. Do it once (the CA does not change - it is valid for ten years), and
again only if `./certs/ca` is ever re-created. `ca-export` refuses a folder
inside `./backups`.

Without that copy, a rebuilt server makes a new CA and every device has to
install a new root certificate from `/setup` - inconvenient, not a disaster.
(Backups made before 2026-11-24 contained `backups/certs/ca`; `./run.sh`
removes it once it has checked it is the same key as `./certs/ca`.)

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
schema, and copies the item photos in `backups/photos` back into the photo
store (area-check photos are never copied back). Everything recorded after
that backup was made is gone from the live system (it is still in the backup
taken just before the restore).

**Moving to a new machine:** install Docker, copy the project folder with its
`.env`, `certs/` and `backups/` (if `certs/` was lost, copy the CA back from
your `ca-export` copy into `certs/ca`), run `./run.sh`, then
`./run.sh restore backups/db/<latest>.dump`. The new machine has a new
address unless it takes over the old one, so the URL changes (see point 4
under "Before real use").

**Practise a restore** on a spare machine before you need one. A backup that
has never been restored is a hope, not a backup.

## Updating

After changing code or pulling a new version: `./run.sh`. It rebuilds the
images, applies database migrations **before** the new code starts (in a
one-off container, while the old version keeps serving), then restarts what
changed. The `backup` container is restarted every time, so it always runs
the current `scripts/backup.sh`. Take `./run.sh backup` first.

A migration that fails stops `./run.sh` there: the old version is still
running on the old schema. Fix the cause and run it again.

## When something is wrong

| Symptom | Look at |
|---|---|
| Page does not load from another device | Same network? `sudo ufw allow 5000/tcp`? Is the server's IP still the one printed by `./run.sh`? Is the address typed with `https://`? |
| Browser says the connection is not private | The device does not trust the certificate yet: open `/setup` on it. If it did before: has the server's address changed (`./run.sh certs`), is the device's clock right, is the certificate expired (`./run.sh certs` prints the date)? |
| "Turn on notifications" does nothing / state "Certificate not trusted" | Same cause: the certificate must be *installed* on the device; tapping "proceed anyway" is not enough for notifications |
| A user gets no push notifications | Notifications page on their device: state must be **On**. Use **Send me a test notification** there, or (admin) **Test a user's notifications** - the answer says how many devices were reached. `./run.sh logs backend` shows `push_delivered` with counts. `failed` > 0 usually means the server cannot reach the internet |
| iPhone gets no notifications | It must be iOS 16.4+, the certificate fully trusted (Certificate Trust Settings), and the app opened **from the Home Screen** - see `/setup` |
| Notifications stopped for everyone after a change | Were `VAPID_*` in `.env` changed or lost? Each device must turn notifications off and on again |
| "Cannot reach the server" in the app | `./run.sh status`, then `./run.sh logs backend` |
| Sign-in says "Too many failed attempts" | Wait 15 minutes, or an admin resets the password. Limits: `LOGIN_*` in `.env` |
| Photo upload fails | 15 MB limit (`PHOTO_MAX_UPLOAD_MB`); HEIC is not accepted; disk full? `df -h` |
| No alerts appear | `./run.sh logs scheduler` - look for `alert_check_done` |
| Nobody was asked for an area check | `./run.sh logs scheduler` - look for `area_check_round_opened` and `area_check_tick`. Are the shifts switched on (*Checklist settings > Shifts & timing*)? Is the person excused, on leave, or not on that shift (*People*)? |
| Area checks stay "Being analysed" | *Review queue* shows the queue. `./run.sh logs worker` - `area_analysis_put_back` means the vision model cannot be reached (is it running? `AI_VLM_BASE_URL`); `area_analysis_done` shows the time per check. Raise `AREA_CHECK_WORKER_CONCURRENCY` if it is simply slow |
| "Could not be analysed" | *Review queue > Analysis queue > Show* gives the reason; fix it (often: the location has no area type) and tap **Run again** |
| The camera does not open on a phone | The device must trust the certificate (`/setup`): browsers only allow the camera on a trusted HTTPS page. Then allow the camera for the site |
| A photo is refused: "could not be checked for faces" | `./run.sh logs backend` - `area_photo_refused`. The photo is never stored when this happens; that is intended |
| No new files in `backups/db`, or `backup` shows `unhealthy` | `cat backups/last-failure` gives the reason of the last failed attempt; `./run.sh logs backup` the rest. `./run.sh backup` tries one now |
| A container keeps restarting, `docker inspect` shows `OOMKilled` | It reached its memory limit (`mem_limit` in `docker-compose.prod.yml`). Raise it there and `./run.sh`; check `free -h` - the model servers share this machine |
| Requests fail with "idle-in-transaction timeout" in `./run.sh logs db` | Something held a database transaction open for 15 minutes without using it (the limit is set on the `db` service). If it is the area-check worker, `AREA_CHECK_ANALYSIS_TIMEOUT_SECONDS` was raised near that limit: raise the limit too |
| A slow page | `./run.sh logs db` lists every statement that took more than half a second |
| `./run.sh` spends a long time building | The link limits each connection to a few kB/s. `./run.sh` fetches the largest Python packages itself, in many pieces at once (step "Fetching large Python packages", into `backend/wheelhouse`); if that step failed, run `make wheels` and then `./run.sh` again - it carries on where it stopped |
| Disk filling up | `docker system df`; old images: `docker image prune` |

Every API response carries an `X-Request-ID`; the same id is on that request's
lines in `./run.sh logs backend`.

## Settings

All in `.env`, documented in `.env.example`. After changing one: `./run.sh`.

Three are fixed by `docker-compose.prod.yml` for production and ignore
`.env`: `TRUST_PROXY_HEADERS=true`, `CORS_ORIGINS=[]` (the web app and the
API share one address), and the database connections per process
(`DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=10`: four processes, 80 connections at
most, under Postgres's 100). Change those in the compose file.

## Known limits

- **The certificate is from a private authority** (`CERT_MODE=mkcert`) until
  PIMS IT provides a domain and certificate: every device needs the one-time
  set-up at `/setup`. Moving to `CERT_MODE=provided` (README, "HTTPS") removes
  that step and lets `HSTS_ENABLED=true` be switched on.
- **Push needs the internet.** Messages go through the browser vendors' push
  services. Without outbound access notifications are in-app only. Push is
  web push (browsers and the installed web app); a native mobile app will
  need its own channel (FCM / APNs), which the backend is prepared for.
- **An installed app asks for sign-in each time it is opened afresh**, like a
  new browser tab does.
- **Area checks are an aid, not an inspection.** The model misses things and
  flags things that are fine; that is why an administrator decides, and why
  the *AI accuracy* tab exists. Face blurring is thorough but not infallible.
  "Live camera only" is enforced by the web app, not by the API.
- **Area checks ask everyone on a shift at once**, so the analysis queue is
  busiest just after each shift time and item auto-fill is slower then.
  Measured on 2026-11-20 (200 people, 2 photos each, all at once): every
  upload accepted within 5 minutes; the queue cleared at about 490 photos an
  hour with `AREA_CHECK_WORKER_CONCURRENCY=8` (about 50 minutes for those 200
  people). The GPU is the limit. To try the whole flow without waiting for a
  shift: *Checklist settings > Test a check*.
- One server, no failover. Recovery is by restoring a backup.
- AI auto-fill needs a vision model served on this machine (`AI_VLM_*`).
- PDF reports print non-Latin text (e.g. Urdu) as `?`.
