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
fetch() { curl -fLsS --retry 1 --connect-timeout 10 --max-time 1200 "$@"; }
repos=(mar-lidar-service mar-dashboard mar-decision-engine mar-gateway mar-serial-bridge mar-vision-service mar-storage-service)
deploy() (
    set -euo pipefail
    repo=$1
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
        fetch -o "$part" "$url/$part"
    done
    sha256sum --strict -c SHA256SUMS
    [[ $(git ls-remote --exit-code "$remote.git" refs/heads/main | cut -f1) == "$sha" ]]
    { printf '%s %s\n' "$repo" "$sha"; cat part-*; } |
        dbclient -T -i "$HOME/id_ed25519" root@192.168.42.2 mar-install
    printf '%s\n' "$sha" > "$marker.tmp"
    mv "$marker.tmp" "$marker"
)
failed=0
for repo in "${repos[@]}"; do
    deploy "$repo" & pid=$!
    wait "$pid" || failed=1
done
exit "$failed"
