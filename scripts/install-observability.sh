#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OBS_DIR="$REPO_DIR/observability"
SYS_DIR="$REPO_DIR/systemd"

echo "[1/5] Installing Prometheus & Alertmanager configs..."
install -d -m 0755 /etc/prometheus
install -m 0644 "$OBS_DIR/prometheus.yml" /etc/prometheus/mar-field.yml
install -m 0644 "$OBS_DIR/alerts.yml" /etc/prometheus/mar-alerts.yml
install -m 0644 "$OBS_DIR/alertmanager.yml" /etc/prometheus/mar-alertmanager.yml

if command -v promtool >/dev/null 2>&1; then
    promtool check config /etc/prometheus/mar-field.yml
    promtool check rules /etc/prometheus/mar-alerts.yml
fi
if command -v amtool >/dev/null 2>&1; then
    amtool check-config /etc/prometheus/mar-alertmanager.yml
fi

echo "[2/5] Installing Grafana provisioning & dashboard..."
install -d -m 0755 /etc/grafana/provisioning/datasources /etc/grafana/provisioning/dashboards /var/lib/grafana/mar-dashboards
install -m 0640 -o root -g grafana "$OBS_DIR/grafana-datasource.yml" /etc/grafana/provisioning/datasources/mar-field.yml
install -m 0640 -o root -g grafana "$OBS_DIR/grafana-dashboards.yml" /etc/grafana/provisioning/dashboards/mar-field.yml
python3 "$OBS_DIR/build-dashboard.py" > /var/lib/grafana/mar-dashboards/mar-field.json.tmp
chown root:grafana /var/lib/grafana/mar-dashboards/mar-field.json.tmp
chmod 0640 /var/lib/grafana/mar-dashboards/mar-field.json.tmp
mv /var/lib/grafana/mar-dashboards/mar-field.json.tmp /var/lib/grafana/mar-dashboards/mar-field.json

echo "[3/5] Installing systemd units and overrides..."
install -m 0755 "$REPO_DIR/scripts/check-rover-observability.sh" /usr/local/sbin/mar-check-rover-observability
install -m 0644 "$SYS_DIR/mar-rover-observability.service" /etc/systemd/system/mar-rover-observability.service
install -m 0644 "$SYS_DIR/mar-rover-observability.timer" /etc/systemd/system/mar-rover-observability.timer

install -d -m 0755 /etc/systemd/system/prometheus.service.d \
    /etc/systemd/system/prometheus-alertmanager.service.d \
    /etc/systemd/system/grafana-server.service.d
install -m 0644 "$SYS_DIR/prometheus-field.override.conf" /etc/systemd/system/prometheus.service.d/override.conf
install -m 0644 "$SYS_DIR/alertmanager-field.override.conf" /etc/systemd/system/prometheus-alertmanager.service.d/override.conf
install -m 0644 "$SYS_DIR/grafana-field.override.conf" /etc/systemd/system/grafana-server.service.d/override.conf

echo "[4/5] Reloading systemd and restarting observability stack..."
systemctl daemon-reload
systemctl enable --now prometheus prometheus-alertmanager grafana-server mar-rover-observability.timer
systemctl restart prometheus prometheus-alertmanager grafana-server

echo "[5/5] Running live observability check..."
/usr/local/sbin/mar-check-rover-observability
echo "✓ Observability stack installed and verified."
