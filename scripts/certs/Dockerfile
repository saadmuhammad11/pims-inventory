# The certificate tool used by ./run.sh: mkcert (local certificate authority)
# and openssl, so neither has to be installed on the host.
# Both base images are multi-arch (linux/arm64 included), pinned by digest
# like every other image: this one makes and handles the CA's private key and
# the push keys, so a rebuild must not pick up whatever the tag points at now.
# To take updates, pull and copy the new digest in.
FROM golang:1-alpine@sha256:70bd7ddea8b6cbe5d6943cde279d6b67feb10cc924fb9100d1d8757c1575b280 AS build
# Pure Go, statically linked: runs on any Linux base image.
RUN CGO_ENABLED=0 go install filippo.io/mkcert@v1.4.4

# The backend's base image: already on the machine, and it ships the openssl
# command, so nothing has to be installed here. Same digest as backend/Dockerfile.
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b
COPY --from=build /go/bin/mkcert /usr/local/bin/mkcert
COPY certs.sh /usr/local/bin/pims-certs
ENTRYPOINT ["/bin/sh", "/usr/local/bin/pims-certs"]
