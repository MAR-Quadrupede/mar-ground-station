#!/usr/bin/env bash
set -euo pipefail

ROVER_IP="${MAR_ROVER_IP:-192.168.42.2}"
FAILED=0
TMP_DIR=$(mktemp -d)
trap 'rm -rf -- "$TMP_DIR"' EXIT

check_http() {
    local name=$1 url=$2 expected_mime=${3:-}
    local body_file="$TMP_DIR/$name.body"
    local result
    if result=$(curl --silent --show-error --fail --max-time 4 \
        --output "$body_file" \
        --write-out '%{http_code} %{content_type} %{time_total}' "$url") &&
        [[ $result == 200\ * ]] &&
        [[ -z $expected_mime || $result == "200 $expected_mime "* ]]; then
        printf 'check=%s status=ok response="%s"\n' "$name" "$result"
        return 0
    else
        printf 'check=%s status=failed response="%s"\n' "$name" "${result:-curl-error}" >&2
        FAILED=1
        return 1
    fi
}

check_jpeg() {
    local side=$1
    local url="http://$ROVER_IP:30080/snapshot_${side}.jpg"
    local body_file="$TMP_DIR/camera-$side.body"
    if check_http "camera-$side" "$url" "image/jpeg"; then
        local hdr ftr
        hdr=$(od -An -tx1 -N2 "$body_file" | tr -d '[:space:]')
        ftr=$(tail -c 2 "$body_file" | od -An -tx1 | tr -d '[:space:]')
        if [[ $hdr != ffd8 || $ftr != ffd9 ]]; then
            printf 'check=camera-%s status=failed reason="invalid-jpeg-markers hdr=%s ftr=%s"\n' \
                "$side" "$hdr" "$ftr" >&2
            FAILED=1
        fi
    fi
}

check_tcp() {
    local name=$1 host=$2 port=$3
    if timeout 3 bash -c "</dev/tcp/$host/$port" 2>/dev/null; then
        printf 'check=%s status=ok target=%s:%s\n' "$name" "$host" "$port"
    else
        printf 'check=%s status=failed target=%s:%s\n' "$name" "$host" "$port" >&2
        FAILED=1
    fi
}

check_systemd_active() {
    local unit=$1
    if command -v systemctl >/dev/null 2>&1; then
        if systemctl is-active --quiet "$unit"; then
            printf 'check=gs-%s status=ok\n' "$unit"
        else
            printf 'check=gs-%s status=failed\n' "$unit" >&2
            FAILED=1
        fi
    fi
}

check_systemd_active mar-ground-station
check_systemd_active hostapd
check_systemd_active dnsmasq

check_jpeg left
check_jpeg right
check_http vision-status "http://$ROVER_IP:30080/api/status" "application/json" || true
check_http rover-prometheus "http://$ROVER_IP:30090/-/ready" || true
check_http rover-grafana "http://$ROVER_IP:30300/api/health" "application/json" || true
check_tcp rover-gateway-ws "$ROVER_IP" 30765

exit "$FAILED"
