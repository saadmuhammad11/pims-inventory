#!/bin/sh
# Runs inside the certificate tool container (scripts/certs/Dockerfile). Not for
# the host: ./run.sh calls it. /certs is the ./certs folder of the project.
#
#   certs.sh mkcert <name-or-ip>...   local CA + a certificate for those names
#   certs.sh provided                 install the certificate mounted at /in
#   certs.sh vapid                    print a new web push (VAPID) key pair
#
# What it keeps under /certs:
#   ca/       the local certificate authority (mkcert). rootCA-key.pem is the
#             secret that can sign for ANY site on devices trusting this CA:
#             it never leaves this folder and is never served.
#   live/     cert.pem + key.pem - what nginx serves, in either mode
#   public/   pims-root-ca.crt + info.json - what the /setup page offers for
#             download (mkcert mode only; empty in provided mode)
set -eu

DIR=/certs
LIVE="$DIR/live"
PUBLIC="$DIR/public"
RENEW_DAYS=30

say() { echo "    $*"; }
fail() { echo "ERROR: $*" >&2; exit 1; }

fingerprint() { openssl x509 -in "$1" -noout -fingerprint -sha256 | cut -d= -f2; }
expiry() { openssl x509 -in "$1" -noout -enddate | cut -d= -f2; }
# "yes" when both files exist with the same contents.
same() { [ -f "$1" ] && [ -f "$2" ] && [ "$(openssl sha256 <"$1")" = "$(openssl sha256 <"$2")" ] && echo yes || echo no; }
json_list() { printf '%s\n' "$@" | sed 's/.*/"&"/' | paste -sd, -; }

prepare() {
  mkdir -p "$DIR/ca" "$LIVE" "$PUBLIC"
  chmod 755 "$DIR" "$LIVE" "$PUBLIC"
  chmod 700 "$DIR/ca"
}

mkcert_mode() {
  [ $# -gt 0 ] || fail "no names given"
  prepare
  export CAROOT="$DIR/ca"
  wanted="$(printf '%s\n' "$@" | sort -u | tr '\n' ' ')"

  reason=""
  if [ ! -f "$CAROOT/rootCA.pem" ] || [ ! -f "$CAROOT/rootCA-key.pem" ]; then
    reason="first run: creating the local certificate authority"
  elif [ ! -f "$LIVE/cert.pem" ] || [ ! -f "$LIVE/key.pem" ]; then
    reason="no certificate yet"
  elif [ "$(cat "$LIVE/names.txt" 2>/dev/null || true)" != "$wanted" ]; then
    reason="this machine's addresses changed"
  elif ! openssl verify -CAfile "$CAROOT/rootCA.pem" "$LIVE/cert.pem" >/dev/null 2>&1; then
    reason="the current certificate was not issued by this CA"
  elif ! openssl x509 -in "$LIVE/cert.pem" -noout -checkend $((RENEW_DAYS * 86400)) >/dev/null; then
    reason="the certificate expires within ${RENEW_DAYS} days"
  fi

  if [ -n "$reason" ]; then
    say "New certificate ($reason)"
    # mkcert creates the CA in $CAROOT when there is none. Its "not installed
    # in the system trust store" note does not apply inside this container.
    if ! mkcert -cert-file "$LIVE/cert.pem.new" -key-file "$LIVE/key.pem.new" "$@" >/tmp/mkcert.log 2>&1; then
      cat /tmp/mkcert.log >&2
      fail "mkcert could not create the certificate"
    fi
    mv "$LIVE/key.pem.new" "$LIVE/key.pem"
    mv "$LIVE/cert.pem.new" "$LIVE/cert.pem"
    printf '%s' "$wanted" >"$LIVE/names.txt"
  else
    say "Certificate is current"
  fi
  chmod 600 "$LIVE/key.pem" "$CAROOT/rootCA-key.pem"
  chmod 644 "$LIVE/cert.pem"

  # The public half of the CA, for devices to download and trust.
  cp "$CAROOT/rootCA.pem" "$PUBLIC/pims-root-ca.crt"
  cat >"$PUBLIC/info.json" <<JSON
{
  "mode": "mkcert",
  "ca_name": "$(openssl x509 -in "$CAROOT/rootCA.pem" -noout -subject -nameopt multiline | sed -n 's/^ *commonName *= //p' | sed 's/["\\]//g')",
  "ca_fingerprint_sha256": "$(fingerprint "$CAROOT/rootCA.pem")",
  "ca_expires": "$(expiry "$CAROOT/rootCA.pem")",
  "certificate_expires": "$(expiry "$LIVE/cert.pem")",
  "names": [$(json_list "$@")]
}
JSON
  chmod 644 "$PUBLIC/pims-root-ca.crt" "$PUBLIC/info.json"
  say "Covers: $*"
  say "Valid until: $(expiry "$LIVE/cert.pem")"
  say "CA fingerprint (SHA-256): $(fingerprint "$CAROOT/rootCA.pem")"
}

