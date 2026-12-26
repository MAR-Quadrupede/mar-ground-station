"""
M.A.R. Ground Station — IP Transport Client
Connects to the Rover's mar-gateway over high-speed IP (Ethernet / Wi-Fi / Tailscale) via WebSocket.
"""

import asyncio
import json
import math
import time
from typing import Callable, Optional, Dict, Any
from ..core.state_store import state_store
from ..config import config

try:
    import websockets
except ImportError:
    websockets = None


class IpLinkClient:
    def __init__(
        self,
        rover_host: str = config.ROVER_IP_HOST,
        rover_port: int = config.ROVER_IP_WS_PORT,
        on_telemetry_received: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_connection_change: Optional[Callable[[bool], None]] = None,
    ):
        self.rover_host = rover_host
        self.rover_port = rover_port
        self.on_telemetry_received = on_telemetry_received
        self.on_connection_change = on_connection_change

        self.ws_uri = f"ws://{self.rover_host}:{self.rover_port}/"
        self._running = False
        self._ws = None
        self._task: Optional[asyncio.Task] = None
        self.is_connected = False
        self.last_rx_time = 0.0

    async def start(self):
        if not config.ROVER_IP_ENABLED:
            print("ℹ️ [IP CLIENT] Link IP verso il Rover disabilitato da configurazione.")
            return

        self._running = True
        self._task = asyncio.create_task(self._maintain_connection())

    async def _maintain_connection(self):
        while self._running:
            try:
                if websockets is None:
                    print("⚠️ [IP CLIENT] Modulo websockets non presente.")
                    await asyncio.sleep(5.0)
                    continue

                # Probe connection
                start_conn = time.time()
                async with websockets.connect(self.ws_uri, open_timeout=2.0, close_timeout=2.0) as ws:
                    self._ws = ws
                    self.is_connected = True
                    latency = (time.time() - start_conn) * 1000.0
                    state_store.update_ip_metrics(connected=True, endpoint=self.ws_uri, latency_ms=latency)
                    print(f"✓ [IP CLIENT] Connesso al Rover via IP ({self.ws_uri}) - Latenza: {latency:.1f}ms")
                    if self.on_connection_change:
                        self.on_connection_change(True)

                    while self._running:
                        msg = await ws.recv()
                        self.last_rx_time = time.time()
                        self._process_rover_message(msg)

            except Exception:
                if self.is_connected:
                    print(f"⚠️ [IP CLIENT] Connessione IP al Rover persa ({self.ws_uri}).")
                    self.is_connected = False
                    self._ws = None
                    state_store.update_ip_metrics(connected=False, endpoint=self.ws_uri)
                    if self.on_connection_change:
                        self.on_connection_change(False)

            await asyncio.sleep(config.ROVER_IP_PROBE_INTERVAL_S)

    @staticmethod
    def _finite_float(val: Any) -> Optional[float]:
        if val is None or isinstance(val, bool):
            return None
        try:
            f = float(val)
        except (TypeError, ValueError):
            return None
        return f if math.isfinite(f) else None

    def _process_rover_message(self, raw_msg: str):
        try:
            data = json.loads(raw_msg)
            topic = data.get("topic", "")
            # Gateway wraps MQTT as {topic, payload, ts}; accept legacy "data" too
            payload = data.get("payload")
            if payload is None:
                payload = data.get("data", {})
            if not isinstance(payload, dict):
                payload = {}

            telemetry_update: Dict[str, Any] = {}

            if topic == "mar/fsm/state":
                telemetry_update["fsm"] = {
                    "state": payload.get("state", "UNKNOWN"),
                    "reason": payload.get("reason", "IP_FSM"),
                }
                front_m = self._finite_float(payload.get("lidar_front_m"))
                if front_m is not None and 0.0 < front_m < 90.0:
                    telemetry_update["lidar"] = {
                        "front_distance_m": round(front_m, 3),
                        "front_distance_cm": int(round(front_m * 100.0)),
                    }
            elif topic in ("mar/imu/telemetry", "mar/imu/data"):
                roll = self._finite_float(payload.get("roll"))
                pitch = self._finite_float(payload.get("pitch"))
                if roll is not None and pitch is not None:
                    telemetry_update["imu"] = {"roll": roll, "pitch": pitch}
            elif topic in ("mar/lidar/scan", "mar/lidar/alert", "mar/lidar/telemetry"):
                front_m = self._finite_float(payload.get("front_distance_m"))
                if front_m is not None and 0.0 < front_m < 90.0:
                    telemetry_update["lidar"] = {
                        "front_distance_m": round(front_m, 3),
                        "front_distance_cm": int(round(front_m * 100.0)),
                        "sector_mins": payload.get("sector_mins", {}),
                    }
            elif topic == "mar/hardware/status":
                batt_v = self._finite_float(payload.get("battery_voltage"))
                if batt_v is not None and batt_v > 0.0:
                    telemetry_update["battery"] = {"voltage": batt_v}
            elif topic in ("mar/hardware/telemetry", "mar/ultrasonic/range"):
                batt_v = None
                for key in ("batt", "batt_v", "battery_v", "battery_voltage", "voltage"):
                    batt_v = self._finite_float(payload.get(key))
                    if batt_v is not None and batt_v > 0.0:
                        telemetry_update["battery"] = {"voltage": batt_v}
                        break
                simulated = bool(payload.get("simulated", False)) or str(payload.get("source", "")).upper().startswith("SIM")
                if not simulated:
                    for key in ("us_cm", "ultrasonic_cm", "ultrasonic", "us"):
                        us_cm = self._finite_float(payload.get(key))
                        if us_cm is not None and us_cm > 0.0:
                            telemetry_update["ultrasonic"] = {
                                "distance_cm": 0 if us_cm >= 390.0 else int(round(us_cm))
                            }
                            break

            if telemetry_update:
                state_store.update_telemetry(telemetry_update, source="IP")
                if self.on_telemetry_received:
                    # Preserve MQTT envelope so commanders (dashboard) can consume topic/payload
                    self.on_telemetry_received({
                        **telemetry_update,
                        "_envelope": {
                            "topic": topic,
                            "payload": payload,
                            "ts": data.get("ts", time.time()),
                        },
                    })
            elif topic.startswith("mar/") and self.on_telemetry_received:
                self.on_telemetry_received({
                    "_envelope": {
                        "topic": topic,
                        "payload": payload,
                        "ts": data.get("ts", time.time()),
                    },
                })

        except Exception:
            pass

    async def send_command(self, cmd_dict: Dict[str, Any]) -> bool:
        """Sends JSON command to the Rover via IP WebSocket."""
        if not self.is_connected or not self._ws:
            return False

        try:
            await self._ws.send(json.dumps(cmd_dict))
            return True
        except Exception as e:
            print(f"⚠️ [IP CLIENT] Invio comando fallito su IP: {e}")
            return False

    async def stop(self):
        self._running = False
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
        if self._task:
            self._task.cancel()
