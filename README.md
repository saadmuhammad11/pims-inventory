# PAMS - PIMS Asset Management System

Asset inventory for the Pakistan Institute of Medical Sciences. Staff photograph
an asset, on-machine AI pre-fills what it can read, staff complete the record,
and it lands in a central inventory used for records, audits and planning.

Built so far: sign-in with Admin, HOD (Head of Department) and Staff roles (HODs and staff see
only their own department; each department has one HOD), registering items with photos,
searching and filtering the inventory, QR stickers, repairs, status changes and
transfers with admin approval, an automatic audit trail and admin user management.
Administrators also get a reporting dashboard, Excel export, printable PDF
registers, and daily alerts for warranty, calibration, AMC and service dates.
Existing registers can be imported in bulk from Excel or CSV (Administration →
Import): match the columns, check every row in a dry run, then import.
AI auto-fill from photos is built but **parked** (2026-12-02): the web app
takes no item photos, so it does not run there; the API keeps it for the
mobile app (see below).
ANA, a built-in chat assistant, answers questions about the inventory and how to
use the system; she runs on the same local model, is read-only, and appears
only when a model is configured.
The system is served over HTTPS and can be installed on a phone's home screen;
users can turn on notifications per device (web push) and administrators are
told when new alerts are raised.

| Part | Tech |
|---|---|
| `backend/` | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 |
| `frontend/` | React, Vite, TypeScript, Tailwind, TanStack Query, React Router |
| Runtime | docker compose on an NVIDIA DGX Spark (ARM64) |

## Roles

Three roles. What each may do is defined in one place,
`backend/app/core/permissions.py`. The HOD (Head of Department) is the role
whose value in the API and the database is `manager`; the app shows it as HOD
(2026-12-02). Six departments, one HOD each.

| | Staff | HOD | Admin |
|---|---|---|---|
| Sees | own department's items | own department's items | everything |
| Register items, add photos, log repairs | yes | yes | yes |
| Move an item between in use / in store / under repair | yes | yes | yes |
| Approve status changes and transfers | no | own department only | yes |
| Condemn or dispose of an item (and undo it) | request only | condemn: own department; **dispose: no** | yes |
| User accounts | no | own department's staff: list, add, deactivate, reset password; reactivate only accounts they deactivated | all |
| Dashboard | own department | own department | whole hospital |
| Reports, exports, alerts, import, activity log, categories, departments | no | no | yes |
| Area checks | sends them | sends them | reviews them, manages the checklist |
| Scan a sticker (report a problem) | yes | yes, and approves from the scan | yes (opens the full item page) |
| Stock-take of a room or ward | no | own department's locations | any location |
| Rate an item's condition | no | only if a category expert: their categories, every department | every category; assigns the experts |
| Store catalogue (materials a store keeps - not assets) | sees own department's store | own department's store: add, edit, retire | every store |

**Category experts** (2026-11-27, provisional - built before the client
confirmed the hierarchy) are not a fourth role: an administrator assigns a
**HOD** (only HODs can be experts) to one or more categories. **Only experts (and
administrators) rate condition**: every new item is a rating request for its
category's experts, and they can rate any earlier item of their categories,
in every department (Categories & fields > Experts; the Condition ratings
page).

**HODs** (role value `manager`) were added on 2026-11-17 at the owner's request (the first version
had Admin and Staff only): one per department, to run that department's staff
and requests without an administrator. A department has at most one active
HOD (the database enforces it). An HOD **cannot** see or act on another
department's items, change anyone's role or department, manage other HODs
or administrators, dispose of an item, or reach any administration screen.
Disposal is the administration's alone - including registering an item as
already disposed.

## Quick start: the whole system on one port

```bash
./run.sh
```

That is all. The script checks Docker, creates `.env` from `.env.example` if it
is missing (and tells you to review it), prepares the HTTPS certificate,
generates the push notification keys on first run, checks that port 5000 is
free, builds and starts the containers, applies database migrations, loads the
seed data if the database is empty, waits until the system answers, and prints:

