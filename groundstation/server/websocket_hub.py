"""
M.A.R. Ground Station — Commander WebSocket Hub
Serves connected commanders (mar-dashboard, mar-mobile, browser) on port 8765 with zero latency.
"""

import asyncio
import json
import time
from typing import Set, Dict, Any, Optional
from ..core.state_store import state_store
from ..core.watchdog import CommanderWatchdog
from ..transport.dual_transport_router import DualTransportRouter
from ..config import config
from .operator_auth import operator_tls, valid_operator

try:
    import websockets
except ImportError:
    websockets = None


class CommanderWebSocketHub:
    def __init__(
        self,
        router: DualTransportRouter,
        watchdog: CommanderWatchdog,
        host: str = config.HOST,
        port: int = config.WS_PORT,
    ):
        self.router = router
        self.watchdog = watchdog
        self.host = host
        self.port = port
        self.clients: Set = set()
        self._server = None
        self._running = False
        self.tls = operator_tls()
        self._last_cmd: str = ""
        self._last_cmd_time: float = 0.0

    async def start(self):
        if websockets is None:
            print("❌ [WS HUB] websockets non installato.")
            return

        self._running = True
        self._server = await websockets.serve(
            self._handle_client,
            self.host,
            self.port,
            ping_interval=10,
            ping_timeout=5,
            ssl=self.tls,
        )
        print(f"✓ [WS HUB] In ascolto per Comandanti (Dashboard/Mobile/Web) su ws://{self.host}:{self.port}")

    async def _handle_client(self, websocket):
        try:
            if not self.tls:
                raise ValueError("TLS required")
            raw = await asyncio.wait_for(websocket.recv(), timeout=4)
            message = json.loads(raw)
            if message.get("type") != "AUTH" or not valid_operator(message.get("authorization")):
                raise ValueError("Unauthorized")
        except Exception:
            await websocket.close(code=1008, reason="Operator authorization required")
            return
        self.clients.add(websocket)
        state_store.set_connected_commanders(len(self.clients))
        client_addr = websocket.remote_address
        print(f"🔌 [WS HUB] Nuovo Comandante connesso da {client_addr} (Totali: {len(self.clients)})")

        # Send immediate initial status snapshot
        try:
            snapshot = state_store.get_snapshot()
            await websocket.send(json.dumps({
                "topic": "mar/groundstation/status",
                "timestamp": time.time(),
                "payload": snapshot,
            }))
        except Exception:
            pass

        try:
            async for raw_message in websocket:
                if not valid_operator(message.get("authorization")):
                    await websocket.close(code=1008, reason="Operator authorization required")
                    break
                await self._process_commander_message(raw_message, websocket)
        except Exception:
            pass
        finally:
            self.clients.discard(websocket)
            state_store.set_connected_commanders(len(self.clients))
            print(f"🔌 [WS HUB] Comandante disconnesso da {client_addr} (Rimanenti: {len(self.clients)})")

    async def _process_commander_message(self, raw_message: str, websocket):
        self.watchdog.feed()
        now = time.time()

        try:
            data = json.loads(raw_message)
        except Exception:
            # Plain text: "CMD:FORWARD,50" / "ESTOP" / "RESUME"
            clean = raw_message.strip().upper()
            if not clean:
                return
            if clean.startswith("CMD:"):
                clean = clean[4:].strip()
            param = ""
            if "," in clean and not clean.startswith("ESTOP"):
                verb, embedded = clean.split(",", 1)
                clean = verb.strip()
                param = embedded.strip()
            self.watchdog.update_motion_state(clean)
            await self.router.dispatch_command(clean, param, source="RAW_WS")
            return

        msg_type = str(data.get("type", "")).upper()

        # 1. Heartbeat
        if msg_type in ("HEARTBEAT", "PING"):
            self.watchdog.feed(is_heartbeat_only=True)
            await websocket.send(json.dumps({"type": "PONG", "timestamp": now}))
            return

        # 2. Transport Mode Switching
        if msg_type == "SET_TRANSPORT":
            mode = str(data.get("mode", "AUTO")).upper()
            if mode in ("AUTO", "FORCE_IP", "FORCE_LORA"):
                state_store.transport_mode = mode
                active = self.router._update_active_transport()
                await self.broadcast({
                    "topic": "mar/groundstation/transport",
                    "timestamp": now,
                    "payload": {"mode": mode, "active_transport": active},
                })
            return

        # 3. Emergency Stop
        if msg_type in ("ESTOP", "E-STOP", "E_STOP"):
            reason = data.get("reason", "OPERATOR_ESTOP")
            self.watchdog.update_motion_state("STOP")
            await self.router.dispatch_command("ESTOP", source="COMMANDER_UI")
            await self.broadcast({
                "topic": "mar/safety/estop",
                "timestamp": now,
                "payload": {"reason": reason, "triggered_by": "COMMANDER"},
            })
            return

        # 3b. Explicit resume after ESTOP latch
        if msg_type in ("RESUME", "RESET"):
            reason = data.get("reason", "OPERATOR_RESUME")
            await self.router.dispatch_command("RESUME", source="COMMANDER_UI")
            await self.broadcast({
                "topic": "mar/safety/resume",
                "timestamp": now,
                "payload": {"reason": reason, "triggered_by": "COMMANDER"},
            })
            return

        # 4. Motion Command
        if msg_type == "MOTION_CMD":
            cmd_data = data.get("data", {})
            cmd = str(cmd_data.get("cmd", "")).upper()
            param = str(cmd_data.get("param", ""))
            if cmd.startswith("CMD:"):
                cmd = cmd[4:].strip()

            # Quick debounce (100ms) for identical motion commands
            if cmd == self._last_cmd and (now - self._last_cmd_time) < 0.10:
                return

            self._last_cmd = cmd
            self._last_cmd_time = now

            self.watchdog.update_motion_state(cmd)
            await self.router.dispatch_command(cmd, param, source="COMMANDER_WS")
            return

    async def broadcast(self, message: Dict[str, Any]):
        """Broadcasts a JSON packet to all connected commanders."""
        if not self.clients:
            return

        payload = json.dumps(message)
        dead_clients = set()
        for client in self.clients:
            try:
                await client.send(payload)
            except Exception:
                dead_clients.add(client)

        if dead_clients:
            self.clients.difference_update(dead_clients)
            state_store.set_connected_commanders(len(self.clients))

    async def broadcast_telemetry(self, telemetry: Dict[str, Any]):
        """Enriches and broadcasts rover telemetry towards all connected commanders."""
        snapshot = state_store.get_snapshot()
        envelope = telemetry.get("_envelope") if isinstance(telemetry, dict) else None
        if isinstance(envelope, dict) and envelope.get("topic"):
            # IP path: forward original MQTT envelope so dashboard applyPacket works
            await self.broadcast({
                "topic": envelope["topic"],
                "payload": envelope.get("payload", {}),
                "ts": envelope.get("ts", time.time()),
                "active_transport": snapshot["active_transport"],
            })
            return

        # LoRa / aggregated path
        rover = {k: v for k, v in telemetry.items() if k != "_envelope"} if isinstance(telemetry, dict) else telemetry
        msg = {
            "topic": "mar/groundstation/telemetry",
            "timestamp": time.time(),
            "payload": {
                "rover": rover,
                "active_transport": snapshot["active_transport"],
                "rf": snapshot["rf_metrics"],
                "ip": snapshot["ip_metrics"],
            },
        }
        await self.broadcast(msg)

    async def stop(self):
        self._running = False
        if self._server:
            self._server.close()
            await self._server.wait_closed()
