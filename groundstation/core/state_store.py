"""
M.A.R. Ground Station — Central State Store
Thread-safe centralized telemetry and status store aggregating rover data, radio stats, and transport mode.
"""

import threading
import time
from typing import Dict, Any, Optional


class GroundStationStateStore:
    def __init__(self):
        self._lock = threading.Lock()
        self.active_transport: str = "DISCONNECTED"  # "IP", "LORA", "DISCONNECTED"
        self.transport_mode: str = "AUTO"  # "AUTO", "FORCE_IP", "FORCE_LORA"

        # Rover Telemetry Cache
        self.last_telemetry_time: float = 0.0
        self.telemetry: Dict[str, Any] = {
            "imu": {"roll": 0.0, "pitch": 0.0},
            "lidar": {"front_distance_cm": 0, "front_distance_m": 0.0},
            "ultrasonic": {"distance_cm": 0},
            "battery": {"voltage": 0.0},
            "fsm": {"state": "BOOT", "reason": "INIT"},
            "source": "NONE",
        }

        # Subsystem Metrics
        self.rf_metrics: Dict[str, Any] = {
            "rssi_dbm": -999.0,
            "snr_db": 0.0,
            "tx_count": 0,
            "rx_count": 0,
            "link_alive": False,
            "backend": "none",
        }

        self.ip_metrics: Dict[str, Any] = {
            "connected": False,
            "endpoint": "",
            "latency_ms": 0.0,
            "last_rx_time": 0.0,
        }

        self.commander_metrics: Dict[str, Any] = {
            "connected_clients": 0,
            "last_command_time": 0.0,
            "last_command": "NONE",
            "last_source": "NONE",
        }

        self.alerts: list = []

    def update_telemetry(self, data: Dict[str, Any], source: str):
        with self._lock:
            self.last_telemetry_time = time.time()
            if "imu" in data:
                self.telemetry["imu"] = data["imu"]
            if "lidar" in data:
                self.telemetry["lidar"] = data["lidar"]
            if "ultrasonic" in data:
                self.telemetry["ultrasonic"] = data["ultrasonic"]
            if "battery" in data:
                self.telemetry["battery"] = data["battery"]
            if "fsm" in data:
                self.telemetry["fsm"] = data["fsm"]
            self.telemetry["source"] = source
            self.telemetry["updated_at"] = self.last_telemetry_time

    def update_rf_metrics(self, rssi: float, snr: float, tx_count: int, rx_count: int, link_alive: bool, backend: str):
        with self._lock:
            self.rf_metrics["rssi_dbm"] = rssi
            self.rf_metrics["snr_db"] = snr
            self.rf_metrics["tx_count"] = tx_count
            self.rf_metrics["rx_count"] = rx_count
            self.rf_metrics["link_alive"] = link_alive
            self.rf_metrics["backend"] = backend

    def update_ip_metrics(self, connected: bool, endpoint: str, latency_ms: float = 0.0):
        with self._lock:
            self.ip_metrics["connected"] = connected
            self.ip_metrics["endpoint"] = endpoint
            self.ip_metrics["latency_ms"] = latency_ms
            if connected:
                self.ip_metrics["last_rx_time"] = time.time()

    def record_command(self, cmd: str, source: str):
        with self._lock:
            self.commander_metrics["last_command_time"] = time.time()
            self.commander_metrics["last_command"] = cmd
            self.commander_metrics["last_source"] = source

    def set_connected_commanders(self, count: int):
        with self._lock:
            self.commander_metrics["connected_clients"] = count

    def set_active_transport(self, transport: str):
        with self._lock:
            self.active_transport = transport

    def get_snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "timestamp": time.time(),
                "active_transport": self.active_transport,
                "transport_mode": self.transport_mode,
                "telemetry": dict(self.telemetry),
                "rf_metrics": dict(self.rf_metrics),
                "ip_metrics": dict(self.ip_metrics),
                "commander_metrics": dict(self.commander_metrics),
            }


state_store = GroundStationStateStore()