```
  Local URL:    https://localhost:5000
  Network URL:  https://<this-machine-ip>:5000   (open this on phones/laptops on the same network)
  API docs:     https://<this-machine-ip>:5000/api/v1/docs
  Admin login:  admin / <SEED_ADMIN_PASSWORD from .env>

  HTTPS certificate: local authority (mkcert)
    ... open https://<this-machine-ip>:5000/setup on each device ...
    Root CA file:  <project>/certs/ca/rootCA.pem
```

Everything is served from **port 5000, over HTTPS only**: the web app at `/`,
the API at `/api/v1`. Plain `http://` on that port is redirected to `https://`.
Nothing else is exposed - the database and the backend are only reachable
inside docker. The web app calls the API by relative path, so it works under
`localhost`, the machine's LAN address, or any name that points at it.

**Each phone and PC has to trust the certificate once** - open
`https://<this-machine-ip>:5000/setup` on it and follow the steps for that
device. See [HTTPS](#https) below.

| Command | What it does |
|---|---|
| `./run.sh` | Start, or update after a change. Safe to run again at any time |
| `./run.sh certs` | Refresh the certificate (address changed, certificate renewed) and reload nginx. No rebuild |
| `./run.sh logs` | Follow the logs (`./run.sh logs backend` for one service) |
| `./run.sh status` | Show the containers |
| `./run.sh backup` | Back up the database and photos into `./backups` now (also runs daily) |
| `./run.sh restore <file>` | Replace the database with a backup (asks first) |
| `./stop.sh` | Stop everything. Data is kept |
| `APP_PORT=5050 ./run.sh` | Use another port |

If the page does not open from another device, the firewall is the usual
cause: `sudo ufw allow 5000/tcp`.

**Before real use**, change the placeholder passwords and `JWT_SECRET` in `.env`,
and arrange an off-machine copy of `./backups`. See
[docs/OPERATIONS.md](docs/OPERATIONS.md) for backups, restore, updating and
troubleshooting.

**Building the mobile app?** Read [docs/API_GUIDE.md](docs/API_GUIDE.md).

## HTTPS

Browsers only allow installable apps, service workers and notifications on
HTTPS, so the system has no plain-HTTP mode. `CERT_MODE` in `.env` says where
the certificate comes from.

### Now: a local certificate authority (`CERT_MODE=mkcert`, the default)

`./run.sh` uses [mkcert](https://github.com/FiloSottile/mkcert) (inside a
container - nothing is installed on the host) to keep a certificate authority
that belongs to this machine alone, and to issue a certificate covering:

- every LAN address of the machine (docker's own bridges excluded),
- its host name, and `<hostname>.local`,
- `localhost` and `127.0.0.1`,
- anything listed in `TLS_EXTRA_NAMES`.

It issues a new certificate by itself when one of those addresses changes or
the certificate is within 30 days of expiring. The authority stays the same,
so **devices that already trust it need nothing new**.

```
certs/
  ca/rootCA.pem        the root certificate: public, this is what devices install
  ca/rootCA-key.pem    its private key. SECRET. Whoever has it can impersonate
                       any website to every device that trusts this CA.
                       It is never served and never leaves this folder.
  live/                the certificate and key nginx is serving
  public/              what /setup offers for download (the root certificate only)
```

`certs/` is git-ignored. The CA is deliberately **not** in the daily backup:
keep one separate copy with `./run.sh ca-export <folder>` (docs/OPERATIONS.md).

**Every device must trust the root certificate once.** On the phone or PC,
open `https://<this-machine-ip>:5000/setup` (tap through the browser warning
that one time - "Advanced", "Proceed"). The page needs no sign-in, offers the
root certificate for download, shows its fingerprint, tells you whether *this*
device trusts it yet, and has step-by-step instructions for Android, iPhone /
iPad, Windows and Linux.

Proceeding past the warning is **not** a substitute: browsers refuse to
register a service worker on a site with a certificate error, so on a device
that has not installed the certificate the app cannot be installed and
notifications cannot be turned on.

On this machine itself (for a browser running here):

```bash
# Chrome / Chromium / Edge (needs libnss3-tools)
certutil -d sql:$HOME/.pki/nssdb -A -t "C,," -n "PAMS" -i certs/ca/rootCA.pem
# curl and other system tools
sudo cp certs/ca/rootCA.pem /usr/local/share/ca-certificates/pims-root-ca.crt && sudo update-ca-certificates
```

### Production: a real domain (`CERT_MODE=provided`) - prepared, not deployed

With a proper domain name and a certificate from PIMS IT, no device needs any
set-up and the address is a name instead of a number. Nothing in the
application changes; it is four settings.

1. **Domain.** Ask PIMS IT for a sub-domain for the system, for example
   `inventory.pims.gov.pk` (the actual name is theirs to choose).
2. **DNS.** An `A` record for that name pointing at this server's address.
   Give the server a fixed address first (static IP or DHCP reservation). If
   the system stays inside the hospital, the record can live in the hospital's
   internal DNS and point at the private address - but then every device that
   uses the system must use that DNS (hospital Wi-Fi, not mobile data).
3. **Certificate.** Ask PIMS IT for a TLS certificate for exactly that name:
   - the **full chain** as one PEM file (the server certificate first, then
     the intermediate certificates), and
   - its **private key** as a PEM file with no password.

   A certificate from a public authority is trusted by every device as it is.
   One issued by a PIMS internal authority is trusted only by devices that
   already trust that authority (IT normally distributes it to hospital
   devices); personal phones would need it installed by IT's own procedure -
   `/setup` offers nothing in this mode.

   Put the two files where the user who runs `./run.sh` can read them, e.g.
   `certs/provided/fullchain.pem` and `certs/provided/privkey.pem` (`chmod 600`),
   and set in `.env`:

   ```
   CERT_MODE=provided
   TLS_CERT_FILE=certs/provided/fullchain.pem
   TLS_KEY_FILE=certs/provided/privkey.pem
   HSTS_ENABLED=true
   APP_PORT=443
   VAPID_SUBJECT=mailto:<a mailbox PIMS IT reads>
   ```

   Then `./run.sh`. It refuses to start with a certificate that is expired,
   unreadable or does not belong to the key, and prints the names the
   certificate covers and the day it expires. The address becomes
   `https://inventory.pims.gov.pk` (with `APP_PORT=443`; open that port in the
   firewall instead of 5000).
4. **Renewal.** Certificates expire - note the date `./run.sh` prints, and it
   warns from 30 days before. To renew: get the new files from PIMS IT, put
   them at the same paths, and run

   ```bash
   ./run.sh certs
   ```

   which checks them and reloads nginx without stopping anything. If the
   certificate is renewed automatically (an ACME client such as certbot, with
   a DNS challenge when the server is not reachable from the internet), make
   `cd /path/to/PIMS && ./run.sh certs` its deploy hook. An expired
   certificate locks everyone out (with `HSTS_ENABLED=true` there is no
   "proceed anyway"), so put the date in a calendar as well.

**Moving from the local authority to a domain changes the address**, and a
browser treats a new address as a new site: everyone signs in again, installs
the app again from the new address, and turns notifications on again. Do it
once, before wide roll-out if possible. Keep the same `VAPID_*` keys.

## Notifications

Every notification is shown in the app (the bell, and the **Notifications**
page in the user menu). On top of that each user can turn on **push** per
device, and is then told even when the app is closed.

- After sign-in the app explains and offers **Turn on notifications**; the
  browser's own permission prompt appears only after that button is tapped.
- **Notifications** page: the state of this device, a test button, the list of
  the user's devices (each can be removed), and the inbox. Administrators can
  also send a test to any user.
- Tapping a notification opens the page it is about.
- **iPhone / iPad:** iOS only allows web push for apps added to the Home
  Screen (Safari > Share > Add to Home Screen; iOS 16.4+). The app says so once.
- Push keys (`VAPID_*` in `.env`) are generated by `./run.sh` on first run.
  With the development setup (`make up`), copy them from a `.env` that has
  them or run `./run.sh` once.
- **What leaves the machine:** a push message travels through the browser
  vendor's push service (Google, Mozilla, Apple, Microsoft). It is encrypted
  for the receiving browser - the service cannot read it - and it is kept
  short on purpose: alert notifications carry counts ("Calibration due: 2"),
  never an item's name or asset id. The backend needs outbound HTTPS to the
  hosts in `PUSH_ALLOWED_HOSTS` and sends nowhere else. Set
  `WEB_PUSH_ENABLED=false` to switch push off; in-app notifications keep working.

## Area checks

Three times a day (08:00, 16:00 and 00:00 by default) every HOD and staff
member on that shift is notified to photograph the area they are working in.
A vision model on this machine checks each photo against a checklist built
from WHO standards for health facilities, and administrators turn what it
flags into tracked issues. It is a continuous monitoring aid; it does not
replace a formal WHO assessment.

- **Where:** the **Area Checks** section of the menu. Staff: *Submit check*,
  *My history*, *My issues*. Administrators: *Review queue*, *Issues*,
  *Compliance*, *Checklist settings*.
- **Set up first** (administrator, *Checklist settings*): give every location
  an **area type** (a photo taken somewhere without one cannot be checked),
  and under **People** set each person's usual location and the shifts they
  work. Until shifts are set, everyone is asked at all three.
- **Privacy:** every face found in a photo is blurred on the server before the
  photo is stored or shown to the model; the original is held in memory only
  and never written to disk. Detection errs on the side of blurring too much,
  but no detector finds every face - staff should still avoid photographing
  patients. Photos are deleted after a set time (30 days by default); the
  record of the check, the flags and the decisions are kept. Area-check photos
  are deliberately not included in `./backups`.
- **The checklist** (43 items to start with: infection prevention, safety,
  equipment) is edited in the app. Each item names the WHO document it comes
  from; those references are pointers and should be verified against the
  documents before being quoted.
- **Needs the vision model** (`AI_VLM_*`). Without it checks are still
  collected and counted, but nothing is analysed. The `worker` service does
  the analysis; `AREA_CHECK_WORKER_CONCURRENCY` in `.env` sets how many photos
  at once.
- **Comparing models:** put labelled test photos in `backend/eval_area/` and
  run `make eval-area dir=eval_area` (format in
  `backend/app/scripts/eval_area_checks.py`).
- **Sample data** for a demonstration system:
  `docker compose -f docker-compose.prod.yml exec backend python -m app.scripts.seed_area_demo`.
  Never on a system with real records - it cannot be removed.

## Prerequisites

- Docker with the compose plugin
- GNU make (only for the development setup below)

Nothing else is installed on the host; Python and Node run in containers.

## Development setup

For working on the code: hot reload, the web app on port 5173 and the API on
8000. It uses the same database and photos as `./run.sh` - run one or the
other, not both (`./stop.sh` or `make down` first).

```bash
cp .env.example .env      # then set POSTGRES_PASSWORD, JWT_SECRET and the SEED_* passwords
make up                   # build images, start db + backend + frontend, wait until healthy
make migrate              # apply database migrations
make seed                 # departments, categories, and the three SEED_* users
```

Sign in at <http://localhost:5173> with `SEED_ADMIN_USERNAME` / `SEED_ADMIN_PASSWORD`
from `.env`. `make seed` only creates users that do not exist yet, so changing a
`SEED_*` password later has no effect - change passwords in the app instead.
Generate `JWT_SECRET` with `openssl rand -hex 32`.

Then open:

- Web app: <http://localhost:5173>
- API docs (Swagger): <http://localhost:8000/api/v1/docs>
- Health check: `curl http://localhost:8000/api/v1/health`

Set `POSTGRES_PASSWORD` before the first `make up`: Postgres stores it in its
data volume on first start, and changing `.env` later does not change it.

### AI auto-fill (optional, parked)

Parked on 2026-12-02: the web app's Add Item form has no photo step, so
nothing in the web app calls it. The settings below still serve the
mobile app and area checks (the same vision model).

The Add Item form can pre-fill fields by reading the photos with models served
on this machine. In `.env` set `AI_VLM_PROVIDER`, `AI_VLM_BASE_URL` and
`AI_VLM_MODEL` (vision model) and optionally the `AI_OCR_*` values (OCR for the
label photo), then `make up`. A model server running on the host is reachable
from the backend as `http://host.docker.internal:<port>`. With no vision model
configured the form simply works by hand.

To compare models, put test photos with known values in `backend/eval_data/`
and run `make eval-ai dir=eval_data` - the format is described at the top of
`backend/app/scripts/eval_extraction.py`.

### Access from other devices

The development servers (`make up`) speak plain HTTP and listen on `127.0.0.1`
only - on `localhost` browsers allow service workers and notifications without
HTTPS, so everything can be developed there. To try the system from a phone or
another PC, use `./run.sh`: it serves the network over HTTPS on port 5000.
(`BIND_ADDRESS=0.0.0.0` opens the development ports to the LAN, but over plain
HTTP: passwords are readable on the network and phones get no notifications.)

## Everyday commands

| Command | What it does |
|---|---|
| `make up` | Build and start everything |
| `make down` | Stop everything (data is kept) |
| `make logs` | Follow logs from all services |
| `make migrate` | Apply Alembic migrations |
| `make revision m="message"` | Autogenerate a new migration from model changes |
| `make seed` | Load seed data (safe to re-run) |
| `make test` | Backend tests, frontend typecheck and tests |
| `make lint` | Ruff lint + format check |
| `make lock` | Refresh `backend/uv.lock` after changing dependencies |

Backend and frontend source are mounted into the containers and reload on save.
Run `make up` again after changing dependencies.

### Alerts and the scheduler

The `scheduler` service checks every day at `ALERT_CHECK_TIME` (and whenever it
starts) for warranties, calibrations, AMCs and services coming due, and raises
alerts in the app. Lead times are the `ALERT_*_LEAD_DAYS` settings in `.env`;
restart the service after changing them (`docker compose up -d scheduler`).
Calibration, AMC and service dates come from the category fields with the keys
`next_calibration_due`, `amc_expiry` and `next_service_due`.

## For API consumers (mobile app)

- Base URL: `https://<host>:5000/api/v1` (`./run.sh`), or `http://localhost:8000/api/v1` in development
- OpenAPI spec: `/api/v1/openapi.json` (interactive at `/api/v1/docs`)
- Sign in with `POST /auth/login` (`{"username", "password"}`) to get an
  `access_token` (15 min) and `refresh_token` (14 days). Send
  `Authorization: Bearer <access_token>` on every request; no cookies are used.
- On a 401, call `POST /auth/refresh` with the refresh token. It returns a new
  pair and the old refresh token stops working, so store the new one.
- `GET /auth/me` returns the user and a `permissions` list; use it to decide
  what to show.
- Registering an item: `GET /categories` (with each category's custom fields) →
  `POST /photos` (multipart) → `POST /items` with the returned `photo_ids`.
- AI auto-fill: `POST /ai/extractions` with the photo ids, poll
  `GET /ai/extractions/{id}` until it finishes, pre-fill the form from `fields`,
  and pass `ai_extraction_id` to `POST /items`.
- Status changes and transfers (`POST /items/{id}/status-changes`,
  `POST /items/{id}/transfers`) return a request whose `status` is `approved`
  (done) or `pending` (waiting for an administrator).
- QR stickers contain only the asset id (e.g. `PIMS-MED-2026-000123`). Resolve a
  scan with `GET /items/by-asset-id/{asset_id}`.
- Items that came from a bulk import have `is_imported: true` and start without
  photos: list them with `GET /items?has_photo=false` and attach photos with
  `POST /photos` (`item_id` set).
- Alerts (administrators): poll `GET /alerts/summary` for the badge count,
  list with `GET /alerts`, act with `POST /alerts/{id}/acknowledge` and
  `/resolve`. Push delivery is not implemented yet.
- Reports (administrators): `GET /reports/dashboard` for the figures;
  `GET /exports/items` (Excel, same filters as `GET /items`) and
  `GET /exports/asset-register` etc. (PDF) return files.
- Photos, QR images and exported files require the bearer token like every
  other endpoint.
- Every response carries an `X-Request-ID` header; send your own to trace a
  request through the server logs.

## Data

- Database: docker volume `pims_pgdata`
- Photos: docker volume `pims_photos` (mounted at `/data/photos` in the backend)

`make down` keeps both. `docker compose down -v` deletes them.

- HTTPS certificates: `./certs` (see [HTTPS](#https))

All inventory data stays on this machine. The one outbound connection the
system makes is web push - short, encrypted notifications to the browsers'
push services, only if push keys are set (see [Notifications](#notifications)).

## Contributing

Conventions and project rules are in [CLAUDE.md](CLAUDE.md).
