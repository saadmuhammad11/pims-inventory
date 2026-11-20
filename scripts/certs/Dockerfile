# The certificate tool used by ./run.sh: mkcert (local certificate authority)
# and openssl, so neither has to be installed on the host.
# Both base images are multi-arch (linux/arm64 included).
FROM golang:1-alpine AS build
# Pure Go, statically linked: runs on any Linux base image.
RUN CGO_ENABLED=0 go install filippo.io/mkcert@v1.4.4

# The backend's base image: already on the machine, and it ships the openssl
# command, so nothing has to be installed here.
FROM python:3.12-slim
COPY --from=build /go/bin/mkcert /usr/local/bin/mkcert
COPY certs.sh /usr/local/bin/pims-certs
ENTRYPOINT ["/bin/sh", "/usr/local/bin/pims-certs"]
