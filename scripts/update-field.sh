#!/usr/bin/env bash
set -euo pipefail
cd /opt/mar-ground-station

readonly remote=https://github.com/MAR-Quadrupede/mar-ground-station.git
previous=$(git rev-parse HEAD)
GIT_TERMINAL_PROMPT=0 git fetch --no-tags "$remote" refs/heads/main
candidate=$(git rev-parse FETCH_HEAD)
[[ "$previous" != "$candidate" ]] || exit 0
git merge-base --is-ancestor "$previous" "$candidate"
[[ -z $(git status --porcelain --untracked-files=no) ]]
# Host provisioning and dependency changes require a separate maintenance step.
git diff --quiet "$previous" "$candidate" -- requirements.txt || {
    echo 'Dependencies changed: provision them before deploying.' >&2; exit 1;
}

stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
git archive "$candidate" | tar -xf - -C "$stage"
(cd "$stage" && PYTHONPATH=. /opt/mar-ground-station/venv/bin/python -m pytest -q)
git merge --ff-only "$candidate"
if systemctl restart mar-ground-station && timeout 15 bash -c '
    until curl -fsS -m 2 http://127.0.0.1:8000/health >/dev/null; do sleep 1; done
'; then
    printf 'Deployed %s\n' "$candidate"
else
    git reset --keep "$previous"
    systemctl restart mar-ground-station
    exit 1
fi
