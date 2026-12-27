#!/usr/bin/env python3
"""Build the Grafana field dashboard JSON for MAR Ground Station."""

import json
from typing import Any, Dict, List

DATASOURCE = {"type": "prometheus", "uid": "mar-prometheus"}


def _stat_panel(
    panel_id: int,
    title: str,
    expr: str,
    grid_pos: Dict[str, int],
    unit: str = "none",
    mappings: List[Dict[str, Any]] | None = None,
    thresholds: List[Dict[str, Any]] | None = None,
) -> Dict[str, Any]:
    defaults: Dict[str, Any] = {
        "unit": unit,
        "noValue": "N/D",
    }
    if mappings:
        defaults["mappings"] = mappings
    if thresholds:
        defaults["thresholds"] = {"mode": "absolute", "steps": thresholds}
    return {
        "id": panel_id,
        "title": title,
        "type": "stat",
        "datasource": DATASOURCE,
        "gridPos": grid_pos,
        "fieldConfig": {"defaults": defaults, "overrides": []},
        "options": {
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "colorMode": "background",
            "graphMode": "none",
        },
        "targets": [{"refId": "A", "expr": expr, "instant": True, "range": False}],
    }


def _ts_panel(
    panel_id: int,
    title: str,
    targets: List[Dict[str, str]],
    grid_pos: Dict[str, int],
    unit: str = "none",
) -> Dict[str, Any]:
    return {
        "id": panel_id,
        "title": title,
        "type": "timeseries",
        "datasource": DATASOURCE,
        "gridPos": grid_pos,
        "fieldConfig": {
            "defaults": {"unit": unit, "noValue": "Dato non disponibile"},
            "overrides": [],
        },
        "targets": [
            {
                "refId": chr(65 + idx),
                "expr": item["expr"],
                "legendFormat": item.get("legend", ""),
                "instant": False,
                "range": True,
            }
            for idx, item in enumerate(targets)
        ],
    }


def build_dashboard() -> Dict[str, Any]:
    up_mappings = [
        {
            "type": "value",
            "options": {
                "0": {"text": "OFFLINE", "color": "red"},
                "1": {"text": "ONLINE", "color": "green"},
            },
        }
    ]
    up_thresholds = [
        {"color": "red", "value": None},
        {"color": "green", "value": 1},
    ]

    panels: List[Dict[str, Any]] = [
        _stat_panel(
            1,
            "Rover Federation",
            'up{job="rover-federation"}',
            {"x": 0, "y": 0, "w": 6, "h": 4},
            mappings=up_mappings,
            thresholds=up_thresholds,
        ),
        _stat_panel(
            2,
            "Rover Node Exporter",
            'up{job="rpi5-node-exporter"}',
            {"x": 6, "y": 0, "w": 6, "h": 4},
            mappings=up_mappings,
            thresholds=up_thresholds,
        ),
        _stat_panel(
            3,
            "Deployment Ready (mar-system)",
            'count(kube_deployment_status_replicas_available{namespace="mar-system"} == kube_deployment_spec_replicas{namespace="mar-system"})',
            {"x": 12, "y": 0, "w": 6, "h": 4},
            thresholds=[
                {"color": "red", "value": None},
                {"color": "yellow", "value": 5},
                {"color": "green", "value": 6},
            ],
        ),
        _stat_panel(
            4,
            "Temperatura SoC RPi5",
            'max(node_thermal_zone_temp{job="rpi5-node-exporter"})',
            {"x": 18, "y": 0, "w": 6, "h": 4},
            unit="celsius",
            thresholds=[
                {"color": "green", "value": None},
                {"color": "yellow", "value": 68},
                {"color": "red", "value": 78},
            ],
        ),
        _ts_panel(
            5,
            "CPU Rover (%)",
            [
                {
                    "expr": '100 * (1 - avg(rate(node_cpu_seconds_total{job="rpi5-node-exporter",mode="idle"}[2m])))',
                    "legend": "CPU totale",
                }
            ],
            {"x": 0, "y": 4, "w": 12, "h": 7},
            unit="percent",
        ),
        _ts_panel(
            6,
            "RAM Disponibile Rover",
            [
                {
                    "expr": 'node_memory_MemAvailable_bytes{job="rpi5-node-exporter"}',
                    "legend": "MemAvailable",
                }
            ],
            {"x": 12, "y": 4, "w": 12, "h": 7},
            unit="bytes",
        ),
        _ts_panel(
            7,
            "Disco Root Disponibile Rover",
            [
                {
                    "expr": 'node_filesystem_avail_bytes{job="rpi5-node-exporter",mountpoint="/"}',
                    "legend": "Root /",
                }
            ],
            {"x": 0, "y": 11, "w": 12, "h": 7},
            unit="bytes",
        ),
        _ts_panel(
            8,
            "Rete Rover (wlan0 / eth0)",
            [
                {
                    "expr": 'rate(node_network_receive_bytes_total{job="rpi5-node-exporter",device!="lo"}[2m])',
                    "legend": "RX {{device}}",
                },
                {
                    "expr": 'rate(node_network_transmit_bytes_total{job="rpi5-node-exporter",device!="lo"}[2m])',
                    "legend": "TX {{device}}",
                },
            ],
            {"x": 12, "y": 11, "w": 12, "h": 7},
            unit="Bps",
        ),
        _ts_panel(
            9,
            "Deployment K3s Disponibili (mar-system)",
            [
                {
                    "expr": 'kube_deployment_status_replicas_available{namespace="mar-system"}',
                    "legend": "{{deployment}}",
                }
            ],
            {"x": 0, "y": 18, "w": 12, "h": 7},
            unit="short",
        ),
        _ts_panel(
            10,
            "Restart Container K3s (15m)",
            [
                {
                    "expr": 'increase(kube_pod_container_status_restarts_total{namespace="mar-system"}[15m])',
                    "legend": "{{container}}",
                }
            ],
            {"x": 12, "y": 18, "w": 12, "h": 7},
            unit="short",
        ),
    ]

    return {
        "title": "MAR Field — Rover & Ground Station",
        "uid": "mar-field",
        "schemaVersion": 39,
        "refresh": "15s",
        "time": {"from": "now-30m", "to": "now"},
        "panels": panels,
    }


if __name__ == "__main__":
    print(json.dumps(build_dashboard(), indent=2))
