# Postman collection

`PAMS.postman_collection.json` holds every `/api/v1` operation (202), one
folder per tag, with example requests taken from the API's own schemas. It is
generated from the OpenAPI document by `backend/app/scripts/postman_collection.py`
- rebuild it after an API change with `make postman`, and do not edit it by hand.

## Use it (Postman app, or the Postman extension for VS Code)

1. Import `PAMS.postman_collection.json` and one environment:
   `PAMS-production.postman_environment.json` (`./run.sh`, HTTPS on port 5000)
   or `PAMS-development.postman_environment.json` (`make up`, port 8000).
   From a phone or another computer, change `baseUrl` to the server's address.
2. Set `username` and `password` in the environment.
3. Send **auth > Sign in with username and password**. It stores
   `accessToken` and `refreshToken`; every other request sends the access token.
4. The access token lasts 15 minutes: send **auth > Refresh** for a new pair.

**Ids are variables.** Every path parameter is a collection variable
(`{{item_id}}`, `{{ticket_id}}`, `{{verification_id}}`, ...; default 1), and
ids in example bodies (`category_id`, `department_id`, `location_id`, ...) use
the same variables. Set one once and every request uses it. A request that
creates something stores the new id in its variable: "Create an item" sets
`item_id`, "Upload one or more photos" sets `photo_id`, "Report a problem"
sets `ticket_id` and `repair_id`, a status change or transfer sets `request_id`.

**Examples are examples.** Query parameters are listed but switched off - tick
the ones you want. The example bodies satisfy the schema, not the data: change
names, ids and dates to real ones. The upload requests point at the files in
`files/` (a photo and a small Excel sheet); if Postman cannot find them, choose
the file again in the request's *Body* tab.

**Every response is checked** by the collection's test script (the *Tests* /
*Scripts* tab of the collection itself), against the OpenAPI document:

- no 500;
- the status code is one the operation documents;
- a 2xx JSON body matches the documented response schema (field names,
  types, required fields, enums);
- an error body is JSON with `detail`;
- a file download has the documented Content-Type (PDF, Excel, JPEG, PNG).

The results are in the *Test Results* tab of each response. A failure means
the server and its documentation disagree - report it, it is a bug.

Production uses the hospital's private certificate authority. Either add
`/ca/pims-root-ca.crt` (from the `/setup` page) under Settings > Certificates
> CA certificates, or switch off "SSL certificate verification".

Requests act on real data - against production they create, change and
delete real records. Try things on the development stack.

## The automated run: `make api-test`

`make api-test` rebuilds the collection, starts a throw-away API with its own
in-memory database (`docker-compose.apitest.yml`: seed data plus the demo
inventory, nothing shared with the live system), sends all 202 requests in
order with Newman as the seeded administrator, and fails if any check fails.
The run uses `user_id=2` (staff1) so that the user requests do not reset the
administrator it is signed in as.

Not every request reaches its success path in that run - some need state
the run cannot make (a flag needs the vision model; the assistant is off;
deleting a photo comes before reporting a problem with it). Those answer a
documented 404 / 409 / 422 / 503, which is still checked.
