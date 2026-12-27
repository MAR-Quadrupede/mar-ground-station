#!/usr/bin/env bash
set -euo pipefail
[[ ${SSH_CONNECTION:-} == '192.168.42.1 '* ]]
read -r name sha extra
[[ -z $extra && $sha =~ ^[0-9a-f]{40}$ ]]
k=(/usr/local/bin/k3s kubectl -n mar-system)
case "$name" in
    mar-dashboard|mar-decision-engine|mar-gateway|mar-lidar-service|mar-serial-bridge|mar-vision-service)
        docker load
        image="$name:$sha"
        [[ $(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$image") == linux/arm64 ]]
        container=$("${k[@]}" get deployment "$name" -o jsonpath='{.spec.template.spec.containers[0].name}')
        "${k[@]}" set image "deployment/$name" "$container=$image"
        "${k[@]}" rollout status "deployment/$name" --timeout=180s
        [[ $("${k[@]}" get deployment "$name" -o jsonpath='{.spec.template.spec.containers[0].image}') == "$image" ]]
        printf 'rollout-verified service=%s image=%s\n' "$name" "$image"
        ;;
    mar-storage-service)
        stage=$(mktemp -d)
        trap 'rm -rf -- "$stage"' EXIT
        tar -xz -C "$stage" -- k8s/configmap.yaml k8s/kustomization.yaml k8s/minio.yaml k8s/postgres.yaml k8s/redis.yaml
        "${k[@]}" apply -k "$stage/k8s"
        for app in mar-postgres mar-redis mar-s3; do
            "${k[@]}" rollout status "deployment/$app" --timeout=180s
        done
        ;;
    *) exit 2 ;;
esac
