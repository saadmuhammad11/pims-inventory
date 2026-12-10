# PAMS API - guide for the mobile app

Everything the web app does, it does through this API; the mobile app uses the
same endpoints. This guide walks through the flows. The exact fields of every
request and response are in the OpenAPI document, which is the contract:

- OpenAPI JSON: `https://<host>:5000/api/v1/openapi.json` (generate your client from this)
- Interactive docs: `https://<host>:5000/api/v1/docs` (needs internet access to load; may be switched off in production)
- Postman collection: `docs/postman/` in the repository - every endpoint with an
  example request, sign-in that stores the tokens, and a check of every response
  against the OpenAPI document (see `docs/postman/README.md`)

`<host>` is the server's address on the hospital network. `./run.sh` prints it.

## Ground rules

| | |
|---|---|
| Base URL | `https://<host>:5000/api/v1` (HTTPS only - see "Things to know" for the certificate) |
| Auth | `Authorization: Bearer <access_token>` on every request except health, login, refresh, logout. No cookies. |
| Bodies | JSON (`Content-Type: application/json`), except photo and import uploads, which are `multipart/form-data` |
| Dates | `YYYY-MM-DD`. Timestamps are ISO 8601 with a time zone. |
| Money | Decimal **strings** (`"125000.00"`), never floats |
| Versioning | `/api/v1` only ever gains fields and endpoints. Ignore fields you do not know. Breaking changes would be `/api/v2`. |
| Tracing | Every response has `X-Request-ID`. Send your own to find a request in the server logs. |
| Method names | Each operation's `operationId` (`list_items`, `create_item`, ...) is stable; generated clients use it. |

### Lists

Lists that can grow return an envelope and take `limit` (default 50, max 200)
and `offset`:

```json
{ "items": [ ... ], "total": 1342, "limit": 50, "offset": 0 }
```

These are `GET /items`, `/users`, `/alerts`, `/change-requests`, `/imports`.
Small reference lists (`/categories`, `/departments`, `/locations`) and one
item's history (`/items/{id}/repairs` etc.) return a plain array.

### Errors

Every error is JSON with a `detail`:

| Status | Meaning | `detail` | What the app should do |
|---|---|---|---|
| 400 | The request cannot be used (e.g. wrong current password, unreadable file) | string | Show it |
| 401 | No token, or it is invalid/expired | string | Refresh the token once and retry; if that fails, sign in again |
| 403 | Signed in, but not allowed | string | Show it; hide the action next time (see permissions) |
| 404 | No such record | string | Show "not found" |
| 409 | Valid, but the record's state forbids it (already imported, pending request exists, item disposed) | string | Show it; reload the record |
| 408 | An area-check photo did not arrive in time | string | Retry the upload |
| 411 | Upload without `Content-Length` | string | Do not use chunked uploads |
| 413 | Body too large (photo over 15 MB) | string | Shrink the photo and retry |
| 415 | Not a JPEG / PNG / WebP image | string | Convert and retry |
| 422 | One or more fields are invalid | **array** | Show each message beside its field |
| 429 | Too many failed sign-ins, too many other-department scans in an hour, or area-check uploads already waiting | string | Wait `Retry-After` seconds (when sent) and retry |
| 502 / 503 | The assistant's model failed or is off; the server is busy with area-check uploads | string | Retry later |
| 5xx | Server problem | - | Retry later (with the same `Idempotency-Key` where one applies) |

A 422 looks like this; the last element of `loc` is the field:

```json
{
  "detail": [
    { "loc": ["body", "custom_fields", "ram"], "msg": "Must be a number", "type": "value_error" },
    { "loc": ["body", "name"], "msg": "String should have at least 1 character", "type": "string_too_short" }
  ]
}
```

`detail` strings are written to be shown to the user as they are. Each operation
lists in the OpenAPI document the statuses beyond 401/403/404/409/422 it can
return.

## 1. Signing in

```http
POST /api/v1/auth/login
Content-Type: application/json

{ "username": "staff1", "password": "..." }
```

```json
{ "access_token": "eyJ...", "refresh_token": "eyJ...", "token_type": "bearer", "expires_in": 900 }
```

- The **access token** lasts 15 minutes. Send it on every request.
- The **refresh token** lasts 14 days and is **single-use**. Keep it in the
  platform's secure storage (Keychain / Keystore), never in plain preferences.
- Wrong credentials: 401. After 5 failures for the same username from the same
  address within 15 minutes: 429 with `Retry-After` (seconds). A correct
  password is also refused while blocked - tell the user to wait.

### Keeping the session alive

When any request returns 401:

```http
POST /api/v1/auth/refresh

{ "refresh_token": "<the stored one>" }
```

You get a new pair. **Store both** - the old refresh token no longer works.
Then repeat the original request once. If the refresh itself returns 401, the
session is over: go to the sign-in screen.

Serialise refreshes: if several requests fail at once, refresh once and let
the others wait for it, or the second refresh will fail (single-use token).

### Who am I, and what may I do

