# PAMS - PIMS Asset Management System

## Purpose

**The system is called PAMS - PIMS Asset Management System** (the owner,
2026-11-27): "PAMS" is the main heading, with the full name written under it
(`SYSTEM_NAME` in `components/PimsLogo.tsx`; sidebar and sign-in page). Use
PAMS wherever the app names itself; PIMS is the hospital.

Inventory system for PIMS (Pakistan Institute of Medical Sciences), a government
hospital in Islamabad. Staff photograph an asset (TV, ventilator, chair, AC, ...),
an on-machine AI model reads what it can from the photo, staff fill in the rest,
and the item is saved to a central inventory the administration uses for records,
audits and planning.

Status: auth, audit trail, admin user management and the core item flow exist
(register an item with photos, search/filter the inventory, item detail, QR stickers).
AI auto-fill from photos is built but **parked** (2026-12-02): the web app
takes no item photos, so nothing there runs it; the API stays for the mobile app.
The item lifecycle is built: repairs, status changes, transfers, admin approvals,
history timelines, replacement-candidate flag.
Admin screens for categories, custom fields, departments and locations are built.
Reporting is built: the administration dashboard, Excel export, PDF reports, and
alerts (daily check in the `scheduler` service, notification panel, alerts page),
equipment downtime and the replacement plan (see "Downtime and replacement
planning").
Bulk import from Excel/CSV is built (column mapping, dry run, error report,
saved mappings); imported items are flagged until they are photographed.
Production setup is built: `./run.sh` (everything behind nginx on port 5000),
daily backups with a tested restore, login rate limiting, idempotent item
creation, security headers. Docs: `docs/API_GUIDE.md` (mobile developer),
`docs/OPERATIONS.md` (running it).
HTTPS is built (`./run.sh` serves HTTPS only: a local mkcert authority now, a
provided certificate for a real domain later), the web app is an installable
PWA, and notifications are built: a per-user in-app inbox plus web push.
Area checks are built: at each shift managers and staff photograph their
surroundings, faces are blurred, a local vision model checks the photo against
a WHO-derived checklist, and administrators turn what it flags into tracked
issues (see "Area checks").
Editing, soft-deleting and locking items are in the web UI (see "Item flow").
The web app is in Urdu and English (see "Area checks": Urdu / English).
Scan (every role: QR stickers and makers' barcodes, problem reports, "this
item is here") and stock-take (physical verification of a location, with PDF
/ Excel reports) are built (see "Scan and stock-take").
Category experts and condition ratings are built (see "Condition ratings") -
provisional: built on 2026-11-27 before the client confirmed the hierarchy
(Lead Users above departments, deputies, the user roster are still open).
The store catalogue is built (see "Store catalogue"): the materials each
store keeps, from the hospital's SAP material sheets - not assets.
Not built yet: email/SMS delivery; push for the native mobile app (FCM/APNs - the
channel layer is ready for it). (The whole-system activity log is the
Activity log page; a deleted item is restored with `POST /items/{id}/restore`.)

## TODO

- **Pin `uv` in `backend/Dockerfile`** (`pip install uv==<version>`; 0.13.8 is
  what the image has now). Left for a planned rebuild on purpose: changing
  that line invalidates the build cache from there on, and every Python
  package is downloaded again over this site's slow link.

## Hard rules

These are not style preferences. Do not break them without the user's explicit say-so.

1. **API-first.** Every capability is a documented `/api/v1` endpoint before any UI
   uses it. A separate developer builds a mobile app against the same API, so:
   - Never assume a browser: no cookie sessions, no CSRF tokens, no redirects as
     control flow, no server-rendered HTML. Auth is `Authorization: Bearer <token>`.
   - Every endpoint has a return type annotation (it becomes the OpenAPI response
     schema), a `summary`, a tag, and Pydantic models for request and response
     bodies. Never return bare dicts or ORM objects.
   - The endpoint function name is the OpenAPI `operationId` (it becomes method
     names in generated clients) - name it deliberately: `list_assets`, `create_asset`.
   - The web app gets no private endpoints. If the frontend needs it, the mobile
     app can call it too.
   - `/api/v1` is a contract. Additive changes only; breaking changes go in `/api/v2`.
2. **No hospital data leaves the machine.** No external AI APIs (OpenAI, Anthropic,
   Google, ...), no cloud storage, no telemetry, analytics or error-reporting SaaS.
   AI inference runs locally on the DGX Spark. The frontend loads nothing from a
   CDN - no web fonts, icon fonts or scripts; all assets are bundled. Backend code
   makes no outbound requests to the internet at runtime - with **one exception
   the owner asked for on 2026-11-19: web push.** `notifications/webpush.py`
   posts notifications, encrypted for the receiving browser, to the browser
   vendors' push services, and only to hosts in `PUSH_ALLOWED_HOSTS`. Keep what
   a notification says to "what kind of thing, how many, where to look" - never
   an item's name, asset id or a person's details. Nothing else may go out.
3. **All schema changes go through Alembic.** Never `Base.metadata.create_all()`,
   never hand-run DDL, never edit a migration that has already been applied
   anywhere - add a new one. Review autogenerated migrations before committing.
4. **ARM64 only.** The host is an NVIDIA DGX Spark (aarch64). Every Docker image
   and every native dependency must have a linux/arm64 build.
5. **Three roles: Admin, Manager and Staff.** Don't add roles. **The Manager
   role is shown as "HOD" (Head of Department)** everywhere people see it
   (the user, 2026-12-02: one HOD per department, six in all); the role
   value stays `manager` in the API and database. Urdu: شعبے کا سربراہ. What each role may do
   is defined once, in `app/core/permissions.py`. (Manager was added on 2026-11-17
   at the owner's request: one per department, running that department's staff
   and requests.)
6. **Every route is authenticated unless it is on the public list** (health, login,
   refresh, logout). `tests/test_permissions.py::test_only_public_routes_work_without_a_token`
   fails if a new route is left open.
7. **Inventory records are never hard-deleted.** Reference data is deactivated
   (`is_active`), records are soft-deleted (`deleted_at`), history tables are append-only.
   One exception the owner asked for on 2026-11-19: **area-check photo files**
   are deleted for good on a retention schedule (`area_reports.apply_retention`).
   Only the files go - every row (the check, the model's verdicts, flags,
   decisions, issues) stays.
8. **Department scope.** Managers and staff see and act on the items their own
   department owns, and nothing else; administrators see everything. Any new
   query that returns items, and any new route that loads one, must go through
   `department_scope` / `can_view_item` in `core/permissions.py`. Another
   department's item is a 404, never a 403. `tests/test_departments.py` covers it.
   One exception the owner asked for on 2026-11-23: **a scan identifies
   another department's item read-only** (`POST /scan`, a stock-take scan and
   its lists) - name, asset id, category, owning department, location and
   status, with no photo, no requests and no actions (`access: "read_only"`).
   Nothing else about that item is reachable.
   A second exception (the user, 2026-11-27, provisional): **a category
   expert sees and rates the items of their categories in every department**
   (`services/condition_ratings.py`: the requests, the rateable list, `POST
   /items/{id}/condition-rating`, the item's rating history) - the same
   read-only item facts (`plan_item`) plus the ratings. The item page, its
   photos and everything else stay a 404 for them.

## Stack

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2.x (sync, psycopg 3), Alembic,
  Pydantic v2, pydantic-settings, structlog. Dependencies managed with uv.
- **Database:** PostgreSQL 16.
- **Frontend:** React 19 + Vite + TypeScript, Tailwind CSS v4, TanStack Query,
  React Router.
- **Runtime:** everything runs in docker compose. Nothing needs installing on the
  host except Docker and make.

## Folder structure

```
docker-compose.yml   DEVELOPMENT: db, backend (--reload), scheduler, worker, frontend (Vite)
docker-compose.prod.yml  PRODUCTION: db, backend, scheduler, worker, backup, web (nginx, HTTPS on :5000)
run.sh / stop.sh     start / stop the production stack (see Running)
scripts/backup.sh    runs inside the `backup` container
scripts/certs/       the certificate tool image (mkcert + openssl) and certs.sh,
                     which run.sh runs in a container (see HTTPS)
certs/               git-ignored: ca/ (the local CA - its key is a secret),
                     live/ (what nginx serves), public/ (what /setup offers)
docs/                API_GUIDE.md (mobile developer), OPERATIONS.md (operator),
                     postman/ (generated Postman collection + environments)
docker-compose.apitest.yml  throw-away API + Newman for `make api-test`
Makefile             the entry point for every routine task
.env.example         all configuration, documented; copied to .env
backend/
  app/
    main.py          create_app() factory; mounts everything under /api/v1
    api/deps.py      DbSession, CurrentUser, require(Permission...)
    api/v1/router.py aggregates endpoint routers
    api/v1/endpoints/  one module per resource
    core/config.py   Settings (env vars) - the only place env is read
    core/logging.py  structlog setup + request logging middleware
    core/security.py password hashing (Argon2) + JWT encode/decode
    core/permissions.py  Permission enum, role -> permissions map, can_edit_item
    db/base.py       declarative Base + constraint naming convention
    db/session.py    engine, sessionmaker, get_db dependency
    db/audit.py      automatic audit_log writer (session event listener)
    services/        business logic: items, custom_fields, photos (image
                     processing), qr (PNG + PDF sticker sheets), asset_id, auth,
                     ai_extraction (background extraction jobs), lifecycle
                     (repairs, status changes, transfers, approvals), scan
                     (scanned codes, problem reports, stock-take)
    ai/              model providers, prompt, parsing, pipeline (see AI auto-fill)
    scheduler.py     the `scheduler` service: APScheduler, runs the alert check
                     and the area-check tick (every minute)
    worker.py        the `worker` service: analyses area-check photos
    vision/          in-process image work: privacy.py (face / text blurring)
    vision_models/   the detector model files (ONNX: YuNet faces, YOLOX people,
                     PP-OCR text), committed - no download
    notifications/   push channels (push.py, webpush.py) for notifications to
                     people; AlertSender registry (see Notifications, Reporting)
    core/clock.py    today()/now() in APP_TIMEZONE
    scripts/         seed.py, eval_extraction.py
    models/          SQLAlchemy models (import each in models/__init__.py)
    schemas/         Pydantic request/response models
    storage/         Storage protocol + LocalStorage; get_storage()
    scripts/seed.py  idempotent seed data
  alembic/           env.py + versions/
  tests/
frontend/
  src/
    main.tsx, router.tsx
    lib/api/client.ts      apiFetch / api.get|post|... - the only place fetch is called
    lib/auth/tokenStore.ts access + refresh token storage
    features/auth/useAuth.ts  current user, login/logout, can(permission)
    components/RequireAuth.tsx  route guard (signed in, optional permission)
    lib/queryClient.ts
    layouts/AppLayout.tsx  sidebar + top bar shell
    components/            shared UI
    features/<name>/       React Query hooks + feature-specific components
    features/items/draft.ts  Add Item form state -> API payload, AI suggestion merge
    components/AuthImage.tsx <img> for API images (fetches with the bearer token)
    lib/push/device.ts     service worker + browser push subscription (no API calls)
    features/notifications/  inbox + device hooks (usePushDevice, syncDevice)
    pages/                 route components
  public/                  served as they are: sw.js (the service worker),
                           manifest.webmanifest, icons/
```

## Running

Two setups share one project name (`pims`) and the same data volumes. Run one
at a time.

- **Production: `./run.sh`** - builds `docker-compose.prod.yml`: the built web
  app and `/api` behind nginx on port 5000 (the only published port), **HTTPS
  only**, no source mounts, no reload. It prepares the certificate and the push
  keys first. Also `./run.sh certs|logs|status|backup|restore <file>`, `./stop.sh`.
  Code changes need `./run.sh` again (it rebuilds). This is also how to try
  anything on a phone.
- **Development: `make up`** - hot reload, ports 5173 / 8000, plain HTTP on
  localhost (where browsers allow service workers without HTTPS), the commands
  below. `make` targets talk to the development containers; they do nothing
  useful while the production stack is the one running.

**Backend tests never touch the live database server** (the owner's rule,
2026-11-24): they run in `docker-compose.test.yml`, a separate project
(`pims-test`) with its own network and an in-memory Postgres, whichever stack
is up: `make test-backend` or
`docker compose -f docker-compose.test.yml run --rm backend pytest`.
`tests/conftest.py` refuses to run anywhere else (`PIMS_ISOLATED_TEST_DB`).
Never point a test, a scheduler or a worker run at the live database to try
something. Frontend:
`docker run --rm -v "$PWD/frontend":/app -w /app node:24-alpine sh -c "npm ci && npx tsc && npx vitest run"`.

```
make up        # build + start, waits until healthy (creates .env if missing)
make migrate   # alembic upgrade head
make seed      # idempotent seed data
make test      # backend pytest + frontend typecheck + vitest
make lint      # ruff check + format check
make logs      # follow logs
make down      # stop (volumes kept)
make revision m="add assets table"   # autogenerate a migration
make lock      # refresh backend/uv.lock after editing pyproject.toml
make eval-ai dir=eval_data   # score AI auto-fill on test photos
```

- Web app: http://localhost:5173
- API docs: http://localhost:8000/api/v1/docs (OpenAPI JSON at `/api/v1/openapi.json`)
- Health: `GET /api/v1/health` (liveness), `GET /api/v1/health/ready` (checks DB)

Both source trees are bind-mounted and hot-reload. Rebuild (`make up`) after
changing `pyproject.toml`/`uv.lock` or `package.json`/`package-lock.json`.
Commands run inside containers: `docker compose exec backend <cmd>`.
Backend tests use a `pims_test` database on the isolated test server
(created and migrated automatically; each test rolls back), never the dev data.
`make seed` creates the users named by `SEED_*` in `.env`.

## HTTPS, the installable app and notifications

- **HTTPS only.** nginx listens with TLS on the one published port; plain
  `http://` there gets a 308 to `https://` (nginx error 497), nothing else.
  `CERT_MODE` (.env): `mkcert` = `./run.sh` keeps a private CA in `certs/ca`
  and issues a certificate for the machine's LAN IPs, host name, localhost and
  127.0.0.1, again whenever those change or it nears expiry; `provided` =
  `TLS_CERT_FILE` / `TLS_KEY_FILE` (a real domain). Both end up as
  `certs/live/cert.pem` + `key.pem`, which is all nginx knows - keep it that way.
  `./run.sh certs` refreshes and reloads nginx. The logic is `scripts/certs/certs.sh`,
  run in the `pims-certs` image (nothing is installed on the host; do not `apk add`
  in that Dockerfile - Alpine's mirror hangs from build containers here).
- **`certs/ca/rootCA-key.pem` is a secret** (it can sign for any site on every
  device that trusts the CA). Only `certs/public` is mounted into nginx
  (`/ca/pims-root-ca.crt`, `/ca/info.json`). Never serve, log or commit anything else
  from `certs/`. It lives only in `certs/ca` (700 / key 600, re-applied by
  `run.sh secure_ca`) and is **not** backed up (the owner, 2026-11-24): the
  operator keeps one separate copy with `./run.sh ca-export <folder>`. Do not
  mount `certs/` into the backup container again.
- **`/setup` is a public page of the web app** (no API route, so the public
  route list in hard rule 6 is unchanged): CA download, fingerprint, a live
  "does this device trust it" check, and install steps per platform
  (`pages/SetupPage.tsx`). Browsers will not register a service worker on a
  site with a certificate error, even after "proceed anyway" - so an untrusted
  device gets no install and no push. The page and the Notifications page say so.
- **HSTS** is sent only with `CERT_MODE=provided` + `HSTS_ENABLED=true`: with the
  private CA it would stop a new device from clicking through to `/setup`.
- **PWA:** `public/manifest.webmanifest`, `public/icons/` (made from
  `assets/pims-logo.png`), `public/sw.js`. The service worker is plain JS,
  served unbundled, and deliberately caches nothing - it only shows pushes and
  handles taps. The manifest's `theme_color` must equal `--color-primary-800`
  (a test checks it). iPhones only allow web push for apps added to the Home
  Screen; `NotificationPrompt` explains that once.
- **Notifying people = `services/notifications.send(db, user_ids, kind=, title=,
  body=, url=)`** - the only way. It writes one `notifications` row per user (the
  in-app inbox: bell + Notifications page), commits, then pushes to each of the
  user's devices. In-app always; push in addition; a failed push never undoes or
  blocks anything (`deliver` never raises). `url` is a path inside the app - the
  deep link. A new kind of notification = a `NotificationKind` value + a
  migration for the CHECK, then one `send` call.
- **Push channels** (`notifications/push.py`): transport only - `send(subscription,
  message)`, raising `SubscriptionGone` (the row is deleted) or `PushFailed`
  (kept, counted). `webpush.py` implements RFC 8291/8292 itself with
  `cryptography` + `httpx`. The mobile app's FCM/APNs channel is a new
  `PushChannelName` + class + one line in `push_channels()`; nothing else changes.
- **Devices** are `push_subscriptions` rows (`POST/GET/DELETE /push/subscriptions`).
  The endpoint is a URL the server will POST to, so `subscribe` only accepts
  hosts in `PUSH_ALLOWED_HOSTS` - do not loosen that. A device belongs to
  whoever registered it last: the web app registers after sign-in when
  permission is already granted (`syncDevice`) and deletes the row at sign-out
  (`releaseDevice`). A session that ends by itself (idle, refresh refused)
  cannot call the API, so `useAuth` clears the query cache and
  `abandonDevice` cancels the browser's subscription if this user owns it
  (`owner` in deviceMemory); the server drops the row at its next push
  (`SubscriptionGone`). Both tables are unaudited (`UNAUDITED_TABLES`) and are
  the exception to "never hard-deleted": they are not inventory records.
- **VAPID keys** are generated by `./run.sh` into `.env` once and never
  replaced (new keys cut off every device). `WEB_PUSH_ENABLED=false` (or no
  keys) = push off, inbox still works.
- **Asking permission:** never call `Notification.requestPermission()` /
  `subscribeBrowser()` except from a button that said what will happen
  (`NotificationPrompt`, Notifications page). `NotificationPrompt.test.tsx` guards it.
- **Deep links:** the service worker posts `{type: 'pims:open', url}` to an open
  window (which is signed in) and falls back to `openWindow(url)`; the path is
  checked to be inside the app on both sides.
- **Test tool:** `POST /notifications/test` - to oneself for everyone, to
  another user with `notifications:test` (admin). Fixed wording on purpose.
- Tests never reach a push service: `conftest.py` blanks the VAPID keys;
  `tests/test_notifications.py` uses a fake channel / fake `httpx.post`.

## Area checks

A monitoring aid, not a WHO assessment. Three sub-systems, each with one
service module; keep them apart.

- **Permissions:** `area_checks:submit` (staff, manager), `area_checks:review`
  and `area_checks:manage` (admin). "Who is asked" = roles that submit but do
  not review (`area_schedule.asked_roles`). An issue's assignee may see that
  issue and its evidence photos, comment, start work and send the "after"
  photo - through `area_issues.can_see`, never by loosening a permission.
- **Reference data** (`services/area_checks.py`, `endpoints/area_checks.py`):
  `checklist_items` (+ `checklist_item_area_types`), `area_check_shifts`, the
  one-row `area_check_settings`, `locations.area_type`, and on users
  `location_id`, `area_check_exempt`, `area_check_exempt_until`,
  `area_check_shift_ids` (NULL = every shift). A checklist item's `code` and
  `domain` never change (flags and the accuracy report are keyed on them).
  Only add items that can be judged from a photograph. **The list is built from
  the documents in `docs/standards/`, never from memory**: nine readers
  extracted every requirement with a verbatim quotation
  (`docs/standards/extracted/`, each quote machine-checked against the text),
  `docs/standards/build/spec.py` says which extracted entries stand behind
  each item, and `python3 docs/standards/build/build.py` generates
  `services/area_checklist_standard.py` and `docs/standards/CHECKLIST.md` (the
  review copy, with what was left out and why). To change the list, change
  the spec and rebuild - do not edit the generated module. `ensure_defaults`
  (run by `./run.sh` at every start) fills empty tables only; an existing
  database is brought up to the list with
  `python -m app.scripts.area_checklist_update --apply` (adds, re-words and
  re-sources; deletes nothing; keeps severity and on/off). Pakistani law comes
  first: waste colours are the Hospital Waste Management Rules 2005's - yellow
  bags for risk waste, white for non-risk, sharps in a yellow container marked
  "DANGER! CONTAMINATED SHARPS" - not WHO's black/brown scheme. The IHRA file in
  `docs/standards/` carries no version or date (downloaded from ihra.gov.pk on
  2026-11-20); if the owner supplies a different revision, re-extract it.
  Things an administrator edits (shift times, window, reminder, retention,
  threshold, due days, text blur) live in `area_check_settings`, not in `.env`.
- **Privacy - the rule that matters most.** `POST /area-checks/photos` takes
  one image as the raw request body. It is read into memory, faces are blurred
  (`vision/privacy.anonymise`), and only the blurred copy is hashed, stored,
  shown or sent to the model. **The original must never be written to disk or
  logged**: that is why the endpoint does not use `UploadFile` (Starlette spools
  those to a temp file) and why nginx has a dedicated `location` for that path
  with `proxy_request_buffering off`. `anonymise` fails closed - any error
  refuses the upload. Two nets, every hit of either blurred: (1) YuNet run several
  times (whole picture at two sizes, a contrast-stretched copy, turned a quarter
  turn each way and upside down for people lying down, a coarse and a fine grid
  of enlarged tiles), boxes enlarged, then detect-and-blur again until nothing
  more is found; (2) a person detector (YOLOX-S, `_people`) whose every person
  gets the head zone blurred (`_head_zones`) whether or not a face was seen -
  that is what covers masks, caps, profiles and turned heads. Measured on 191
  labelled WIDER FACE photos: faces 20 px wide or more, 96.0% covered with
  YuNet alone, 98.6% with both (heavily occluded 79% -> 93%, profile 79% ->
  95%, the "Surgeons" set 91% -> 97%). It over-blurs on purpose; do not trade
  that back for a tidier picture. 2-4 s for a 1920 px photo.
  **The upload holds no database connection while the photo arrives or
  while it blurs** (loading the user opens a transaction: the endpoint
  commits it before reading the body, which a slow phone sends for up to
  `RECEIVE_SECONDS`; `prepare_photo`
  needs no session; the endpoint commits again, blurs on its own pool of
  `AREA_CHECK_BLUR_CONCURRENCY` threads, then `save_photo`). Keep it that way:
  with the connection held, 200 uploads at once exhausted the pool (HTTP 500s).
  Text blur (`blur_text`) is optional and off by default.
  OpenCV 5 has no Haar cascades - do not reach for `CascadeClassifier`. No detector is perfect - do not
  describe it as a guarantee. `tests/test_area_capture.py` checks that what is
  stored contains no detectable face.
- **Capture:** the photo first, then `POST /area-checks/submissions` claims it
  (fresh, own, unused) - the same order as item photos. **One photo per check**
  (`AREA_CHECK_MAX_PHOTOS=1`; the tables hold more, the API and web app accept
  one). **No location step for staff:** `location_id` is optional and defaults
  to the person's assigned location (`area_capture.assigned_location`; with
  none set, the first place of their department that has an area type - else
  its first place - rather than a refusal; since the six-department merge the
  first place is often a plant room with no checklist, 2026-12-07). A
  reviewer corrects it with `PATCH /area-checks/submissions/{id}`
  (`correct_location`: flags move with it and are **never deleted** - the
  owner, 2026-11-24; another kind of area means another checklist, so the
  photo is analysed again and the worker adds only flags the check does not
  already have and merges the verdicts into `results`; refused once a flag
  has been decided; the move is in the audit log and the app log). The staff screen is a card saying whether a photo is due
  (`/my/status`), the Take Photo button, the last three checks, and a
  full-screen camera (`pages/areaChecks/SubmitCheckPage`, `FullScreenCamera`). Live camera only
  is a rule of the web app (`CameraCapture`: `getUserMedia`, no file input);
  the API cannot enforce it, the duplicate check (`dhash`, per person, recent
  days) is the server-side guard. A submission while the person's round is open
  answers that round; any other is an extra check and counts for nothing.
- **Staff history** (`GET /area-checks/my/history`, `area_capture.my_history`,
  `pages/areaChecks/MyHistoryPage`): the person's checks and missed rounds as
  one list - thumbnail, date and time, one mark (`ok` green tick, `problem`
  orange, `missed` grey) and nothing else; the owner asked for exactly that,
  so do not add detail to it. `problem` = a flag not rejected; a check still
  being analysed is `ok`. Tapping the thumbnail shows the photo full screen.
- **Urdu / English** (`lib/i18n/`: `language.ts` the choice, kept in
  localStorage; `staffText.ts` every translated label in both languages;
  `components/LanguageToggle`). The switch is in the top bar for every role
  (the owner asked for it "in all the portals"); until someone chooses, staff
  and managers get Urdu and administrators English (`useShellText`). It
  covers the menu, the top bar's user menu, the Submit check page, the
  full-screen camera and the history - the contents of every other page are
  still English. A new label on those screens goes into `staffText.ts` in both
  languages (a test checks the two match), in simple everyday Urdu, and the
  screen's root carries `lang` / `dir`. Use logical utilities (`ps-`, `text-start`)
  there so the layout follows the direction.
- **The "take a photo" notification** is `ASK_TITLE` / `REMINDER_TITLE` in
  `area_schedule.py`: Urdu first, then English, very short (the owner's
  wording), the closing time as the body. Its link is
  `/area-checks/submit?camera=1`, which opens the full-screen camera at once
  (`SubmitCheckPage` takes the mark out of the address after using it).
- **Rounds** (`services/area_schedule.tick`, every minute from the scheduler):
  all state is rows - `area_check_rounds.opens_at` is unique,
  `area_check_assignments` has `notified_at` / `reminded_at`, a round has
  `closed_at` - and each mark is written in the same transaction as its effect,
  pushes going out only after the commit. So restarts and overlapping runs
  repeat nothing. A window the scheduler slept through entirely opens no
  round: nobody was asked, nobody missed. Never move this state
  into memory or an APScheduler job store.
- **Test rounds** (`area_schedule.start_test_round`, `POST/GET
  /area-checks/test-rounds`, `area_checks:manage`, the "Test a check" tab): a
  round with `is_test` and no shift, opened now for chosen people with its own
  window and reminder. After that the ordinary `tick` runs it, so it tests the
  real path. `_assign` never adds anyone to a test round; inactive, excused
  and non-submitting people are skipped (and reported); compliance and the
  dashboard leave test rounds out. A photo sent in answer is analysed as usual.
- **Analysis** (`services/area_analysis.py`, `app/worker.py`, `ai/area_*.py`):
  the queue is `area_check_submissions` (`analysis_status`); workers claim with
  `FOR UPDATE SKIP LOCKED`, `locked_at` is the lease. One model call per photo
  (the photos of one check side by side; `_model_calls` caps the total with the
  model at `AREA_CHECK_WORKER_CONCURRENCY`),
  prompt built from the area type and that type's active items only
  (`ai/area_prompt.py`). The answer is an object keyed by checklist code - every
  code a required key in the schema - with `status` and `confidence`, and for an
  "issue" also `seen` and `box` (with three items or fewer, i.e. an "after"
  photo, every entry carries `seen`). Keep it that short: the answer is what
  takes the model's time, and spelling out "looks fine" for every item made a
  photo take 1.7 times as long for the same flags. It is validated strictly
  (`ai/area_parsing.py`): exactly one result per code, a box for every issue -
  **never default a missing verdict to "ok"**. Malformed twice = `failed` (an admin re-runs it); model
  server unreachable = put back and retried. Results commit in one transaction.
  A job whose worker died `AREA_CHECK_JOB_MAX_ATTEMPTS` times (lease expired
  each time - e.g. killed for memory) is marked `failed` by `claim_next`, not
  reclaimed for ever. Every write after the model call (`_fail`, `_put_back`,
  the results) first checks, under the row lock, that this worker's claim
  (`locked_at`) still stands. No transaction is held open during the model
  call.
  The model never sets severity: it comes from the checklist item, and only an
  administrator changes it. Low-confidence flags are kept and marked, not dropped.
  A location with no area type has no checklist: the submission is kept as
  `failed` with that reason, the review queue says how many locations are
  unset, and giving the location a type (`PATCH /locations/{id}`) puts those
  checks on the queue (`requeue_for_location`).
  Uses the existing `VisionExtractor` providers; `generate` takes
  `max_output_tokens` because a checklist answer is long.
- **Review and issues** (`services/area_review.py`, `services/area_issues.py`):
  a flag is decided once (`confirmed` / `attached` / `rejected`) and the
  decision is kept - the accuracy report is counted from it. One issue that is
  not closed per (location, checklist item) - a partial unique index - so a
  second flag is attached as evidence (`open_issue_for(lock=True)`: an issue
  closing meanwhile is not attached to). A route that changes an issue loads
  it locked (`_issue(lock=True)`). Issue changes go through
  `area_issues` only; each writes an `area_issue_events` row (append-only).
  Resolving = sending an "after" photo (`resolve_with_photos`); the model
  checks it for that one item and the administrator closes or reopens - but
  not while that check is still queued or running (409). Flags and issues
  carry the checklist item's `source_reference`; the review screens show it.
- **Notifications** carry counts only (hard rule 2): "1 critical issue flagged",
  never the place or what was seen.
- **Retention** (`area_reports.apply_retention`, in housekeeping): clean photos
  after `retention_clean_days`; evidence photos `retention_issue_days` after
  their last issue closes; never while a flag is undecided. `scripts/backup.sh`
  deliberately does not mirror `area-checks/` - a backup copy would outlive the
  retention. Photo responses are `no-store`.
- **Audit:** `area_check_rounds`, `area_check_assignments` and
  `area_check_photos` are unaudited (volume, raw model output); submissions,
  flags, issues and the reference data are audited. A reviewer opening someone
  else's full-size photo is a `photo_view` event.
- **Reports** (`services/area_reports.py`): compliance counts closed rounds
  only (a pending check is neither done nor missed).
- **Comparing models:** `make eval-area dir=eval_area` (labelled photos; see
  the docstring of `scripts/eval_area_checks.py`). `backend/eval_area/` is
  git-ignored. Demo data: `python -m app.scripts.seed_area_demo` (sample
  systems only - it cannot be removed afterwards).
- **Frontend:** `features/areaChecks/` (`api.ts` reference data, `capture.ts`,
  `review.ts`, `reports.ts`, `CameraCapture`, `PhotoWithBoxes`),
  `pages/areaChecks/`. Guides for ANA: `area-checks.md`, `area-checks-review.md`.
- **Building on the slow link:** the connection here gives each TCP connection
  only ~10 kB/s but allows many at once. `scripts/fetch_wheels.py` (run by
  `./run.sh` and `make wheels`, in a container) fetches the largest wheels named
  in `uv.lock` in parallel ranges into `backend/wheelhouse/` (git-ignored,
  checked against the lock's hashes); the backend Dockerfile leaves those
  packages out of `uv sync` and installs them from that folder, which reaches
  the build as the named context `wheelhouse` (`additional_contexts` in both
  compose files - so build with compose, not a bare `docker build backend/`).
  Run the frontend's `npm ci` with patience: npm silently skips an optional
  package it could not download (TypeScript's platform binary is one).
- The worker does not hot-reload: `docker compose restart worker` after
  changing analysis code in development.
- **Load, measured 2026-11-20** (200 checks x 2 photos at once): uploads -
  all accepted in 4 min 50 s (the blur is processor-bound, about 1.4 photos a
  second); analysis - 350 / 490 / 570 photos an hour at 4 / 8 / 16 at once, GPU
  at 96% throughout, so the model server is the limit. A photo that outruns
  `AREA_CHECK_ANALYSIS_TIMEOUT_SECONDS` is put back and redone: keep the timeout
  well above the per-photo time at the chosen concurrency.

## Auth, permissions and audit

- **Tokens:** `POST /auth/login` returns a 15-minute access JWT and a 14-day refresh
  JWT in the response body (no cookies). Refresh tokens are single-use
  (`/auth/refresh` rotates them) and tracked in `refresh_tokens` so they can be
  revoked. The user is re-loaded from the database on every request, so
  deactivation and role changes apply immediately - never trust the role claim
  inside a token.
- **Protecting a route:** take `CurrentUser` for "any signed-in user", or
  `Depends(require(Permission.X))` for a permission (examples at the top of
  `app/api/deps.py`). Check permissions, never `user.role == ...`. A new
  capability means a new `Permission` member added to the role map.
- **Managers** (`Role.MANAGER`, at most one active per department - a partial
  unique index; with six departments a manager runs a whole hospital): staff permissions plus `status:approve`, `transfers:approve`,
  `users:manage_department` and `verifications:manage` (stock-take of their own
  department's locations, `can_verify_location`, with its PDF / Excel report). Those permissions alone are not enough - always ask
  `can_approve_status` / `can_approve_transfer`, which limit a manager to their
  own department and keep **disposal with administrators** (entering or
  leaving `disposed`, and registering an item as already disposed: `POST /items`
  obeys the same rule). `/users` lets a manager list, add, deactivate and
  reset the passwords of their own staff only, and reactivate only accounts
  they deactivated themselves (`users.deactivated_by_id`; one an
  administrator deactivated - or NULL, from before it was recorded - is
  reactivated by an administrator: the owner, 2026-11-24). A manager **cannot**: see or act
  on another department's items; change anyone's role or department; manage
  another manager or an administrator; dispose of an item; use reports,
  exports, alerts, import, the activity log or the reference-data screens;
  review area checks (they send them, like staff). The owner confirmed on
  2026-11-23 that the role stays. The README's "Roles" table says the same for
  people - keep the two in step.
- **Dashboard:** `dashboard:view` (every role); `GET /reports/dashboard` forces a
  non-admin's own department. `reports:view` stays the administration's.
- **Demo data:** `python -m app.scripts.seed_demo` (needs `DEMO_PASSWORD`) adds a
  manager and two staff per department and a sample inventory. Sample data only.
- **Object-level rules** (e.g. staff edit only their own unlocked items) are
  functions in `core/permissions.py` such as `can_edit_item`; call them in the
  endpoint/service after loading the object and return 403.
- **Several users in one browser:** `lib/auth/tokenStore.ts` keeps each user's
  tokens under their own localStorage key and each tab's user in sessionStorage.
  Tabs of one user share tokens (refresh tokens are single-use, so they must); a
  new tab is signed out and shows the sign-in page (the owner asked for this);
  signing out affects that user only. Do not
  read or write the tokens anywhere else.
- **Frontend:** gate menus and routes with `can('permission')` from `useAuth()`
  / `<RequireAuth permission=...>`, using the permission list from `/auth/me`.
  This is presentation only; the API is the security boundary.
- **Activity log = `audit_log`, administrators only** (`audit:view`):
  `GET /audit-log` (`services/audit_log.py` turns rows into one-sentence
  summaries; filters by person, action, record type, item and day) and the
  Activity log page. The table is append-only - triggers reject UPDATE, DELETE
  and TRUNCATE.
  Actions that change no record (sign-in, failed sign-in, sign-out, a report or
  sticker download, asking ANA) are written with `db.audit.record_event`, the
  only place such rows may be written; a new action of that kind needs a new
  `AuditAction` value, a migration for the CHECK, and a line in `_summary`.
  Never put a password or the text of an assistant conversation in an entry.
- **Audit log is automatic.** Every ORM insert/update/delete is written to
  `audit_log` in the same transaction by `app/db/audit.py`. Never write audit
  rows by hand. To keep it working:
  - change audited rows through ORM objects, not `session.execute(update(...))`
    / `delete(...)` (bulk statements bypass it);
  - reassign JSONB values (`item.custom_fields = {...}`) instead of mutating in place;
  - add secret columns to `REDACTED_COLUMNS`.
- **`APP_ENV`** (`development` | `production`; tests run as `test`). Development
  allows weak and placeholder passwords and secrets: the password minimum is 4
  (`schemas/auth.password_min_length`) and the seed scripts create every user
  with `1234` (`scripts/seed.DEV_PASSWORD`; the owner asked for this on
  2026-11-23 while the system is being built). Production refuses to start
  while `JWT_SECRET`, `POSTGRES_PASSWORD` or a set `SEED_*_PASSWORD` is a
  placeholder, shorter than 8 or an obvious default (`core/config.py`; the
  error names the setting, never the value). Do not weaken the production side.
- **Refresh-token reuse:** a refresh token presented more than 60 s after it
  was rotated revokes all of that user's refresh tokens (`services/auth.py`);
  tokens ended by sign-out or a password change do not trigger it.
- **Idle sessions end:** a refresh token unused for `REFRESH_TOKEN_IDLE_HOURS`
  (12) is refused, not revoked (so it does not look like a stolen copy). It
  is what stops a shared ward phone carrying one person's session into the
  next shift - every user's tokens stay in that browser's localStorage.
- Passwords: Argon2 via `core/security.py`; minimum 8 characters (4 in development). Password
  change/reset and deactivation revoke all of the user's refresh tokens. A
  refresh and that "revoke all" both lock the user's row first
  (`auth._lock_user`), so a refresh at the moment of a reset cannot leave a
  live token behind. In production a new account (like a reset one) must
  choose its own password at first sign-in.
  Changing one's own password refuses the same password, and in production a
  weak one (`auth.new_password_problem`) - otherwise the forced change could
  be answered with "1234" again.
- **At least one active administrator, always** (the owner, 2026-11-24):
  `users._keep_an_admin` refuses (409, `LAST_ADMIN`) a role change or
  deactivation that would leave none, under the advisory lock
  `pims:active-admins`; the `users_keep_an_admin` trigger (migration
  d1f8a3b5c602) checks again under the same lock for any other path, so
  two administrators removing each other at once cannot both succeed.
- **Login throttle** locks per username and then per address
  (`login_throttle.lock`, always in that order), so parallel guesses - one
  username, or many usernames from one address - are each counted.
- **Custodians:** `custodian_user_id` must be an active user of the item's
  department (administrators: any active user) - any id would otherwise read
  back the name of every account.

## Database conventions

- `BIGINT` identity primary keys; `timestamptz` everywhere; enums are `StrEnum` +
  `str_enum()` (TEXT with a CHECK), not native Postgres enums.
- Nullable JSONB columns use `JSONB(none_as_null=True)` so Python `None` is SQL NULL.
- `items.department_id` is the owning department; `location_id` is where the item
  physically is and may belong to another department.
- Asset ids come from `services/asset_id.next_asset_id()`:
  `PIMS-{CATEGORY_CODE}-{YEAR}-{6 digits}`, numbered per category code per year
  from the `asset_counters` table (atomic upsert - never compute `max()+1`).
  An asset id never changes, even if the item's category does.
  **No unexplained gaps** (the owner, 2026-11-23: auditors question missing
  numbers). A number is drawn and its item saved in one transaction; a number
  that still ends up without an item goes into `voided_asset_numbers` with the
  reason and the import (`asset_id.void_gaps`), shown in the activity log and
  in the asset register PDF, which lists every number missing from it -
  deleted, voided, or "NOT EXPLAINED" (`asset_id.unaccounted`). Never draw a
  number in a transaction that can commit without its item. Repair counts are `COUNT(*)` over `repair_logs`, never stored.
- **History tables are append-only in the database** (migration
  c4e9a2f6b813): `status_history`, `transfers`, `item_restorations`,
  `ticket_events`, `area_issue_events`, `item_sightings`,
  `voided_asset_numbers` - a trigger rejects UPDATE, DELETE and TRUNCATE, as
  on `audit_log`. Only demo data and tests back-date rows, after
  `db.history.allow_backdating(db)` (`SET LOCAL`, that transaction only;
  deletes stay refused). Never call it from the app. A new history table
  gets the same two triggers. Foreign keys between records are indexed;
  "who did it" user columns (`*_by_id`) are not - nothing searches by them.
- Sequences, extensions, triggers and anything else autogenerate does not see
  are added to the migration by hand, with a matching downgrade.
  `tests/test_schema.py` fails if models and migrations drift apart.

## Item flow

- **Where an item is, always shown** (the owner, 2026-11-27): its location
  when one is defined, otherwise the words "Location not defined" - never a
  blank. Web: `placeLabel` in `features/reference/api.ts` (every screen);
  documents: `exports.NOT_DEFINED` (Excel, PDF register, stock-take, ANA).
  A floor the hospital's lists did not record is stored as "Not recorded"
  and left out of the label. The API keeps returning `null` for no location.
- **No item photos in the web app** (the owner, 2026-11-26: "totally remove"
  them): no thumbnails, "No photo" badges or Photos filter in Inventory, no
  photo panel or "Add photos" on the item page, none on the scan card or the
  dashboard. The API is unchanged (`/photos`, `photo_ids`, `has_photo`,
  `primary_photo_id` stay - `/api/v1` is a contract and the mobile app may use
  them); stored photos are kept. Area-check photos and problem-report photos
  are a different thing and stay.
- **The Add Item form has no photo step** (the owner, 2026-11-24):
  `SHOW_PHOTO_STEP = false` in `pages/items/AddItemPage.tsx` gives Category
  -> Details -> Condition -> Review (Condition only for an expert of the
  category or an administrator - see "Condition ratings"); photos are added afterwards on the item
  page ("Add photos", `POST /photos` with `item_id`). AI auto-fill reads
  photos, so it does not run from that form while the step is off. The API is
  unchanged (`photo_ids` stays optional; the mobile app may still send
  photos first). Setting the flag back to true restores the step and
  auto-fill; `AddItemPage.test.tsx` covers both.
- **Photos are uploaded before the item exists** (`POST /photos` without
  `item_id`), then claimed by `POST /items` via `photo_ids`. This order is what
  lets AI read the photos before the form is filled. Unattached photos are
  private to their uploader. Every upload is validated by decoding it,
  auto-oriented, resized, re-encoded to JPEG with metadata stripped, and
  thumbnailed (`services/photos.py`).
- **Images need the bearer token**, so the web app shows them with
  `<AuthImage path="/photos/12/thumbnail">`, never a bare `<img src>`.
- **Custom fields** are validated in `services/custom_fields.py` against the
  category's `category_fields`. Unknown keys are rejected; values for
  deactivated fields are kept.
- **Validation errors** from services use FastAPI's 422 shape
  (`[{loc: ["body", field], msg}]`, built with `field_error`) so clients parse
  one format; the frontend reads it with `errorMessages()`.
- **Compulsory details:** `ITEM_REQUIRED_FIELDS` (default: make and location -
  the hospital's own list in its master workbook, 2026-11-26; it was make,
  model, manufacture date, purchase date, purchase price) must be filled in to
  register an item (`items.create_item`, 422 otherwise) and cannot be cleared afterwards.
  The bulk import passes `complete=False` and reports missing ones as a warning.
  The Add Item form mirrors the list in `REQUIRED_DETAILS` and
  `REQUIRE_LOCATION` (`draft.ts`) - keep the two in step. Tests run with the rule off (`conftest.py`);
  `tests/test_required_fields.py` covers it.
- **Maintenance records** (`services/maintenance.py`, `GET /maintenance`,
  `GET /maintenance/summary`, `POST /items/{id}/maintenance`): calibrations,
  services and AMCs overdue or coming due, read from the same date fields as the
  alerts (`due_dates`), department-scoped, for every role. Recording the work
  rewrites the item's dates through the ORM, so it is audited. Warranty is not
  maintenance and is not listed. **Off the web app** (the user, 2026-12-02: a
  second way of doing Planned maintenance): no page or menu entry; the API
  stays (contract), and the alerts still read those date fields.
- **Duplicate manufacturer + serial is a warning, never an error.** There is
  deliberately no unique constraint. `POST/PATCH /items` return
  `duplicate_warnings`; `GET /items/duplicate-check` serves live form warnings.
- **Edit / delete / lock in the web app:** `pages/items/EditItemPage`
  (`/inventory/:id/edit`) sends only the fields that changed
  (`draft.toUpdatePayload`) and sends retired custom-field values back so the
  server keeps them; status, department and location are not on it (lifecycle
  dialogs). The Edit button follows the API's `can_edit`; Lock, Unlock and
  Delete follow `features/items/permissions.ts`, which mirrors
  `core/permissions.py` - keep the two and their tests in step. Staff and
  managers edit only unlocked items they registered; only administrators lock
  and delete. `DELETE /items/{id}` takes no reason. An administrator brings a
  deleted item back with `POST /items/{id}/restore {reason}`
  (`lifecycle.restore_item`, the item page's Restore button): exactly as it
  was; the reason and when it had been deleted go into the append-only
  `item_restorations`; requests cancelled by the deletion stay cancelled. Deleting goes through
  `lifecycle.delete_item`: like disposal it cancels the item's pending
  requests and closes its active alerts; a deleted item's requests are then
  visible to administrators only.
- **QR codes contain the bare asset id, not a URL**, at error correction H
  (stickers printed before 2026-11-23 are level M and still read). Clients
  resolve a scan with `POST /scan` (see "Scan and stock-take");
  `GET /items/by-asset-id/{asset_id}` remains for a plain lookup.

## Item lifecycle

- **`services/lifecycle.py` is the only code that changes `items.status`,
  `department_id` or `location_id` after registration**, and it writes the
  `status_history` / `transfers` row in the same transaction. `PATCH /items`
  rejects those fields. Never set them anywhere else.
- **Every status change and transfer is a `change_requests` row.** Ones the
  user may make themselves are recorded as `approved` at once; the rest stay
  `pending` for an admin (`POST /change-requests/{id}/approve|reject`). Clients
  read `status` in the response to know which happened.
- **Rules:** staff move freely between `in_use`, `in_store`, `under_repair`.
  Entering or leaving `condemned` / `disposed` needs `status:approve`. Staff
  transfers need `transfers:approve` unless `TRANSFER_APPROVAL_REQUIRED=false`.
  A reason is always required. One pending request per item and type.
- **Disposed (and deleted) items are read-only for everyone, admins included.**
  Call `lifecycle.ensure_mutable(item, viewer=user)` at the start of any new
  write path that touches an item or its photos/repairs - **before changing
  anything**: it also re-reads the item and locks its row (`SELECT ... FOR
  UPDATE`) until the commit, which is what stops a status change saved at the
  moment of a disposal from writing the item back. `viewer` re-checks
  department scope on that fresh copy (an item transferred away meanwhile is
  a 404 - `services.errors.NotFound`). Anything else read before the lock
  (a repair, an alert, a stock-take, an area-check assignment) is re-read
  under a row lock before it is decided on. Deciding or cancelling a request locks
  the item, then the request (`lifecycle._lock`) - the order every other
  write takes, so nothing deadlocks.
- **Repairs:** `repair_logs.closed_at` NULL = open. Logging with
  `set_under_repair` stores the item's `previous_status`; closing restores it
  unless another repair is still open. Repair count, open count, total cost and
  the replacement-candidate flag are always computed (`lifecycle.repair_totals`,
  `items.annotate_repair_stats`) - never stored.
- **Replacement candidates:** `REPLACEMENT_REPAIR_THRESHOLD` repairs within
  `REPLACEMENT_REPAIR_WINDOW_MONTHS`. Call `annotate_repair_stats` before
  serialising items, or the flag is always false.
- Services raise `ValidationFailed` / `Forbidden` / `Conflict`
  (`services/errors.py`); endpoints wrap calls in `run_service(...)`.

## Scan and stock-take

- **One lookup, `services/scan.find`:** the asset id in capitals (the unique
  index), then `upper(serial_number)` (`ix_items_serial_number_upper`, partial:
  not null, not deleted) - write the conditions exactly that way or the
  indexes stop being used. `tests/test_scan.py` checks the plans on 5,000
  items and that a scan answers in under 300 ms.
- **Every read is logged:** `log_scan` writes one `audit_log` event (action
  `scan`, `entity_type` `scans`, `item_id` in the details when one item
  matched, plus the stock-take and its location). Clients call `POST /scan`
  once per sticker read, never per frame (`createReadGate` in the web app).
- **The read-only exception is rationed:** asset ids are sequential, so typing
  them in a loop would read the whole inventory. `ensure_may_reveal` lets one
  person be shown `SCAN_OTHER_DEPARTMENT_PER_HOUR` (30) other-department items
  an hour (counted as items shown - `revealed` in the scan rows - under a
  per-person advisory lock, so parallel scans cannot all pass), then 429. A
  read-only card carries no condition, photo, requests or actions.
- **Report a problem** (also a fault ticket - see "Fault tickets") opens an open `repair_logs` row through
  `lifecycle.log_repair` (the status does not change), opens the
  ticket that keeps the problem type, note and photo (one record, not a
  separate problem report - merged 2026-12-02), claims the photo (fresh, own, unattached - never
  primary) and notifies the department's manager and the administrators
  (`problem_report`, a count and a link only). **"This item is here"** is an
  `item_sightings` row: it never moves the item. Off the web app since
  2026-12-02 (nothing read the rows; stock-take does the job); the API stays.
- **Stock-take** (`verifications`, `verification_entries`): one open count
  per location (partial unique index). Scans add `found` / `elsewhere` rows;
  `finish` writes `missing` rows for what is registered at the location (not
  deleted, not disposed, any department) and not scanned; after that the lists
  are fixed. Cancelled counts are kept. "Move here" is an ordinary transfer
  that keeps the owning department. Reports: `pdf_reports.verification_report`
  and `exports.verification_workbook`, under `/exports/verifications/{id}/`.
- **Frontend:** `pages/scan/ScanPage` (in the first download - the staff
  path), `VerificationsPage`, `VerificationPage`; `features/scan/`
  (`ScannerView` the full-screen camera, `detect.ts` BarcodeDetector or the
  bundled `@zxing/library` loaded on demand - no CDN, no wasm;
  `feedback.ts` beep + vibration made in code, no sound files;
  `ScanItemCard`, `ProblemForm`, `TypeCode`). Labels are in `staffText.ts`.
  Administrators go straight to the full item page after a scan; staff and
  managers get the card. `decode.test.ts` reads the sticker fixtures in
  `features/scan/fixtures/` (clean, dim, turned, scratched, EAN-13).

## Managed lists and the master workbook

- **Lists** (`models/lists.py` `list_values`, `services/lists.py`,
  `endpoints/lists.py`, `pages/admin/ListsPage`): item names (optionally per
  category), manufacturers, suppliers & contractors, funding sources and
  hospital components (`ListKind`). Reading: every signed-in user; changing:
  `reference:manage`. One spelling per list (unique on `lower(value)`);
  retired with `is_active`, never deleted.
- **The item fields stay free text** (changing them to ids would break
  `/api/v1`). `items.create_item` / `update_item` and the import save a typed
  value in the list's spelling (`lists.Matcher`: any capitals, or an alias no
  other value claims); anything else is kept as typed - the "Other" choice -
  and shows up in `GET /lists/{kind}/unlisted` for the administrator. Items
  hold the text, so renaming or retiring a value changes no record. The web
  forms offer a list with `ListTextField` (a `<datalist>`).
- **`departments.hospital_component`** (Islamabad Hospital (Main), Children
  Hospital, ...) - matched to the hospital_component list the same way.
- **The hospital's master workbook** (`PIMS_Inventory_System_Master.xlsx`,
  returned 2026-11-26: their categories, fields, lists, departments,
  locations and a 79-line engineering inventory) is loaded with
  `python -m app.scripts.load_master_workbook --file - --as <admin> --report
  /tmp/r.xlsx [--apply] < book.xlsx` (dry run without `--apply`; re-running
  repeats nothing). Its choices - category codes, which department owns and
  looks after what, audit names mapped to the Item Names list, one item per
  unit, lots kept whole - are constants at the top of the script, and the
  report lists every line and decision. **Six hospital components** (the
  hospital, 2026-12-02: Islamabad Hospital, Children Hospital, MCH, Cardiac
  Center, Burn Care Center, New 200 Bedded Emergency) are `HOSPITAL_COMPONENTS`,
  not the sheet's nine; departments of the retired ones are placed by
  `DEPARTMENT_COMPONENTS`. Items go in through
  `services/imports` (one batch per category). The workbook is hospital
  data: it is not committed.
- **Import locations:** a location of another department is found by its
  full label ("Block, Floor F, Room") - plant rooms are looked after by
  engineering while a ward's items sit there; a bare room name is matched
  in the row's own department only.

## Reference data admin

- **Endpoints** are in `endpoints/reference.py`, rules in `services/reference.py`,
  all behind `reference:manage`. Lists take `include_inactive=true` for the admin
  screens; without it only active rows are returned (what forms use).
- **Nothing is deleted.** Categories, fields, departments and locations are
  switched off with `is_active`. A deactivated field disappears from forms; the
  values items hold for it are kept and still accepted.
- **Category code is locked once any item exists** (deleted items count - their
  asset ids live on). `CategoryRead.code_locked` / `item_count` tell clients.
- **A field's `key` never changes.** It is generated from the label on create
  (`key_from_label`; mirrored for display by `keyFromLabel` in the frontend -
  keep the two and their tests in step).
- **Changing a field's type, or removing select options, when items hold values:**
  every stored value must convert losslessly (`convert_value`) and the request
  must carry `confirm_conversion: true`; otherwise 409 and nothing changes.
  `GET /category-fields/{id}/usage` gives the count to show before confirming.
  Do not add lossy conversions.
- **Frontend:** `pages/admin/CategoriesPage`, `CategoryFieldsPage`,
  `DepartmentsPage`; hooks in `features/reference/api.ts`. Field order is
  drag-and-drop via `useDragReorder` (pointer events, so it works by touch; arrow
  keys on the handle). `FormPreview` renders with the same `CustomFieldInput` as
  the Add Item form - change field rendering there, never in the preview.

## Reporting: dashboard, exports, alerts

- **Permissions** (admin only): `reports:view` (dashboard), `exports:create`
  (Excel + PDF), `alerts:manage` (see, acknowledge, resolve, run the check).
- **Dashboard:** `GET /reports/dashboard?department_id&category_id` returns
  everything in one `DashboardRead` (`services/reports.py`). Deleted items are
  never counted; condition, due dates and replacement candidates cover items
  *in service* (not condemned/disposed). The dashboard's replacement list is
  wider than `is_replacement_candidate`: frequent repairs **or** condition <=
  `REPLACEMENT_CONDITION_MAX`, each row saying which.
- **Inventory filters are one dependency** (`api/item_filters.py`), shared by
  `GET /items` and `GET /exports/items`, so "export what I see" is the same
  query string. Add a new filter there, never in one endpoint only.
- **Excel** (`services/exports.py`, openpyxl): core columns, then one column per
  custom-field key of the categories present. Strings are written as text, never
  formulas (a cell starting with `=` must stay inert) - keep `_write` for every cell.
- **PDF reports** (`services/pdf_reports.py`, reportlab): a report function returns
  a `Report` (columns + sections); `render` adds the header on every page -
  organisation, title, scope, "Generated <when> by <name (username)>", page x of
  y - and the signature block. New report = new function + endpoint under
  `/exports/`. Built-in fonts are Latin-1 only: other scripts print as `?`.
- **Use `core/clock.today()`** for "today" in anything date-driven (containers run
  in UTC; `APP_TIMEZONE` is the hospital's day).
- **Due dates** (`services/due_dates.py`) are defined once for alerts and the
  dashboard: `items.warranty_expiry`, plus custom fields recognised **by key** -
  `next_calibration_due`, `amc_expiry`, `next_service_due` - on any category
  where that key is an active date field. **Only warranty raises alerts and
  counts on the dashboard** (`ALERT_SOURCES`; the user, 2026-12-02):
  calibration, service and AMC are Planned maintenance's - two warnings
  from two dates for one job was the redundancy. `SOURCES` stays whole for
  `GET /maintenance` (contract). An active alert of a retired kind is closed
  by the next check (`_retire`). The Alerts page has no Kind filter.
- **Alerts** (`services/alerts.py`): one row per (item, kind, due date), unique.
  `check()` raises alerts inside each kind's lead time (`ALERT_*_LEAD_DAYS`) and
  dismisses active ones whose date changed or whose item left service. It is
  idempotent and never reopens a closed alert. Lapsed warranty/AMC dates older
  than 30 days raise nothing; overdue calibration/service always does.
  Statuses: `open` -> `acknowledged` -> `resolved` (by a person), or `dismissed`
  (by the check). Alerts are never deleted.
- **Scheduler:** `app/scheduler.py` runs as its own compose service (so the job
  runs once however many API workers exist): daily at `ALERT_CHECK_TIME`, and
  once at start-up. It does not hot-reload - `docker compose restart scheduler`
  after changing alert code. `POST /alerts/check` runs the same job on demand.
- **Telling people:** after a check that created alerts, `run_check` sends one
  notification (counts per kind, link `/alerts`, no item names) to everyone
  with `alerts:manage` - see "Notifying people" above.
- **Alert senders** are something else: operator-level sinks implementing
  `notifications.base.AlertSender` (`name`, `send(messages)`), registered in
  `notifications/__init__.py` and switched on with `ALERT_CHANNELS`. Only
  `log` exists. Email/SMS would send data off the machine: that conflicts with
  hard rule 2 and needs the user's explicit decision first.
- **Dashboard page** (`pages/dashboard/AdminDashboard.tsx`): a navy hero band
  (`.page-bleed` runs it edge to edge; five headline figures that count up once
  and link to the filtered inventory) over cards of deliberately different sizes.
  Charts are in `components/dashboardCharts.tsx` (donut, condition heat strip,
  area chart, ranked bars) and share one look. Status and condition colours are
  the semantic tokens (`condition-1..10` for the strip); plain series use brand
  colours. "Since last month" comes from `DashboardRead.previous_month`, rebuilt
  from registration dates and `status_history` - only total, in use and under
  repair have a history, so only those show a change.
- **Frontend:** `pages/DashboardPage` (admin dashboard, or shortcuts for staff),
  `pages/admin/ReportsPage`, `pages/AlertsPage`, `components/NotificationBell`
  (everyone's notifications, plus the alerts panel for those who manage them);
  hooks in `features/reports/api.ts` and `features/alerts/api.ts`. Files are
  downloaded with `useDownload` (they need the bearer token, so never a plain
  link). Charts are `components/dashboardCharts.tsx` - hand-drawn, no chart library.

## Planned maintenance (preventive schedules)

The owner's choices, 2026-11-24: tasks per category with per-item override.

- **Tables** (`models/pm.py`): `pm_tasks` (category, name - unique per
  category case-insensitively, `interval_months` 1-120, `is_active`; never
  deleted), `pm_item_settings` (one item's own interval or task switched
  off), `pm_records` (done_on, **due_on kept with it**, notes, vendor, cost;
  removed only with `deleted_at`), `pm_due_notices` (unaudited; one row per
  item/task/due date/level so the daily check notifies once).
- **Rules** (`services/pm.py`): next due = last done + interval
  (`add_months`, end-of-month safe); never done = from the purchase date,
  else the registration date (old machines with nothing recorded show as
  overdue - deliberate). Due soon = within `PM_DUE_SOON_DAYS` (30); on time
  = done within `PM_GRACE_DAYS` (7) of `due_on`. Items in service only.
  A record cannot be in the future or before the last one.
- **API** (`endpoints/pm.py`): category tasks (`reference:manage`), an
  item's schedule (`GET /items/{id}/pm`), its own setting
  (`PUT /items/{id}/pm/{task_id}`, `items:edit_any`), records
  (`POST .../records`, `repairs:log`, through `ensure_mutable(viewer=)`),
  the department-scoped `GET /pm/due` and `/pm/summary`, and
  `GET /reports/pm-compliance` (`reports:view`).
- **Notifications:** `notify_due` runs after the daily alert check; kind
  `maintenance`, counts only, to the department's manager and the
  administrators, link `/maintenance/planned`.
- It is separate from "Maintenance records" (`services/maintenance.py`,
  dates held in custom fields); that one is off the web app since 2026-12-02 -
  Planned maintenance is the way to schedule calibrations, services and AMCs.
- **Frontend:** `features/pm/` (api, components: `ItemPmSection`,
  `PmRecordsTimeline`, `PmTasksDialog`), `pages/PlannedMaintenancePage`.
  ANA: `planned-maintenance.md`.

## Condition ratings (category experts)

The user, 2026-11-27, built before the client answered (the client's note
listed Staff, Category Experts, Department Head, Admin, and asked whether
Lead Users are needed above departments). Then: "the normal staff member or
a manager won't rate the quality of the item; the category expert will
receive new requests to rate items when added, and will also be able to rate
previous items."

- **Only category experts rate condition** - and administrators. **Only a
  manager can be an expert** (the user, 2026-11-27: the Users form shows
  "Category expert for" only for the Manager role; `ONLY_MANAGERS`; a
  manager changed to another role loses the categories). An expert
  is an assignment, not a role (hard rule 5 stands): `category_experts`
  (user, category; ended with `removed_at`, partial unique index on the
  current one), managed with `reference:manage` (`GET/POST
  /category-experts`, `DELETE /category-experts/{id}` - a soft end; or
  `expert_category_ids` on `POST /users` / `PATCH /users/{id}` - the user
  forms' "Category expert for": `set_expert_categories` replaces the list,
  and becoming an administrator ends it). Managers
  hold `conditions:rate` (staff do not), which does nothing until they are
  assigned; administrators hold `conditions:rate_all` and are not assigned.
  `GET /auth/me` returns `expert_category_ids`. Frontend: `canRate` /
  `isRater` in `features/conditionRatings/api.ts` mirror
  `condition_ratings.can_rate` - keep them in step.
- **`items.create_item` / `update_item` refuse `condition_rating` (422)**
  from anyone who may not rate the item's (new) category, and refuse
  clearing a rating. The bulk import is admin-only, so it may rate.
- **`condition_ratings` rows:** a new item without a rating opens a
  `pending` request (`request`; one per item, a partial unique index; it
  follows the item if its category changes; none for an item registered as
  disposed). A rating - from the item forms by a rater, or `POST
  /items/{id}/condition-rating` (`rate_item`, after `ensure_mutable` with no
  `viewer`: the scope exception) - fulfils the request or adds a `rated`
  row, and is written to `items.condition_rating` through the ORM (audited).
  Rows are kept: the item's rating history. The migration opened a request
  for every existing unrated item in service, so experts start with the
  backlog.
- **Notifications** (kind `condition_rating`, counts only): the category's
  active experts when requests are opened - the administrators while it has
  none - sent after the commit from ids kept in `db.info`
  (`condition_ratings.notify_new`, called by the item endpoints; the import
  does not notify, its requests just appear in the queue).
- **Reading:** `GET /condition-ratings` (pending requests this user may
  fulfil / `rated`), `/summary`, `/items` (everything rateable, every
  department), `GET /items/{id}/condition-ratings`;
  `ItemDetail.condition_assessment` (pending, rated_by, rated_at, note,
  can_rate - additive).
- **Frontend:** `features/conditionRatings/` (`api.ts`, `RateDialog`,
  `ConditionAssessmentNote` under the item's condition, `ExpertsDialog` on
  Categories & fields), `pages/ConditionRatingsPage` (To rate / All items /
  Rated; sidebar entry only for raters). The Add Item form has a Condition
  step only for a rater of the chosen category (`stepsFor`); the Edit form
  shows the rating read-only to everyone else. Urdu in
  `lib/i18n/ur/conditionRatings.ts`. ANA: `condition-ratings.md`;
  `roles.md`, `register-item.md` and the README "Roles" table say the same.

## Six departments, units and stores

The hospital, 2026-12-02: **only six departments** - Islamabad Hospital
(Main), Children Hospital, Mother & Child Health (MCH), Cardiac Center, Burn
Care Center (BCC), New 200 Bedded Emergency (codes D-IH, D-CH, D-MCH, D-CC,
D-BCC, D-NBE; the name is also the department's `hospital_component`). The
wards and units loaded earlier as departments are now **`locations.unit`**
(nullable text; unique with department, block, floor, room), shown as
"block, unit, floor, room" (`exports.place_label`, `locationLabel` in the
web app) and filtered with `GET /items?unit=` ("Ward / unit" in the
Inventory filters). Do not add departments for wards or units.
Items with no location are not given a made-up one: `GET /items?has_location=false`
("Location: Location not defined" in the filters) finds them.
`app/scripts/place_register_items.py` put the register items whose room was
unknown at the ward the register names (2026-12-02, 445 items); the rest
(700 telephones and 8 plant items from audit lines with no place) wait for a
person to place them.
`app/scripts/hospital_departments.py` holds the six and the old -> new
mapping (`target`, `unit_name`, `STORE_NAMES`); `app/scripts/merge_departments.py`
moved the live data (dry run without `--apply`): places got the unit, items
moved by recorded lifecycle transfers, people and stores moved, the old
departments switched off (never deleted - history points at them). The
loaders write the same layout. Import matching takes the full label, or a
shorter one (no unit, the room, "unit, room") only when it fits one place of
the department - an ambiguous one is a warning, never a guess.

## Store catalogue

The user, 2026-12-01: the stores' material sheets (SAP material-master
template, "ALL DEPARTMENT CLIENT DATA.zip") are stored, not dropped.
**A store belongs to a department** (2026-12-02: stores are not departments;
a department may have several).

- **Not assets.** `stores` (`models/stores.py`: code, name, department,
  `is_active`) and `store_materials`: one row per material per store
  (`store_id`): name, code, material type, material group, unit,
  `price_control` (`moving_average` / `standard` = SAP V / S), notes. No
  asset id, sticker, quantity or condition; never counted in the inventory,
  dashboard or reports. One name per store (unique on `store_id,
  lower(name)`). Retired with `is_active`, never deleted; audited like every
  record ("store" / "store material" in the activity log).
- **Permissions:** `stores:view` (every role), `stores:manage` (managers,
  administrators) for catalogues; adding, moving or retiring a store is
  `reference:manage`. Scope follows `department_scope` on the store's
  department: managers and staff their own department's stores,
  administrators every store; another department's store or material is a
  404, creating in another department's store a 403
  (`services/stores.can_view` / `can_manage`).
- **API** (`endpoints/stores.py`): `/stores` (list, create, patch) and
  `/store-materials`: paged list (filters store, department, search, group,
  type, `ungrouped`, retired), `/summary` (per store, counts per group -
  "Not grouped" for none), get, create (`store_id`; `department_id` alone
  still accepted when that department has exactly one store), patch.
- **Frontend:** `features/stores/api.ts`, `pages/StoresPage` (`/stores`;
  store picker, group chips, search, Show retired, Add material / Edit /
  Retire / Bring back by `can_edit`). Menu label in `staffText.ts`. ANA:
  `store-catalogue.md`.
- **Loading the sheets:** `python -m app.scripts.load_store_catalogue --dir
  <folder> --as <admin> --report /tmp/r.xlsx [--apply]` (dry run without
  `--apply`; re-running adds only what is missing). Which file goes to which
  store, and the stores it creates (`D-STR-01..06`, belonging to D-IH, the
  Children Hospital Store to D-CH), are the constants at the top. It leaves
  out the template's example rows (Pen Ball Point Blue, Notebook A4, LED
  Bulb 12W, USB Keyboard), merges repeated names, and skips "Harticulure 2
  Store" (a copy of the Engineering Store file - to be confirmed by the
  hospital). The Radiology `.xls` is read from an `.xlsx` copy (the image
  has no `.xls` reader). The clinical equipment registers of the same zip
  are loaded as items by `load_department_registers`.

## Fault tickets

The owner, 2026-11-24: tickets go to the item's department manager and the
administrators. No new role and no exception to hard rule 8.

- **Tables** (`models/tickets.py`): `tickets` (one per reported problem and its
  repair: `problem_type`, `note`, `photo_id` - the report itself, since
  2026-12-02 there is no `problem_reports` table; status open / assigned / in_progress / waiting_vendor / resolved /
  cancelled; assignee; `closed_at`), `ticket_events` (append-only history:
  created, assigned, status, comment, resolved, cancelled).
- **Rules** (`services/tickets.py`): `scan.report_problem` creates the ticket
  in the same transaction. `tickets:manage` (managers - own department via
  `can_view_item` - and administrators) assigns (to an active person of the
  item's department or an administrator) and cancels (removes the repair via
  `lifecycle.delete_repair`). The assignee or a manager changes status and
  resolves (closes the repair via `lifecycle.close_repair`; the ticket is
  marked resolved first so the repair's hook does nothing more). Closing or
  removing a repair elsewhere resolves / cancels its ticket
  (`on_repair_closed`, `on_repair_removed`, called from `lifecycle`).
  Disposing an item closes its open repairs and cancels their tickets
  (`lifecycle._close_open_repairs`, `on_item_disposed`) - afterwards the item
  is read-only and they could never be closed. A ticket loaded for a change
  locks its item first, then itself (`tickets.load(lock=True)`): the order
  closing a repair takes (item, repair, ticket); the other way deadlocked.
  Anyone who can see it comments. Visibility = can see the item and is the
  reporter, the assignee or manages it; anything else is a 404.
- **Notifications** (kind `ticket`, no item names): the assignee when
  assigned; reporter and assignee when it changes. The problem-report
  notification links to `/tickets/{id}`.
- **Frontend:** `features/tickets/api.ts`, `pages/TicketsPage` (reported by
  me / assigned to me / to handle), `pages/TicketPage`; the scan screen's
  "Follow it: T-000123". ANA: `fault-tickets.md`.

## Service contracts (AMC / CMC / warranty)

The owner chose the full SLA, 2026-11-24. **Removed from the web app on
2026-12-02** (the user; no contract had been entered): no pages, menu entry
or item panel, no daily expiry notices (`scheduler.alert_check`), no ANA
guide. The API, tables and `services/contracts.py` stay (`/api/v1` is a
contract); what follows describes them.

- **Tables** (`models/contracts.py`): `contracts` (vendor, `contract_type`,
  reference, start/end, cost, `response_days`, `uptime_percent`,
  `pm_included`, notes, `is_active` - never deleted), `contract_items`
  (covered items; taken off with `removed_at`, partial unique index on the
  current link), `contract_notices` (unaudited, notify once per milestone).
- **Permission** `contracts:manage` (administrators) for everything except
  `GET /items/{id}/contracts`, which follows the item's scope.
- **Performance** (`services/contracts.performance`, in `GET /contracts/{id}`):
  over start..min(end, today). Response = repairs of covered items with
  `vendor_called_on` in the period: within promise if `attended - called <=
  response_days`; a breach if later, or not attended, still open and already
  past the promise. Uptime per covered item = the downtime report's own
  arithmetic (`downtime.repair_span` + `merged_days`) - never a second way
  of counting days down.
- **Status:** not_started / active / expiring (<= 60 days) / expired /
  cancelled. The daily check (after alerts and PM) notifies administrators
  at 60, at 30 and on expiry (up to 30 days after), counts only, kind
  `contract`.
- **Frontend:** none since 2026-12-02 (git history has
  `features/contracts`, `ContractsPage`, `ContractPage`).

## Downtime and replacement planning

Both for the administration (`reports:view` to see, `exports:create` for the
PDF / Excel); the owner chose each rule on 2026-11-24.
**Switched off in the web app on 2026-12-02** (the user): no item had a
purchase cost or a condition rating, so both printed empty reports. The
pages are kept but unrouted (`router.tsx` says so) and off the menu; the API,
exports and ANA's tools stay. Route them again once costs are loaded.

- **Critical equipment = a category flag** (`categories.is_critical`), set in
  Categories & fields. Not per item.
- **Downtime** (`services/downtime.py`, `GET /reports/downtime`,
  `/exports/downtime/{pdf,xlsx}`, `pages/admin/DowntimePage`): days out of
  service **come from the repair log**, not status history: a repair runs
  `[repair_date, repair_date + downtime_days)` once closed (closing fills
  `downtime_days`; the day it was closed if missing), to today while open;
  one item's overlapping repairs are merged (`merged_days`), clipped to the
  period (default 1 January to today). Availability = share of the period not
  down. Vendor turnaround from `repair_logs.vendor`, `vendor_called_on`,
  `vendor_attended_on` (CHECK: came >= called; neither in the future):
  response = called -> came, fix = called -> fixed; vendors grouped
  case-insensitively. `PATCH /repairs/{id}` changes only those three fields,
  open or closed (the vendor usually comes while the repair is open).
- **Replacement plan** (`services/replacement_plan.py`,
  `GET /reports/replacement-plan`, `/exports/replacement-plan/{pdf,xlsx}`,
  `pages/admin/ReplacementPlanPage`): items in service listed for
  past_useful_life (age at 31 Dec of the budget year >= the category's
  `useful_life_years`; age from purchase date, else manufacture date),
  poor_condition (`REPLACEMENT_CONDITION_MAX`), frequent_repairs (the
  dashboard's rule), costly_repairs (3-year repair cost >= half the purchase
  cost). Score 0-100 = `WEIGHTS` (life 35, condition 30, repair cost 15,
  frequency 10, critical 10); **missing data scores 0 and is listed in
  `missing`** - do not rescale (rescaling made an item with no data score
  100). Estimate: the category's `replacement_cost` (today's price of one
  unit), else `purchase_cost * (1 + BUDGET_INFLATION_PERCENT/100) ^ (budget
  year - purchase year)` (the page can try another rate), else "needs an
  estimate", left out of the total.
- **PDF / Excel:** a `pdf_reports.Section` may carry its own `columns` and an
  `empty_message`; `exports.report_workbook` turns any `Report` into a
  workbook (one sheet per section, numbers stay numbers, text via `_write`).
  Keep row values raw (numbers, Decimals, dates) in report rows so both
  formats work.
- ANA: `equipment-downtime.md`, `replacement-plan.md`.

## Bulk import (Excel / CSV)

- **Flow** (`endpoints/imports.py`, permission `items:import`, admin only):
  `POST /imports` (upload + category) -> `POST /imports/{id}/preview` (mapping in,
  every row back as valid / warning / error; repeatable, writes nothing but the
  mapping) -> `POST /imports/{id}/commit` -> `GET /imports/{id}/error-report`.
- **Three layers, keep them apart:**
  - `services/import_parsing.py` - file -> raw rows; finds the heading row under
    titles, blank rows and merged group headings. Knows nothing about fields.
  - `services/import_values.py` - one cell -> typed value, or `BadValue` with a
    reason. Dates default to day-first (DD/MM/YYYY). Pure.
  - `services/imports.py` - targets, fuzzy suggestions, `validate` (the dry run)
    and `commit`.
- **The dry run and the import are the same code.** `commit` calls `validate`
  again and creates each item with `items.create_item` - never insert items any
  other way, or imported items skip validation, asset ids, history and audit.
- **Never guess a value.** An unreadable cell is a row error with a reason; an
  ambiguous-but-readable one (03/25/2021, an Excel day number, an unknown room)
  is a warning that says what was assumed. No silent defaults.
- **Duplicates stay warnings** (manufacturer + serial, against the inventory and
  within the file). `commit` skips rows matching existing items unless
  `skip_duplicates=false`, so re-uploading a file does not double the inventory.
- **`import_batches` keeps the cells, not the file** (`raw_rows`, row n = sheet row
  n+1), so mapping and heading row can change without re-uploading. It is in
  `UNAUDITED_TABLES` (it holds whole spreadsheets); the items are audited. One
  import = one request, capped by `IMPORT_MAX_ROWS`, saved
  `IMPORT_CHUNK_ROWS` (100) rows per transaction so the category's
  asset-number lock is held for one chunk (about 0.2 s), never the whole file.
  Each row is in its own savepoint (a failed row gives its number back). A
  stopped import stays `importing` with the rows done; committing again
  carries on with the stored `import_options`. At the end, numbers issued
  since `asset_numbers_from` with no item are voided.
- **Imported items:** `items.import_batch_id` -> `is_imported`. They arrive with
  no photos; `GET /items?has_photo=false` (or `imported=true`) finds them, and
  anyone with `photos:upload` attaches one with `POST /photos` + `item_id` -
  unless the item is locked (`can_add_item_photos`: then administrators only;
  maintenance and repair records stay open on a locked item - the owner,
  2026-11-24).
- **Mapping targets** are the core fields in `CORE_TARGETS` (add synonyms there)
  plus the category's active custom fields, plus `notes_extra` and `ignore`.
  "Sr. No" is a row count in local registers and is ignored, not a serial number.
- **Saved mappings** (`import_templates`) match columns by heading text, so they
  survive reordered columns. Retired with `is_active`, never deleted.
- **Frontend:** `pages/admin/ImportPage` (upload, history) and `ImportWizardPage`
  (match columns -> check rows -> done); hooks in `features/imports/api.ts`.

## Production hardening

- **One entrypoint.** `frontend/nginx.conf` (a template: the image fills in
  `${NGINX_HSTS}`) serves the app over HTTPS and proxies `/api/`.
  The web app must keep calling the API by relative path (`/api/v1`), never a
  host name, or it breaks on phones. nginx sets the web app's CSP - if a page
  needs a new kind of resource, that header is where it is allowed.
- **`core/http.py`** puts security headers on every API response and refuses
  oversized bodies before they are read: 1 MB for every request, whatever its
  Content-Type says (FastAPI also parses `Application/JSON` and `+json`, and
  reads any body whole), except the upload routes in `UPLOAD_PATHS` (item
  photos, imports, area-check photos), which get their own limit (imports
  `IMPORT_MAX_FILE_MB` + 1, area-check photos `PHOTO_MAX_UPLOAD_MB` + 1, item
  photos `REQUEST_MAX_BODY_MB`) - and are refused with 401 before their body
  is read unless they carry a valid access token (FastAPI reads a multipart
  form, spooling files to /tmp, before any dependency runs). For the same
  reason nginx passes every upload through unbuffered.
  nginx does the same (`client_max_body_size 1m`, raised only in the upload
  locations) and rate-limits per address (`limit_req`: sign-in 5/s, the API
  50/s; `limit_conn` 100). Responses are `Cache-Control: no-store` unless the
  endpoint sets its own: item photos are `private, no-cache` with the storage
  key as ETag (a shared phone's next user is re-checked, a 304 if allowed).
- **Login rate limit** (`services/login_throttle.py`): failures are rows in
  `login_attempts`, counted per username+address, per address and per username
  over `LOGIN_WINDOW_MINUTES`. Blocked = 429 + `Retry-After`. Behind nginx the
  client address comes from `X-Forwarded-For` (`TRUST_PROXY_HEADERS`, set by the
  production compose file only - never trust that header without the proxy).
- **Idempotency** (`services/idempotency.py`): `POST /items` honours
  `Idempotency-Key`; the stored response commits in the same transaction as the
  item. Only successes are remembered. The web app sends a key too
  (`newRequestKey()` - not `crypto.randomUUID`, which is missing when the dev
  server is opened over plain http from another machine). To make
  another endpoint idempotent follow the docstring there.
- **Uploads:** photos are identified by their first bytes, then fully decoded
  (`services/photos.py`); the file name and content type are never trusted.
  A file far too small for its pixel count (a decompression bomb: 7 KB that
  decodes to 700 MB) is refused before decoding; large JPEGs are decoded at
  reduced scale (`draft`); PNG and WebP cannot be, so they are capped at
  24 MP (`MAX_PIXELS_LOSSLESS`); at most 4 decodes at a time per process,
  area-check photos included (`DECODE_SLOTS`). Area-check uploads waiting for
  the blur are capped per process (`AREA_CHECK_UPLOAD_QUEUE_MAX`, then 503)
  and per person (`UPLOADS_PER_USER`, then 429), and the body must arrive
  within `RECEIVE_SECONDS` (then 408). A routine area check may only be
  of the sender's own department's places or their assigned location.
  HEIC is refused with an explanation. Import files are checked the same way.
- **Error shape:** `{detail: string}`, or for 422 `{detail: [{loc, msg, type}]}`.
  A NUL character in any submitted text (Postgres cannot store it) is a 422
  from the `DataError` handler in `main.py`, not a 500; import cells drop it.
  Hand-built 422s must include `type`. Every operation documents 401/403/404/409/422
  (`ERROR_RESPONSES` in `main.py`); `tests/test_hardening.py` checks the OpenAPI
  document (summaries, tags, operationIds, examples, paging) - it is the contract
  the mobile app is generated from. A route that can answer any other status
  (400, 408, 413, 415, 429, 502, 503) documents it with `api/responses.errors`.
- **Postman collection** (`docs/postman/`, the mobile developer's): generated
  from the OpenAPI document by `app/scripts/postman_collection.py` - after an
  API change run `make postman` and commit the result; never edit it by hand.
  `make api-test` sends every request to a throw-away API
  (`docker-compose.apitest.yml`: own project, in-memory database, no port, no
  `.env`) and checks each response against the document (no 500, a documented
  status, the documented schema). Never point it at the live stack.
- **Operational tables** (`models/ops.py`: `login_attempts`, `idempotency_keys`)
  are not audited and *are* hard-deleted by the scheduler's `housekeeping` job,
  which also soft-deletes photos uploaded but never attached (after 48 h).
  That job must never touch inventory records.
- **`./run.sh` order:** build, start `db`, run `alembic upgrade head` in a
  one-off container of the new image, then start the rest - new code never
  serves an old schema. It force-recreates `backup` every time (the script is
  bind-mounted; a long-running container otherwise keeps the old copy - that is
  how area-check photos once ended up in `./backups`), keeps `.env` at mode
  600, and prints user names, never passwords.
- **Fixed by the production compose file**, not `.env`: `CORS_ORIGINS=[]`,
  `DB_POOL_SIZE`/`DB_MAX_OVERFLOW` 10 + 10 (four processes must stay under
  Postgres `max_connections`), memory limits on every container, `db` with
  `oom_score_adj -500` (the last to be killed) and `worker` +300 (the first),
  log rotation, Postgres tuning. backend, scheduler and worker run with a
  read-only filesystem (writable: `/tmp` in memory, the photos volume) and no
  Linux capabilities (`x-python-hardening`). Base images are pinned by digest
  (backend/Dockerfile, frontend/Dockerfile.prod, postgres here): a rebuild
  gets the same image; to take updates, pull and copy the new digest in.
  `./run.sh restore` migrates the restored database before starting the app.
- **Backup state:** `backups/last-success` (epoch) and `backups/last-failure`
  (epoch + one-line reason, removed on the next success); the backup
  container's healthcheck fails when the last success is older than 26 h. A
  manual backup does not replace the nightly one; each dump is read back with
  `pg_restore --list`.
- **Bounded work:** push delivery runs on a small pool against a deadline
  (`PUSH_CONCURRENCY`, `PUSH_DELIVERY_DEADLINE_SECONDS`) so the scheduler tick
  always returns; Excel export streams in batches and both exports refuse more
  than `EXPORT_EXCEL_MAX_ROWS` / `EXPORT_PDF_MAX_ROWS` with a 422; recording
  maintenance re-checks that item's alerts only (`alerts.check_item`).
- **Backups:** the `backup` service runs `scripts/backup.sh` (pg_dump + photo
  mirror into `./backups`, git-ignored; never `certs/ca`). `./run.sh restore` is
  the tested path back. New persistent data outside Postgres and the photos
  volume must be added to that script, or it is not backed up. `.env` (with the
  VAPID keys) is deliberately not copied - the operator keeps it.
- **The API docs page loads Swagger UI from a CDN** (in the viewer's browser),
  so `docker-compose.prod.yml` fixes `API_DOCS_ENABLED=false`: development
  only. `/api/v1/openapi.json` always stays.

## Assistant (ANA)

- **What it is:** a chat assistant (same idea as ANA in RFP Radar). `GET /assistant`
  (is it on, starter questions) and `POST /assistant/chat` (stateless: the client
  sends the conversation). Permission `assistant:use`, both roles.
- **Local model only**, via `Settings.chat_endpoint`: `AI_CHAT_*`, falling back to
  the vision model's server. Same private-address check as auto-fill.
- **`services/assistant.py`** is a loop: each model reply is one JSON object
  (schema-constrained, so it needs no tool-calling support from the server) that
  either calls a tool or answers. Tools are **read-only** and check the asking
  user's permissions (`list_alerts` and the dashboard figures are admin-only) -
  a new tool must do the same and must never write.
- **No invented records:** every asset id in an answer is checked against the
  database; an unknown one sends the answer back once, then it is refused.
- **Streaming:** `POST /assistant/chat/stream` sends server-sent events (`status`,
  `delta`, `reset`, `done`, `error`); `services/assistant.events()` is the one
  loop behind both endpoints. The answer is checked only once it is complete, so
  a failed check sends `reset` and the client must always trust `done.content`
  over what it streamed. The web app reads it with `apiStream` in the API client.
- **Nothing is stored**, and only tool names are logged - never the conversation.
- **What ANA knows about using the app is in `backend/app/assistant_knowledge/*.md`**
  (one guide per task; format in that folder's README). A new file is picked up
  with no code change - that is where extra context from the hospital goes. Her
  prompt lists the files and she reads one with the `read_guide` tool; `glossary`
  and `roles` are always in the prompt. **Change a screen or a button label and
  you must update its guide**, or ANA will describe the old app. No confidential
  data in those files: every signed-in user can ask about them.
- **Tools** (all read-only, each checks the asker's rights): search_items,
  get_item (with the item's planned maintenance and open tickets),
  inventory_summary, list_alerts, list_reference, read_guide, downtime and
  replacement_plan (`reports:view`), maintenance_due (scoped; section
  "compliance" for `reports:view`), tickets
  (what the user may see; the queue needs `tickets:manage`).
- **Speed:** a plain how-to question gets its guide handed over with the
  question (`assistant_knowledge.best_topic`: keyword score over topic, title
  and summary; only when one guide is clearly ahead - otherwise the model
  chooses), so it is answered in one model call instead of two. Model calls
  are what take time on the DGX: do not add steps.
- **Urdu:** `AssistantChatRequest.language` ("ur") or a question in Urdu
  script adds the `URDU` instruction (answer in simple Urdu; bold names,
  asset ids and numbers kept as given) and Urdu reminders; `GET
  /assistant?language=ur` gives Urdu starters. The step guard counts Urdu
  numbering (`۔`) too.
- **Guards, all in `answer()`:** numbered steps written without reading a guide
  are sent back once, then refused; a repeated identical tool call does not loop;
  asset ids are verified (ids shown as examples in guides are allowed).
- **Answer shapes are fixed in the prompt** (opening sentence, tables for lists,
  guide steps copied word for word, no arithmetic by the model). Keep new
  instructions consistent with those shapes.
- **Frontend:** `components/Assistant.tsx` (floating mascot button, greeting
  bubble, slide-in panel), hooks in `features/assistant/api.ts`. Answers are
  parsed by `features/assistant/markdown.ts` into data and rendered as React
  elements - never `dangerouslySetInnerHTML`. The mascot's drawing and `bot-*`
  animations (in `index.css`) match RFP Radar's; only the colours differ.

## AI auto-fill

- **Local models only.** `AI_VLM_*` / `AI_OCR_*` in `.env` point at model servers
  on this machine (from docker: `http://host.docker.internal:<port>`). `Settings`
  refuses to start with a public URL - do not weaken that check. Empty
  `AI_VLM_PROVIDER` = AI off; everything still works by hand.
- **Layers** (`backend/app/ai/`):
  - `base.py` - `VisionExtractor` and `OcrEngine` protocols. Providers do
    transport only: prompt + images in, raw text out.
  - `providers.py` - `OpenAICompatibleVision` (vLLM, llama.cpp, NIM, ...),
    `OllamaVision`, `OpenAICompatibleOcr`. New model server = new class here +
    one line in the registry in `ai/__init__.py`. No business logic in providers.
  - `prompt.py` - prompt and JSON schema built from the category: the core
    fields (`AI_EXTRACTABLE_CORE_FIELDS`) plus active `ai_extractable` category
    fields; a category list instead when no category is chosen.
  - `parsing.py` - strict validation. Wrong structure raises `MalformedOutput`
    (one retry); a value of the wrong type or with ~zero confidence is dropped.
  - `pipeline.py` - OCR the label photo -> vision model with OCR text -> parse
    -> retry once. Pure (no DB/HTTP framework); shared by the API job and the
    eval script. A serial number the OCR text does not contain is capped at 0.5.
- **Never invent values:** unreadable = absent from `fields`. Do not add
  fallbacks, defaults, or "repair" of model output; dropping is always right.
- **Async job:** `POST /ai/extractions` returns 202 and runs
  `services/ai_extraction.run_extraction_job` as a background task with its own
  session; clients poll `GET /ai/extractions/{id}`. The job catches everything
  and always ends `completed | failed | timed_out` - it must never break the
  form. Jobs are rows in `ai_extractions` (kept, with model names and timings).
- **Accuracy record:** `POST /items` takes `ai_extraction_id`; the server writes
  `items.ai_filled_fields[key] = {value, confidence, user_changed}` by comparing
  the saved item with what that run suggested. Clients do not send it.
- **Frontend:** `features/items/extraction.ts` (`useExtraction`: start + poll),
  `draft.ts` (`applySuggestions` fills only empty or still-AI-valued fields;
  `aiValueFor` decides whether a field still shows its AI badge). The low-
  confidence threshold comes from the server (`AI_LOW_CONFIDENCE_THRESHOLD`).
- **Comparing models:** `make eval-ai dir=eval_data` (see the docstring of
  `app/scripts/eval_extraction.py` for the folder format). `backend/eval_data/`
  is git-ignored - real photos never get committed.
- Tests use fake providers (`tests/test_ai.py`); the `client` fixture disables
  real models regardless of `.env`.

## Backend conventions

- Layering: endpoints (HTTP only) -> services (business logic, added as
  `app/services/` when first needed) -> models. Endpoints stay thin.
- Sync SQLAlchemy 2.x style: `Mapped[...]` / `mapped_column`, `select()`; no
  legacy `Query` API. Endpoints are plain `def`, not `async def`, unless they
  await something.
- Get a session with the `DbSession` dependency. The session does not
  autocommit: the code that owns the unit of work calls `db.commit()`.
- Config: add a field to `Settings` and a documented line to `.env.example`.
  Never call `os.environ` elsewhere.
- Logging: `log = structlog.get_logger(__name__)`, event name + key/values
  (`log.info("asset_created", asset_id=...)`), no f-strings, no `print`. Never
  log secrets, tokens or photo contents.
- Photos: go through `get_storage()` and store only the storage **key** in the
  database. Never build filesystem paths outside `app/storage/`.
- Errors: raise `HTTPException` with a clear `detail`; clients rely on the
  status code and `detail`.
- New model: create the module, import it in `app/models/__init__.py`, then
  `make revision m="..."`, read the generated file, `make migrate`.
- Ruff for lint and formatting (line length 100). Type hints everywhere.
- Tests: pytest, `client` fixture from `tests/conftest.py`. Every endpoint gets
  at least a happy-path and an auth/validation test.
- Dates: `core/clock.today()` for "today" - never `date.today()` (containers
  run in UTC; the hospital's day is `APP_TIMEZONE`). The day of a stored
  timestamp is `clock.local_date(ts)`, never `ts.date()` (that is the UTC day).

## Frontend conventions

- All HTTP goes through `api` in `src/lib/api/client.ts` (injects the bearer
  token, throws `ApiError`). Never call `fetch` directly. (`staticJson` there
  reads a public file served beside the app, e.g. `/ca/info.json`.)
- Server state lives in TanStack Query hooks under `features/<name>/`; don't
  copy it into `useState`/context. Types for API payloads mirror the OpenAPI schema.
- Function components, named exports, `@/` import alias for `src/`.
- **Colours are design tokens, defined once in `src/index.css` (`@theme`).** Use
  `primary-*` (PIMS navy: sidebar, main buttons, links), `secondary-*` (PIMS
  teal: active nav, focus, selection), `accent` (mint, on navy only),
  `neutral-*`, and the semantic sets `success` / `info` / `warning` / `danger` /
  `attention` / `ai`. Never a hex value or a raw Tailwind palette name (emerald,
  red, slate, ...) in a component. Brand colours never carry meaning; status
  and alert colours never use brand hues. The same two brand colours and the
  emblem for PDF, Excel and stickers live in `backend/app/core/branding.py`.
  The QR code itself stays pure black on white.
- Tailwind utilities only; no CSS files beyond `index.css`. Mobile-first:
  every screen must work at 360px wide (staff use phones on the wards) -
  the sidebar becomes a drawer below the `lg` breakpoint.
- **Routes are loaded on demand** (`router.tsx`, the `page()` helper around
  `lazy`; one fallback, `components/PageLoading`). Sign-in, the shell, Submit
  check with its camera, My history, the inventory list and the item page stay
  in the first download, so a ward phone opens the camera without a second
  one. A new page goes through `page()` unless it belongs on that staff path.
- TypeScript strict; no `any`.
- Page-level smoke tests use Testing Library with a fake `fetch`
  (`pages/items/AddItemPage.test.tsx` is the pattern): start the file with
  `// @vitest-environment jsdom`.
