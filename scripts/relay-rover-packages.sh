#!/usr/bin/env bash
set -euo pipefail
umask 077
export HOME=/var/lib/mar-rover-relay
cd "$HOME"
exec 9>.lock
flock -n 9 || exit 0
stage=$(mktemp -d "$HOME/stage.XXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cd "$stage"
fetch() { curl -fLsS --retry 1 --connect-timeout 10 --max-time 1200 \
    --speed-limit 1 --speed-time 60 "$@"; }
log_phase() { printf '%s sha=%s phase=%s %s\n' "$repo" "$sha" "$1" "${2:-}"; }
repos=(mar-lidar-service mar-dashboard mar-decision-engine mar-gateway mar-serial-bridge mar-vision-service mar-storage-service)
deploy() (
    set -euo pipefail
    repo=$1
    sha=unknown
    trap 'rc=$?; log_phase failed "exit=$rc line=$LINENO" >&2' ERR
    mkdir "$repo"; cd "$repo"
    remote="https://github.com/MAR-Quadrupede/$repo"
    sha=$(GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code "$remote.git" refs/heads/main | cut -f1)
    [[ $sha =~ ^[0-9a-f]{40}$ ]]
    marker="$HOME/$repo.sha"
    if [[ -f $marker && $(<"$marker") == "$sha" ]]; then exit 0; fi
    url="$remote/releases/download/deploy-$sha"
    status=$(curl -LsS --connect-timeout 10 --max-time 30 -o SHA256SUMS -w '%{http_code}' "$url/SHA256SUMS")
    if [[ $status == 404 ]]; then printf '%s: awaiting package for %s\n' "$repo" "$sha"; exit 0; fi
    [[ $status == 200 ]]
    mapfile -t parts < SHA256SUMS
    (( ${#parts[@]} >= 1 && ${#parts[@]} <= 10 ))
    for i in "${!parts[@]}"; do
        printf -v part 'part-%03d' "$i"
        [[ ${parts[i]} =~ ^[0-9a-f]{64}[[:space:]][[:space:]]$part$ ]]
        log_phase download-start "$part ($((i+1))/${#parts[@]})"
        fetch -o "$part" -w "$repo sha=$sha phase=download-finished part=$part bytes=%{size_download} seconds=%{time_total} http=%{http_code}\n" "$url/$part"
    done
    log_phase checksum-start
    sha256sum --strict -c SHA256SUMS
    log_phase checksum-ok
    [[ $(git ls-remote --exit-code "$remote.git" refs/heads/main | cut -f1) == "$sha" ]]
    log_phase rover-install-start
    { printf '%s %s\n' "$repo" "$sha"; cat part-*; } |
        dbclient -T -i "$HOME/id_ed25519" root@192.168.42.2 mar-install
    log_phase rover-install-acknowledged
    if [[ $repo == mar-vision-service ]]; then
        log_phase smoke-test-start
        for side in left right; do
            mime=$(curl -fsS --max-time 5 --retry 6 --retry-delay 2 --retry-connrefused -o "snapshot-$side.jpg" \
                -w '%{content_type}' "http://192.168.42.2:30080/snapshot_$side.jpg")
            frame="snapshot-$side.jpg"
            [[ $mime == image/jpeg && -s $frame ]]
            [[ $(od -An -tx1 -N2 "$frame" | tr -d '[:space:]') == ffd8 ]]
            [[ $(tail -c 2 "$frame" | od -An -tx1 | tr -d '[:space:]') == ffd9 ]]
            log_phase snapshot-ok "$side"
        done
    fi
    printf '%s\n' "$sha" > "$marker.tmp"
    mv "$marker.tmp" "$marker"
    log_phase complete
)
failed=0
for repo in "${repos[@]}"; do
    deploy "$repo" & pid=$!
    wait "$pid" || failed=1
done
exit "$failed"