```http
GET /api/v1/auth/me
```

```json
{
  "id": 7, "full_name": "Staff User One", "username": "staff1", "role": "staff",
  "department": { "id": 3, "name": "Radiology", "code": "RAD", "is_active": true },
  "is_active": true,
  "permissions": ["inventory:view", "items:create", "items:edit_own", "photos:upload",
                  "repairs:log", "status:request", "transfers:request"]
}
```

Decide what to show from `permissions`, never from `role`. The server checks
every request anyway; this only avoids offering buttons that will be refused.

`expert_category_ids` lists the categories whose items' condition this person
rates (a **category expert** - see section 12). It is empty for most people;
show the Condition ratings screen when it is not, or when `permissions` holds
`conditions:rate_all` (administrators). Only these people may rate condition.

Sign out with `POST /auth/logout` and the refresh token (always 204).

### Having to change the password first

`GET /auth/me` carries `must_change_password`. It is `true` when the server
runs with `APP_ENV=production` and the person signed in with a default or weak
password (shorter than 8 characters, a `change-me...` placeholder, `1234` and
the like), or when somebody else set their password (an administrator's or
HOD's reset). It is never set in development.

While it is `true`, **every request except `GET /auth/me` and
`POST /auth/change-password` is answered `403`** with
`{"detail": "Change your password to continue."}` (login, refresh and logout
take no access token and keep working). So: after every sign-in read
`/auth/me`; if the flag is set, show only a "choose a new password" screen;
`POST /auth/change-password {current_password, new_password}` returns a new
token pair - store it, the flag is cleared. If you meet that 403 anywhere
else, go to the same screen.

Changing or resetting a password also ends every access token issued before
it (they answer `401`, not only the refresh tokens): the pair returned by
`change-password` is the one to keep using.

## 2. Adding an item (with AI auto-fill)

The order matters: **photos first**, so the AI can read them while the user is
still on the form.

### Step 1 - reference data

```http
GET /api/v1/categories          each with its `fields` (the category's own form fields)
GET /api/v1/departments
GET /api/v1/locations?department_id=3
GET /api/v1/lists/item_name?category_id=2    suggestions for the name
GET /api/v1/lists/manufacturer               ... the make
GET /api/v1/lists/supplier                   ... the supplier
GET /api/v1/lists/funding_source             ... the funding source
```

The lists (`ListValueRead`: `value`, `code`, `aliases`, `details`) are what
to offer as the user types; the item fields stay free text. Send whatever the
user chose or typed: the server saves a value it knows in the list's spelling
(any capitals, or one of its `aliases`) and anything else as typed - "Other".
A department carries its `hospital_component` (also a list:
`GET /lists/hospital_component`). The hospital has six departments
(Islamabad Hospital, Children Hospital, MCH, Cardiac Center, Burn Care
Center, New 200 Bedded Emergency); a ward or unit inside one is a location's
`unit` (nullable, e.g. "Pharmacy"). Show a place as block, unit, floor, room
(leave out a floor of "Not recorded"). `GET /items?unit=Pharmacy` lists the
items at a unit's places (any capitals); `has_location=false` the items
whose location is not defined.

A category's `fields` define extra inputs: `key`, `label`, `field_type`
(`text` | `number` | `date` | `select` | `boolean`), `options` (for select),
`is_required`, `help_text`. Render them in the order given. Their values go
into the item's `custom_fields` object under `key`:
number -> JSON number, date -> `"YYYY-MM-DD"`, boolean -> `true`/`false`,
select -> one of `options`. Cache these lists for a few minutes.

### Step 2 - upload the photos

One request per photo is the most robust on a bad connection.

```http
POST /api/v1/photos
Content-Type: multipart/form-data

files=<the image>          (the part must be named "files"; repeat it for several, max 10)
kind=product               "product" = the whole item, "label" = the serial / rating plate
```

```json
[ { "id": 41, "item_id": null, "kind": "product", "is_primary": false,
    "content_type": "image/jpeg", "size_bytes": 412345, "created_at": "..." } ]
```

- JPEG, PNG or WebP, up to **15 MB** and 60 megapixels each. The type is
  detected from the bytes; the file name and part content type do not matter.
- **HEIC is refused (415).** Ask the camera for JPEG, or convert before upload.
- The server rotates the image upright, shrinks it to 2000 px on the long
  edge, re-encodes it as JPEG and removes all metadata (including GPS). There
  is no need to resize on the device, though doing so saves upload time.
- Take one `product` photo and one `label` photo: the label photo is what
  makes serial numbers reliable.
- Until the item is saved, these photos are visible only to their uploader.
  Abandoned ones are removed automatically after two days.

Show a photo with `GET /photos/{id}/thumbnail` (or `/file`) - with the bearer
token, like everything else.

### Step 3 - ask the AI to read them (optional, never blocks)

```http
POST /api/v1/ai/extractions

{ "photo_ids": [41, 42], "category_id": 2 }
```

Returns **202** at once with the job. Poll about once a second:

```http
GET /api/v1/ai/extractions/17
```

```json
{
  "id": 17, "status": "completed", "stage": null, "category_id": 2,
  "fields": {
    "manufacturer":  { "value": "Philips",    "confidence": 0.96 },
    "serial_number": { "value": "DE12345678", "confidence": 0.48 },
    "custom.next_calibration_due": { "value": "2027-01-15", "confidence": 0.81 }
  },
  "suggested_category": null,
  "message": null,
  "low_confidence_threshold": 0.7,
  "timeout_seconds": 60
}
```

- Keep polling while `status` is `pending` or `running` (`stage` says what it
  is doing: `ocr`, then `vision`). Let the user type meanwhile.
- `completed`: pre-fill from `fields`. Keys are core fields (`name`,
  `manufacturer`, `model`, `serial_number`) or `custom.<field key>`. **A field
  the AI could not read is absent** - leave it empty. Only fill inputs the
  user has not touched.
- Mark pre-filled inputs as "AI". Where `confidence` is below
  `low_confidence_threshold`, highlight the input and ask the user to check it.
- `failed`, `timed_out`, `unavailable`: no suggestions. Show `message` and
  carry on by hand. `unavailable` means AI is not set up on this server.
- Not sure of the category? Send `category_id: null`: the result then has
  `suggested_category` (and core fields only). Let the user confirm it, then
  run again with the category to get its own fields.

### Step 4 - save

```http
POST /api/v1/items
Idempotency-Key: 6f1c2f0e-8a57-4d5e-9c0b-2f6a1d3e4b5c

{
  "category_id": 2,
  "name": "Patient monitor",
  "department_id": 3,
  "location_id": 7,
  "manufacturer": "Philips",
  "model": "IntelliVue MX450",
  "serial_number": "DE12345678",
  "condition_rating": 8,
  "purchase_date": "2024-03-01",
  "purchase_cost": "1250000.00",
  "warranty_expiry": "2027-03-01",
  "custom_fields": { "criticality": "high", "next_calibration_due": "2027-01-15" },
  "photo_ids": [41, 42],
  "ai_extraction_id": 17
}
```

**201** with the saved item, including its new `asset_id`
(`PIMS-MED-2026-000123`). Only `category_id`, `name` and `department_id` are
required.

- Pass `ai_extraction_id` if you used a result. Do **not** send which fields
  the AI filled: the server works out what it suggested and what the user
  changed, and stores it in `ai_filled_fields`.
- `duplicate_warnings` in the response lists other items with the same
  manufacturer + serial number. It is a warning: **the item has been saved.**
  Show it. To warn while the user types, call
  `GET /items/duplicate-check?serial_number=...&manufacturer=...`.
- Staff cannot register an item as `condemned` or `disposed` (403).

#### Retrying safely: `Idempotency-Key`

A phone cannot tell "the request never arrived" from "the answer got lost".
Generate one unique value (a UUID) when the user presses Save and send it with
**every attempt of that one save**:

- first attempt succeeds, response lost, you retry -> you get the **same item**
  back (201, header `Idempotency-Replayed: true`). Nothing is created twice.
- the same key with a *different* body -> 422. Use a new key per new item.
- failed attempts (4xx/5xx) are not remembered - fix and retry with the same key.
- keys are remembered for 48 hours, per user.

Only `POST /items` supports this today.

### Step 5 - the sticker

`GET /items/{id}/qr` returns the QR code as PNG (`?scale=` 2-40 pixels per
module). `POST /items/qr-sheet` with `{ "item_ids": [..], "layout": "a4_21" }`
returns a printable PDF sheet.

## 3. Scanning a QR code or barcode

The PIMS sticker holds the **asset id as plain text and nothing else** - not
a URL. Equipment also carries the maker's barcode (Code 128, EAN, ...), which
usually holds the serial number. Send whatever the camera read:

```http
POST /api/v1/scan
{"code": "PIMS-MED-2026-000123"}
```

```json
{"code": "PIMS-MED-2026-000123", "matched_by": "asset_id", "items": [{
  "id": 5, "asset_id": "PIMS-MED-2026-000123", "name": "Patient monitor",
  "category": {...}, "department": {...}, "location": {...}, "status": "in_use",
  "condition_rating": 8, "primary_photo_id": 41, "is_deleted": false,
  "access": "full", "can_open_detail": true, "can_report_problem": true,
  "can_confirm_here": true, "pending_requests": []}]}
```

- Asset id first, then serial number (`matched_by: "serial"`; several items
  can share a serial - let the user choose). No match: `matched_by: null` and
  `items: []` (200, not 404) - show "Item not found".
- **Every call is written to the activity log.** Call it once per sticker
  read, not once per camera frame: ignore the same code until it has left the
  picture for a moment.
- `access: "read_only"` = another department's item. Show what is on it and
  where it belongs, with a note, and no actions; `primary_photo_id` is null.
  Everything else about that item (`GET /items/{id}`, photos, actions) is 404
  for this user.
- `pending_requests` = requests for this item that **this user** may approve
  (an HOD: their department's) - `POST /change-requests/{id}/approve|reject`.
- A damaged sticker: `GET /scan/search?q=000123&limit=8` lists the user's own
  items whose asset id or serial contains `q` (2+ characters); then `POST
  /scan` with the chosen asset id.
- `GET /items/by-asset-id/{asset_id}` still exists (the full item, 404 when
  unknown or another department's); it is not logged as a scan.

At the item:

| Action | Request |
|---|---|
| Report a problem | `POST /items/{id}/problems` `{ "problem_type": "not_working", "note": "...", "photo_id": 41 }` - `broken`, `not_working`, `damaged`, `missing_parts`, `other`. Opens a repair (status unchanged) and tells the HOD. A photo: `POST /photos` without `item_id`, `kind=other`, first |
| "This item is here" | `POST /items/{id}/sightings` `{}` (at its registered location) or `{ "location_id": 12 }`. Never moves the item; `matches_registered: false` = offer a transfer. The web app no longer offers it (2026-12-02); the endpoint stays |

### Stock-take (physical verification)

`verifications:manage` (administrators; HODs for their own department's
locations).

| Step | Request |
|---|---|
| Start | `POST /verifications` `{ "location_id": 12 }` (409 if that location is already being counted - continue that one) |
| List | `GET /verifications?status=open&limit=30&offset=0` |
| Scan into it | `POST /verifications/{id}/scans` `{ "code": "..." }` -> `outcome`: `found`, `elsewhere`, `already_scanned`, `not_found`, plus `item` and running `counts` |
| Lists | `GET /verifications/{id}` -> `found`, `elsewhere`, `missing` (while open: not yet scanned, rows without `id`) |
| Finish / cancel | `POST /verifications/{id}/finish` (writes the missing list) / `/cancel` |
| Flag a row | `POST /verifications/{id}/entries/{entry_id}/flag` `{ "note": "..." }` |
| Move a misplaced item here | `POST /items/{id}/transfers` with the item's own department and the counted location, when the row's `can_transfer` is true |
| Report | `GET /exports/verifications/{id}/pdf` or `/xlsx` |

From the item you can also:


| Action | Request |
|---|---|
| Add photos (e.g. an imported item with none) | `POST /photos` with `item_id` |
| Log a repair | `POST /items/{id}/repairs` |
| Close a repair | `POST /repairs/{repair_id}/close` |
| The vendor came (repair still open) | `PATCH /repairs/{repair_id}` `{ "vendor_attended_on": "2026-11-20" }` |
| Change status | `POST /items/{id}/status-changes` `{ "status": "under_repair", "reason": "..." }` |
| Transfer | `POST /items/{id}/transfers` `{ "to_department_id": 4, "to_location_id": 12, "reason": "..." }` |
| History | `GET /items/{id}/repairs`, `/transfers`, `/status-history` |

Status changes and transfers return a **request**. Read its `status`:
`approved` means it has been done; `pending` means it is waiting for an
administrator (condemning, disposing, and staff transfers). Show the user
which. An item's `pending_requests` lists what is waiting.

`can_edit` on an item says whether this user may `PATCH` it. Disposed items
are read-only for everyone (409).

## 4. Browsing and searching

```http
GET /api/v1/items?q=dell+optiplex&department_id=3&status=in_use&status=in_store&limit=50&offset=0
```

`q` matches words in asset id, serial number, manufacturer, model and name.
Other filters: `category_id`, `location_id`, `condition_min`, `condition_max`,
`warranty_expiring_days`, `created_by_me`, `replacement_candidate`,
`has_photo`, `imported`. Sort with `sort` (`-created_at` default, `asset_id`,
`name`, `condition_rating`, `-condition_rating`, `warranty_expiry`).

`has_photo=false` lists items still waiting for a photo - items bulk-imported
from old registers arrive without any (`is_imported: true`).

## 5. For administrators

The same token model; these need admin permissions:

- **Approvals:** `GET /change-requests?status=pending`, then
  `POST /change-requests/{id}/approve` or `/reject` (`{ "remarks": "..." }`).
- **Alerts:** poll `GET /alerts/summary` (`open`, `acknowledged`, `overdue`)
  for a badge - once a minute is plenty. `GET /alerts`, then
  `POST /alerts/{id}/acknowledge` / `/resolve`. Push notifications are not
  implemented.
- **Dashboard:** `GET /reports/dashboard?department_id=&category_id=`.
- **Lists** (item names, manufacturers, suppliers, funding sources, hospital
  components; `reference:manage`): `POST /lists/{kind}`, `PATCH
  /lists/{kind}/{id}` (`is_active: false` retires a value; nothing is
  deleted), `GET /lists/{kind}/unlisted` (values in use that are on no list,
  with counts).
- **Files:** `GET /exports/items` (Excel, same filters as `GET /items`) and
  `GET /exports/asset-register` etc. (PDF) return the file itself.
- **Equipment downtime:** `GET /reports/downtime?date_from=&date_to=&critical_only=`
  (days out of service per item, worst first, and vendor turnaround);
  `/exports/downtime/pdf` and `/xlsx`.
- **Replacement plan:** `GET /reports/replacement-plan?budget_year=&inflation_percent=`
  (ranked list with estimated costs and totals); `/exports/replacement-plan/pdf`
  and `/xlsx`.

**ANA in Urdu:** send `"language": "ur"` with `POST /assistant/chat` (or
`/chat/stream`) for answers in Urdu (a question written in Urdu is answered
in Urdu anyway); `GET /assistant?language=ur` gives Urdu starter questions.

**Fault tickets:** reporting a problem (`POST /items/{id}/problems`) returns
`ticket_id`. Since 2026-12-02 the report *is* the ticket: the response's `id`
equals `ticket_id` (it used to be a separate problem-report number). `GET /tickets?view=reported|assigned|queue&status=active|closed|...`
(paged), `GET /tickets/summary` (badge), `GET /tickets/{id}` (with its
history, `can_manage`, `can_work`), `POST /tickets/{id}/comments`
`{ "text": "..." }`, `/status` `{ "status": "in_progress" | "waiting_vendor" }`,
`/resolve` `{ "action_taken", "cost" }`; HODs and administrators:
`GET /tickets/{id}/assignees`, `/assign` `{ "assignee_id" }`, `/cancel`
`{ "reason" }`.

**Service contracts:** `GET /items/{id}/contracts` (who covers an item and
what they promised) for everyone who can see the item. Administrators:
`GET|POST /contracts`, `GET|PATCH /contracts/{id}` (with `performance`:
calls answered within the promise, breaches, each item's availability
against the promised uptime), `POST /contracts/{id}/items`
`{ "item_ids": [...] }`, `DELETE /contracts/{id}/items/{item_id}`.

**Planned maintenance:** `GET /items/{id}/pm` (the item's tasks, next due
and status), `POST /items/{id}/pm/{task_id}/records`
`{ "done_on": "2026-11-20", "notes": "...", "vendor": "...", "cost": "..." }`,
`GET /items/{id}/pm/records`, `GET /pm/due?status=overdue|due_soon` (paged,
department-scoped) and `GET /pm/summary` for a badge. Administrators:
`GET|POST /categories/{id}/pm-tasks`, `PATCH /pm-tasks/{id}`,
`PUT /items/{id}/pm/{task_id}`, `GET /reports/pm-compliance`.

A repair carries the vendor responsible and when it was called and came
(`vendor`, `vendor_called_on`, `vendor_attended_on` - optional, on
`POST /items/{id}/repairs`, on close, and with `PATCH /repairs/{id}`); the
downtime report's turnaround comes from them. Categories carry `is_critical`,
`useful_life_years` and `replacement_cost`.

## 6. The assistant (ANA)

A chat assistant that answers questions about the inventory and about using the
system. It runs on a model on the hospital's server, reads data under the
signed-in user's permissions and changes nothing. Permission: `assistant:use`
(both roles).

- `GET /assistant` -> `{enabled, name, starters}`. Hide the assistant when
  `enabled` is false. `starters` are example questions for the user's role.
- `POST /assistant/chat` with `{messages: [{role, content}, ...], item_id}`.
  Send the **whole conversation** each time, oldest first, ending with the
  user's new message; the server stores nothing. Set `item_id` when the user is
  on an item's screen so "this item" works.
- The reply is `{content, sources}`. `content` is Markdown (bold, lists, small
  tables). `sources` are the items mentioned (`id`, `asset_id`, `name`): turn
  asset ids in the text into links to those items.
- Expect 2-10 seconds. `503` = not configured, `502` = the model failed (show
  "try again" and keep the user's question in the box).
- **To show the answer as it is written** use `POST /assistant/chat/stream`
  (same body). It answers with server-sent events, one `data: {...}` line each:
  `status {text}` (a lookup is running), `delta {text}` (append to the answer),
  `reset {}` (discard what you showed; a corrected answer follows),
  `done {content, sources}` (always last; replace what you showed with
  `content`), `error {detail}`. Errors before the stream starts are normal JSON.

## 7. Roles and what a user can see

There are three roles: `admin`, `manager` (one per department) and `staff`.
The hospital calls the `manager` role **HOD** (Head of Department; 2026-12-02):
show it as "HOD" in the app. The value stays `manager` in the API (requests,
responses, `GET /auth/me`) - only the label changed. Six departments, one HOD each.
Below, "HOD" means a user whose `role` is `manager`.
Decide what to show from the `permissions` list in `GET /auth/me`, never from
the role name.

- **HODs and staff only ever get their own department's items.** `GET /items`
  returns that department's items whatever filters are sent; another
  department's item, photo, repair or QR code answers `404`. An item that has
  been transferred away disappears for its old department. Users with
  `inventory:view_all` (administrators) see every department.
- `POST /items` for another department is a `403`.
- `GET /reports/dashboard` works for every role (`dashboard:view`) and is limited
  the same way. It also returns `condition.by_rating`, `condition.average` and
  `previous_month` for "change since last month".
- **Approvals:** users with `status:approve` / `transfers:approve` see a queue at
  `GET /change-requests?status=pending`. An HOD's queue holds their
  department's requests. Approving a disposal as an HOD is a `403`.
- **Team:** users with `users:manage_department` can call `/users` for the staff of
  their own department (list, create staff, deactivate, reset password).
- **Category experts** are not a role: an administrator assigns an HOD (only
  HODs can be experts) to categories. Only they (and administrators) rate condition; they
  see and rate those categories' items in every department (read-only item
  facts only - the item itself stays a 404 for them). See section 12.

## 8. Activity log (administrators)

`GET /audit-log` (permission `audit:view`) lists everything anyone has done,
newest first, in the usual `Page` envelope. Each entry has a ready-to-show
`summary`, who did it (`user`, null for the system or a failed sign-in), the
`action` (`create`, `update`, `delete`, `login`, `login_failed`, `logout`,
`download`, `assistant`), the `item` it concerns if any, and the `changes`
(field, before, after). Filters: `user_id`, `action` (repeatable),
`entity_type`, `item_id`, `date_from`, `date_to`. Entries cannot be changed or
deleted. HODs and staff get a 403.

## 9. Compulsory details and maintenance records

- **`POST /items` requires** `manufacturer` and `location_id` (the hospital's
  list, `ITEM_REQUIRED_FIELDS` on the server) as well as category, name and
  department, and the category's own fields marked `is_required`. Missing ones
  come back as a normal 422, one entry per field
  (`"Required: enter the make (manufacturer)"`). They can be corrected with
  `PATCH /items/{id}` but not set to null. Items from a bulk import may lack
  them (`is_imported`).
- **`GET /maintenance`** lists calibrations, services and maintenance contracts
  that are overdue or due within `within_days` (default 90), most urgent first:
  `item`, `kind` (`calibration`, `service`, `amc`), `due_date`, `days_left`
  (negative = overdue), `overdue`, `last_done`. Filters: `kind`,
  `overdue_only`, `department_id` (administrators). `GET /maintenance/summary`
  gives `{overdue, due_30, due_90}` for a badge.
- **`POST /items/{id}/maintenance`** with `{kind, done_on, next_due}` records
  the work and moves the due date on.

## 10. Notifications

Every user has an inbox. Anything the system wants to tell a person is a
notification there first; push is a nudge on top.

| | |
|---|---|
| `GET /notifications?unread=&limit=&offset=` | My notifications, newest first (paged) |
| `GET /notifications/summary` | `{unread}` for a badge. Poll it (the web app does every minute) |
| `POST /notifications/{id}/read`, `POST /notifications/read-all` | Mark as read |
| `POST /notifications/test` | `{}` sends one to yourself; `{"user_id": 12}` to someone else (needs `notifications:test`, administrators). Answers with what was pushed: `devices`, `delivered`, `failed`, `removed` |

A notification is `{id, kind, title, body, url, read_at, created_at}`. `url` is
a **path in the web app** (`/alerts`, `/notifications`, later an item or a
check): map the paths you support to your own screens and fall back to the
inbox for the rest. `kind` is one of `test`, `alerts`, `area_check`,
`area_issue`, `backup` (administrators: the nightly backup failed, or none has
completed for 26 hours) - treat unknown values as a plain notification.

**Language.** The server does not know a device's language, and a push is read
on the lock screen. Notifications that can reach staff and HODs are
therefore written in both languages in one string, Urdu first:
`"<Urdu> / <English>"` in `title` and in `body` (an area check being due, an
issue assigned to you, your issues overdue, the test notification). Show them
as they are; do not split on the `/`. Notifications that only administrators
receive (alerts, critical flags, overdue summaries, backups) are in English.

**Push today is web push** (browsers and the installed web app):
`GET /push/config` gives the VAPID public key, the browser's
`PushSubscription.toJSON()` is posted to `POST /push/subscriptions`, the
user's devices are listed with `GET /push/subscriptions` and removed with
`DELETE /push/subscriptions/{id}`. A device belongs to whoever registered it
last; register after sign-in and delete at sign-out.

**For the native app** there is no push channel yet. Until there is, poll
`GET /notifications/summary`. The design leaves room for it: a subscription
has a `channel` (only `webpush` today); FCM / APNs will be new channel values
on the same `POST /push/subscriptions`, with the device token as `endpoint` -
no change to the inbox endpoints or to how notifications are created. Tell us
when you need it.

## 11. Area checks

Three times a day HODs and staff photograph where they are working; a
model on the server checks the photo against a checklist; administrators
review what it flags. Everything is under `/area-checks` (tag `area-checks`).

**Is a check due?** `GET /area-checks/my/status` returns `due` (the round,
with `closes_at` to count down to) and `status` (`pending`, `submitted`,
`missed`), plus `default_location_id`. A notification of kind `area_check`
with url `/area-checks/submit?camera=1` arrives when a round opens, and once
more as a reminder: open the camera directly, not a menu. Its title is short
and in both languages ("تصویر لیں / Take a photo of your area"); the body is
the closing time.

**Sending one** - photos first, then the check, like items:

1. `POST /area-checks/photos` with the image as the **raw request body**
   (`Content-Type: image/jpeg`; not multipart), once per photo. Take it with
   the camera at that moment - do not offer the gallery. The server blurs
   every face it finds before the photo is kept and answers `201` with
   `{id, faces_blurred, ...}`. `409` = the same picture as one this person
   sent recently; `422` = not a usable image. Blurring takes 2-4 seconds, and
   when a whole shift sends at once a photo waits its turn: allow up to five
   minutes before treating the request as failed, and show "Sending…".
2. `POST /area-checks/submissions` with `{photo_ids: [id]}` - exactly one
   photo, taken in the last 30 minutes. Leave `location_id` out: the check is
   recorded for the person's assigned location (an administrator can correct
   it later with `PATCH /area-checks/submissions/{id} {location_id}`). `201` comes back at once with
   `analysis_status: "queued"`; do not wait for the analysis. Tell the user
   "Received, being analysed". If it comes back `failed` at once, the location
   has no area type yet (`error` says so): the check is recorded and will be
   analysed when an administrator sets one - say "Received", not "being
   analysed". `due.is_test` in `/my/status` marks a test started by an
   administrator; treat it like any other round.

**History:** `GET /area-checks/my/history` (paged, newest first) is the list
staff see: `{key, at, status, submission_id, photo}` with `status` one of `ok`
(green tick - no problem found), `problem` (orange - the model flagged
something an administrator has not dismissed) or `missed` (grey - asked and
not sent in time; `photo` is null and `at` is when it was asked for). Show the
thumbnail, the date and time and the mark, nothing else; tapping the thumbnail
shows the photo full screen. A check still being analysed is `ok` until
something is flagged. `GET /area-checks/my/submissions` has the detail
(`analysis_status`, `issues_raised`, `flags_pending`) if you need it.
**Language:** the staff screens are in Urdu by default with an Urdu / English
switch kept on the device; the API has no language setting.
Photos: `GET /area-checks/photos/{id}` and `/thumbnail` (JPEG, bearer token;
`404` once `purged_at` is set - photos are deleted on a retention schedule).

**Issues assigned to the user:** `GET /area-checks/my/issues`, then
`GET /area-checks/issues/{id}` (photos with the flagged `box` as fractions of
the picture, history, comments). `POST .../status {"status": "in_progress"}`
to start work, `POST .../comments`, and to resolve: upload an "after" photo
(step 1 above) and `POST /area-checks/issues/{id}/resolve {photo_ids}`.

**Reference lists** for forms: `GET /area-checks/area-types`,
`GET /area-checks/checklist`, `GET /area-checks/shifts`, and `GET /locations`
(each has `area_type`).

**Administrators** (`area_checks:review`, `area_checks:manage`): the review
queue (`GET /area-checks/flags`, `POST /area-checks/flags/{id}/confirm|reject`),
issues (`GET /area-checks/issues`, `PATCH /area-checks/issues/{id}`),
`GET /area-checks/compliance`, `/area-health`, `/dashboard`, `/accuracy`, and
the settings endpoints. See the OpenAPI document for the shapes.
Every flag and issue carries `checklist_item.source_reference` (the standard
the item comes from): show it beside the flag. An issue cannot be closed while
its "after" photo is still being analysed (`409`); `after_result` says when it
is done. `GET /area-checks/review/summary` includes
`locations_without_area_type`.

**Trying the flow** (`area_checks:manage`): `POST /area-checks/test-rounds
{user_ids, window_minutes, reminder_minutes}` asks the chosen people right now
- notification at once, reminder and "missed" at the times given - and returns
who was asked and who was `skipped` (inactive, excused, or a role that does not
send checks). `GET /area-checks/test-rounds` shows the latest ten and how each
person fared. Test rounds are left out of the compliance figures.

## 12. Condition ratings (category experts)

**Only an expert of the item's category rates its condition** - an HOD
(only HODs can be experts; anyone else is a 422) an administrator has
assigned to that category
(`GET/POST /category-experts`, `DELETE /category-experts/{id}`, permission
`reference:manage`; or `expert_category_ids` on `POST /users` / `PATCH
/users/{id}`, which replaces the person's list - `[]` ends it) - and
administrators (`conditions:rate_all`). Show the
rating input only when `expert_category_ids` (from `GET /auth/me`) contains
the item's category, or the user has `conditions:rate_all`.

- `POST /items` / `PATCH /items/{id}` with a `condition_rating` from anyone
  else is a 422 on `condition_rating` ("Only an expert of this category rates
  condition"). Send it null or leave it out. A rating cannot be set back to
  null by anyone (rate again instead).
- **A new item without a rating is a rating request:** the category's experts
  are notified (kind `condition_rating`; while the category has none, the
  administrators). Imported items become requests too.
- `ItemDetail.condition_assessment`: `pending` (a request is waiting),
  `rated_by`, `rated_at`, `note`, and `can_rate` - offer "Rate condition"
  when it is true.
- **The expert's queue:** `GET /condition-ratings?status=pending` (default:
  requests this user may fulfil, oldest first) or `status=rated` (ratings
  given, newest first), in the usual `Page` envelope;
  `GET /condition-ratings/summary` gives `{pending}` for a badge. Each row
  carries `item` (id, asset id, name, category, department, location,
  status), who registered it, and `can_rate` / `can_open_item` - do not link
  to the item when `can_open_item` is false (another department's item stays
  a 404 everywhere else).
- **Earlier items:** `GET /condition-ratings/items?q=&category_id=&unrated=true`
  lists every item in service of the user's categories, every department,
  with its current rating, who rated it and whether a request is waiting.
- **Rating:** `POST /items/{id}/condition-rating {condition_rating, note?}`
  (201) - any item of the expert's categories, request or not; it fulfils a
  waiting request and writes the rating to the item. 403 for a non-expert of
  the item's department, 404 for anyone else, 409 for a disposed or deleted
  item. `GET /items/{id}/condition-ratings` is the item's rating history.

## 13. Store catalogue

The materials each store keeps - consumables, spare parts, stationery,
furniture lines - one entry per material per store. A store belongs to a
department (several stores may belong to one). **Not assets:** no asset id,
sticker, quantity or condition, and not counted in the inventory or the
dashboard. Permissions `stores:view` (every role) and `stores:manage`
(HODs for their own department's stores, administrators any).

- `GET /stores?include_inactive=` - the stores this user may see (`StoreRead`:
  `id`, `code`, `name`, `department_id`, `department_name`, `is_active`).
  `POST /stores {code, name, department_id}` and `PATCH /stores/{id}` (any of
  those, plus `is_active`) need `reference:manage`; moving a store to another
  department takes its catalogue along.
- `GET /store-materials?store_id=&department_id=&q=&material_group=&material_type=&ungrouped=&include_inactive=&limit=&offset=`
  - the usual `Page`, alphabetical. HODs and staff always get their own
  department's stores only. `department_id` = every store of that department.
  `q` searches name and code; `ungrouped=true` = materials with no group.
- `GET /store-materials/summary` - per store this user may see with active
  materials (`store_id`, `store_name`, `department_id`, `department_name`),
  and the count per group (`"Not grouped"` for none): build the store picker
  and group chips from it.
- `GET /store-materials/{id}` - 404 for another department's material.
- `POST /store-materials {store_id, name, code?, material_type?,
  material_group?, unit?, price_control?, notes?}` (201). `price_control` is
  `moving_average` or `standard` (SAP's V / S). Instead of `store_id`, a
  `department_id` is still accepted when that department has exactly one
  store (422 otherwise). 409 when the store already has that name (capitals
  and spaces aside), 403 for another department's store.
- `PATCH /store-materials/{id}` - any of those fields (not the store), plus
  `is_active: false` to retire (nothing is deleted). Offer Edit / Retire only
  when the row's `can_edit` is true. A material carries `store_id`,
  `store_name` and its store's `department_id` / `department_name`.

Every change is in the activity log (`entity_type=store_materials`, `stores`).

## Checklist before release

- [ ] Tokens in secure storage; refresh is serialised; 401 -> refresh once -> retry.
- [ ] `Idempotency-Key` on every `POST /items`, reused across retries of the same save.
- [ ] Photos sent as JPEG (not HEIC), one per request, with upload progress and retry.
- [ ] AI results never overwrite what the user typed; low-confidence values are highlighted.
- [ ] `duplicate_warnings` shown after saving.
- [ ] 422 messages shown beside their fields; other `detail` strings shown as they are.
- [ ] `pending` vs `approved` is clear after a status change or transfer.
- [ ] Unknown JSON fields are ignored (the API will gain more).

## Things to know

- **HTTPS only, for now with a private certificate authority.** The server's
  certificate is issued by a CA that belongs to that server (`mkcert`), not a
  public one, so a device - and your app - must trust that CA or every request
  fails the TLS check. The CA certificate is public and can be fetched from
  `https://<host>:5000/ca/pims-root-ca.crt` (PEM; `/ca/info.json` has its
  SHA-256 fingerprint). Options: install it on the device (the `/setup` page
  walks a user through it; Android apps then also need a network security
  config that trusts user-installed CAs), or bundle it in the app as a trust
  anchor (Android network security config `<certificates src="@raw/...">`,
  iOS custom trust evaluation). **Never disable certificate checking.**
  When PIMS IT provides a domain and a public certificate this goes away:
  make the server address a setting, not a constant. Plain `http://` is not
  served (it answers with a redirect to `https://`).
- Status changes and transfers answer **200**, not 201, although they create a
  request record.
- Server time zone for "today" (alerts, due dates) is Asia/Karachi.