provided_mode() {
  prepare
  [ -r /in/cert.pem ] || fail "cannot read the certificate file (TLS_CERT_FILE)"
  [ -r /in/key.pem ] || fail "cannot read the private key file (TLS_KEY_FILE)"
  openssl x509 -in /in/cert.pem -noout >/dev/null 2>&1 ||
    fail "TLS_CERT_FILE is not a PEM certificate (it must start with -----BEGIN CERTIFICATE-----)"
  cert_key="$(openssl x509 -in /in/cert.pem -noout -pubkey | openssl pkey -pubin -outform DER 2>/dev/null | openssl sha256)"
  key_key="$(openssl pkey -in /in/key.pem -pubout -outform DER 2>/dev/null | openssl sha256)" ||
    fail "TLS_KEY_FILE is not a readable private key (it must not be password-protected)"
  [ "$cert_key" = "$key_key" ] || fail "TLS_KEY_FILE is not the private key of TLS_CERT_FILE"
  openssl x509 -in /in/cert.pem -noout -checkend 0 >/dev/null ||
    fail "the certificate expired on $(expiry /in/cert.pem)"
  if ! openssl x509 -in /in/cert.pem -noout -checkend $((RENEW_DAYS * 86400)) >/dev/null; then
    echo "!!  The certificate expires on $(expiry /in/cert.pem): renew it soon."
  fi

  if [ "$(same /in/cert.pem "$LIVE/cert.pem")$(same /in/key.pem "$LIVE/key.pem")" != "yesyes" ]; then
    cp /in/key.pem "$LIVE/key.pem.new" && chmod 600 "$LIVE/key.pem.new"
    cp /in/cert.pem "$LIVE/cert.pem.new" && chmod 644 "$LIVE/cert.pem.new"
    mv "$LIVE/key.pem.new" "$LIVE/key.pem"
    mv "$LIVE/cert.pem.new" "$LIVE/cert.pem"
    say "Certificate installed"
  else
    say "Certificate is current"
  fi
  rm -f "$LIVE/names.txt"
  # No private CA in this mode: nothing for devices to install.
  rm -f "$PUBLIC/pims-root-ca.crt" "$PUBLIC/info.json"
  say "Issued to: $(openssl x509 -in "$LIVE/cert.pem" -noout -ext subjectAltName 2>/dev/null | tail -n +2 | sed 's/^ *//')"
  say "Valid until: $(expiry "$LIVE/cert.pem")"
}

b64url() { base64 | tr '+/' '-_' | tr -d '=\n'; }

# A P-256 key pair in the form web push uses: the raw 32-byte private key and
# the 65-byte uncompressed public point, both base64url without padding.
vapid() {
  key="$(openssl ecparam -name prime256v1 -genkey -noout 2>/dev/null)"
  # SEC1 DER: 30 77 02 01 01 04 20 <32 bytes of private key> ...
  private="$(printf '%s\n' "$key" | openssl ec -outform DER 2>/dev/null | tail -c +8 | head -c 32 | b64url)"
  public="$(printf '%s\n' "$key" | openssl ec -pubout -outform DER 2>/dev/null | tail -c 65 | b64url)"
  [ ${#private} -eq 43 ] && [ ${#public} -eq 87 ] || fail "could not generate the key pair"
  echo "VAPID_PUBLIC_KEY=$public"
  echo "VAPID_PRIVATE_KEY=$private"
}

case "${1:-}" in
  mkcert)   shift; mkcert_mode "$@" ;;
  provided) provided_mode ;;
  vapid)    vapid ;;
  *)        fail "usage: certs.sh mkcert <name>... | provided | vapid" ;;
esac
