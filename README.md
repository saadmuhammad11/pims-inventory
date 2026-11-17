# PIMS Inventory Management System

Asset inventory for the Pakistan Institute of Medical Sciences. Staff photograph
an asset, on-machine AI pre-fills what it can read, staff complete the record,
and it lands in a central inventory used for records, audits and planning.

Built so far: sign-in with Admin, Manager and Staff roles (managers and staff see
only their own department; each department has one manager), registering items with photos,
searching and filtering the inventory, QR stickers, repairs, status changes and
transfers with admin approval, an automatic audit trail and admin user management.
Administrators also get a reporting dashboard, Excel export, printable PDF
registers, and daily alerts for warranty, calibration, AMC and service dates.
Existing registers can be imported in bulk from Excel or CSV (Administration →
Import): match the columns, check every row in a dry run, then import.
AI auto-fill from photos is built and needs a local vision model to be
configured (see below).
ANA, a built-in chat assistant, answers questions about the inventory and how to
use the system; she runs on the same local model, is read-only, and appears
only when a model is configured.

| Part | Tech |
|---|---|
| `backend/` | Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL 16 |
| `frontend/` | React, Vite, TypeScript, Tailwind, TanStack Query, React Router |
| Runtime | docker compose on an NVIDIA DGX Spark (ARM64) |

## Quick start: the whole system on one port

```bash
./run.sh
```

That is all. The script checks Docker, creates `.env` from `.env.example` if it
is missing (and tells you to review it), checks that port 5000 is free, builds
and starts the containers, applies database migrations, loads the seed data if
the database is empty, waits until the system answers, and prints:

```
  Local URL:    http://localhost:5000
  Network URL:  http://<this-machine-ip>:5000   (open this on phones/laptops on the same network)
  API docs:     http://<this-machine-ip>:5000/api/v1/docs
  Admin login:  admin / <SEED_ADMIN_PASSWORD from .env>
```

Everything is served from **port 5000**: the web app at `/`, the API at
`/api/v1`. Nothing else is exposed - the database and the backend are only
reachable inside docker. The web app calls the API by relative path, so it
works under `localhost`, the machine's LAN address, or any name that points at it.

| Command | What it does |
|---|---|
| `./run.sh` | Start, or update after a change. Safe to run again at any time |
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

### AI auto-fill (optional)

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

By default the web app and API listen on `127.0.0.1` only. To reach them from
the hospital LAN (phones, the mobile app in development), set
`BIND_ADDRESS=0.0.0.0` in `.env` and run `make up` again. Traffic is plain
HTTP, so passwords and tokens are readable on the network; put it behind HTTPS
before using it beyond a trusted network.
(`./run.sh` already listens on the network, on port 5000.)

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

- Base URL: `http://<host>:8000/api/v1`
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

All data stays on this machine: the system calls no external services.

## Contributing

Conventions and project rules are in [CLAUDE.md](CLAUDE.md).
