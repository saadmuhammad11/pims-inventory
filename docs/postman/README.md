# Postman collection

`PAMS.postman_collection.json` holds every `/api/v1` operation, one folder per
tag, with example bodies taken from the API's own schemas. It is generated -
rebuild it after an API change with `make postman` (works against whichever
stack is running); do not edit it by hand.

## Use it (Postman app or the Postman extension for VS Code)

1. Import `PAMS.postman_collection.json` and one of the environments:
   `PAMS-production.postman_environment.json` (`./run.sh`, HTTPS on port 5000)
   or `PAMS-development.postman_environment.json` (`make up`, port 8000).
   From another device, change `baseUrl` to the server's address.
2. Set `username` and `password` in the environment.
3. Send **auth > Sign in with username and password**. Its test script stores
   `accessToken` and `refreshToken`; every other request sends the access token.
4. The access token lasts 15 minutes: send **auth > Refresh** for a new pair.

Query parameters are listed but switched off - tick the ones you want. Path
parameters (`:item_id`, ...) are set in the request's *Params* tab.
File uploads (photos, imports, the area-check photo) need a file chosen in
the *Body* tab.

Production uses the hospital's private certificate authority. Either add
`/ca/pims-root-ca.crt` (from the `/setup` page) under Settings > Certificates
> CA certificates, or switch off "SSL certificate verification".

Requests act on real data - the collection is not a test suite. Use the
development stack to try things out.
