#!/usr/bin/env bash
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo 'Run as root.' >&2; exit 1; }
umask 077
base=/etc/mar-ground-station/operator
[[ ! -e "$base" ]] || { echo 'Operator configuration already exists.'; exit 0; }
install -d -m 700 "$(dirname "$base")"
stage=$(mktemp -d "${base}.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT

openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -sha256 -subj '/CN=MAR Ground Station Local CA' \
    -addext 'basicConstraints=critical,CA:TRUE,pathlen:0' -addext 'keyUsage=critical,keyCertSign,cRLSign' \
    -keyout "$stage/ca.key" -out "$stage/ca.crt"
openssl req -new -newkey rsa:2048 -nodes -subj '/CN=MAR Ground Station' \
    -keyout "$stage/tls.key" -out "$stage/tls.csr"

printf '%s\n' 'basicConstraints=critical,CA:FALSE' 'keyUsage=critical,digitalSignature,keyEncipherment' \
    'extendedKeyUsage=serverAuth' 'subjectAltName=IP:192.168.42.1,IP:192.168.188.166,IP:100.123.101.11' > "$stage/extensions"
openssl x509 -req -days 180 -sha256 -in "$stage/tls.csr" -CA "$stage/ca.crt" \
    -CAkey "$stage/ca.key" -CAcreateserial -extfile "$stage/extensions" -out "$stage/tls.crt"
openssl verify -CAfile "$stage/ca.crt" -verify_ip 192.168.42.1 "$stage/tls.crt"
printf 'GS_OPERATOR_KEY=%s\nGS_TLS_CERT=%s/tls.crt\nGS_TLS_KEY=%s/tls.key\n' \
    "$(openssl rand -hex 32)" "$base" "$base" > "$stage/operator.env"
rm -- "$stage/tls.csr" "$stage/extensions"
mv -T -- "$stage" "$base"
printf 'Operator configuration provisioned at %s\n' "$base"
