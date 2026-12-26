"""
M.A.R. Ground Station — Dual-Transport Router & Arbitrator
Manages automatic transparent fallback between high-speed IP and resilient 868 MHz LoRa radio.
"""

import asyncio
import time
from typing import Callable, Optional, Dict, Any
from .radio_client import RadioLinkClient
from .ip_client import IpLinkClient
from ..core.state_store import state_store
from ..config import config


class DualTransportRouter:
    def __init__(
        self,
        radio_client: RadioLinkClient,
        ip_client: IpLinkClient,
        on_telemetry_broadcast: Optional[Callable[[Dict[str, Any]], None]] = None,
        on_transport_change: Optional[Callable[[str, str], None]] = None,
    ):
        self.radio_client = radio_client
        self.ip_client = ip_client
        self.on_telemetry_broadcast = on_telemetry_broadcast
        self.on_transport_change = on_transport_change

        # Hook telemetry callbacks from both transports
        self.radio_client.on_telemetry_received = self._on_radio_telemetry
        self.ip_client.on_telemetry_received = self._on_ip_telemetry
        self.ip_client.on_connection_change = self._on_ip_connection_changed

        self.last_active_transport = "NONE"
        self._loop_task: Optional[asyncio.Task] = None
        self._running = False

    def start(self):
        self._running = True
        self._update_active_transport()

    def _update_active_transport(self) -> str:
        mode = state_store.transport_mode

        if mode == "FORCE_LORA":
            active = "LORA" if (self.radio_client.is_link_alive or self.radio_client.transceiver.is_open) else "DISCONNECTED"
        elif mode == "FORCE_IP":
            active = "IP" if self.ip_client.is_connected else "DISCONNECTED"
        else:
            # AUTO MODE: LoRa is the PRIMARY main link; IP is the transparent fallback
            if self.radio_client.is_link_alive:
                active = "LORA"
            elif self.ip_client.is_connected:
                active = "IP"
            else:
                active = "DISCONNECTED"

        if active != self.last_active_transport:
            print(f"🔀 [TRANSPORT ROUTER] Transizione Transport: {self.last_active_transport} ➜ {active} (Modalità: {mode})")
            self.last_active_transport = active
            state_store.set_active_transport(active)
            if self.on_transport_change:
                self.on_transport_change(active, mode)

        return active

    def refresh_link_status(self):
        self.radio_client.refresh_metrics()
        self._update_active_transport()

    def _on_ip_connection_changed(self, connected: bool):
        self._update_active_transport()

    def _on_radio_telemetry(self, telemetry: Dict[str, Any]):
        self._update_active_transport()
        # LoRa is the main link: broadcast immediately
        if self.last_active_transport == "LORA":
            if self.on_telemetry_broadcast:
                self.on_telemetry_broadcast(telemetry)

    def _on_ip_telemetry(self, telemetry: Dict[str, Any]):
        self._update_active_transport()
        # Fallback to IP telemetry only if LoRa is not currently active
        if self.last_active_transport == "IP":
            if self.on_telemetry_broadcast:
                self.on_telemetry_broadcast(telemetry)

    async def dispatch_command(self, cmd: str, param: str = "", source: str = "COMMANDER") -> bool:
        """
        Routes motion directives to the rover.
        Uses active transport for normal operations, but broadcasts ESTOP/RESUME to ALL transports.
        """
        clean_cmd = cmd.strip().upper()
        if clean_cmd.startswith("CMD:"):
            clean_cmd = clean_cmd[4:].strip()
        if not param and "," in clean_cmd:
            verb, embedded = clean_cmd.split(",", 1)
            clean_cmd = verb.strip()
            param = embedded.strip()
        state_store.record_command(clean_cmd, source)

        # 1. EMERGENCY STOP: Dual-Broadcast to BOTH IP and LoRa simultaneously!
        if clean_cmd in ("ESTOP", "E-STOP", "E_STOP", "STOP_EMERGENCY"):
            print(f"🚨 [ROUTER] DUAL-BROADCAST ESTOP DA {source}! Invio simultaneo su IP e LoRa.")
            ip_coro = self.ip_client.send_command({
                "type": "ESTOP",
                "reason": f"GROUND_STATION_{source}",
                "timestamp": time.time(),
            })
            # Fire radio ESTOP immediately (burst 3x) in non-blocking executor
            loop = asyncio.get_event_loop()
            radio_future = loop.run_in_executor(None, self.radio_client.send_estop)

            ok_ip = await ip_coro
            ok_radio = await radio_future
            return ok_ip or ok_radio

        # 1b. RESUME: clear FSM latch on both transports
        if clean_cmd in ("RESUME", "RESET"):
            print(f"✅ [ROUTER] DUAL-BROADCAST RESUME DA {source}")
            ip_coro = self.ip_client.send_command({
                "type": "RESUME",
                "reason": f"GROUND_STATION_{source}",
                "timestamp": time.time(),
            })
            loop = asyncio.get_event_loop()
            radio_future = loop.run_in_executor(
                None, self.radio_client.send_motion_command, "RESUME", ""
            )
            ok_ip = await ip_coro
            ok_radio = await radio_future
            return ok_ip or ok_radio

        # 2. NORMAL MOTION COMMANDS: Route to active transport
        active = self._update_active_transport()

        if active == "IP":
            # Send JSON over WebSocket
            payload = {
                "type": "MOTION_CMD",
                "data": {
                    "cmd": clean_cmd,
                    "param": str(param),
                    "reason": f"GROUND_STATION_{source}",
                },
                "timestamp": time.time(),
            }
            return await self.ip_client.send_command(payload)

        elif active == "LORA" or (
            state_store.transport_mode == "AUTO" and clean_cmd == "STOP"
            and self.radio_client.transceiver.is_open
        ):
            # Preserve a best-effort STOP in AUTO when neither link is confirmed.
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(None, self.radio_client.send_motion_command, clean_cmd, param)

        else:
            print(f"⚠️ [ROUTER] Nessun link disponibile per inoltrare comando {clean_cmd}")
            return False
