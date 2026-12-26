"""
M.A.R. Ground Station — Main Application & Process Supervisor
Coordinates Radio, IP Link, Router, Watchdog, WebSocket Hub, and Web Server.
"""

import asyncio
import signal
import sys
import os

from .config import config
from .radio.factory import create_radio_transceiver
from .transport.radio_client import RadioLinkClient
from .transport.ip_client import IpLinkClient
from .transport.dual_transport_router import DualTransportRouter
from .core.watchdog import CommanderWatchdog
from .server.websocket_hub import CommanderWebSocketHub
from .server.web_server import GroundStationWebServer


class GroundStationApplication:
    def __init__(self):
        self.running = False
        self._loop = None
        self.radio = None
        self.radio_client = None
        self.ip_client = None
        self.router = None
        self.watchdog = None
        self.ws_hub = None
        self.web_server = None

    async def initialize(self):
        print("=" * 60)
        print("  M.A.R. — Ground Station (DietPi / LoRa 868 MHz & IP Relay)")
        print(f"  Modalità Radio: {config.LORA_BACKEND} @ {config.LORA_FREQ_MHZ:.3f} MHz")
        print(f"  Endpoint Comandanti: ws://{config.HOST}:{config.WS_PORT} & http://{config.HOST}:{config.HTTP_PORT}")
        print(f"  Target Rover IP: ws://{config.ROVER_IP_HOST}:{config.ROVER_IP_WS_PORT}/")
        print("=" * 60)

        # 1. Initialize Radio Transceiver (SX1262 UART / SPI / Simulated)
        self.radio = create_radio_transceiver()
        self.radio_client = RadioLinkClient(self.radio)

        # 2. Initialize IP Link Client
        self.ip_client = IpLinkClient(
            rover_host=config.ROVER_IP_HOST,
            rover_port=config.ROVER_IP_WS_PORT,
        )

        # 3. Initialize Dual-Transport Router
        self.router = DualTransportRouter(
            radio_client=self.radio_client,
            ip_client=self.ip_client,
            on_telemetry_broadcast=self._on_telemetry_broadcast,
            on_transport_change=self._on_transport_change,
        )

        # 4. Initialize Commander Watchdog (Dead-Man's Switch)
        self.watchdog = CommanderWatchdog(
            on_safety_halt=self._on_watchdog_safety_halt,
            timeout_s=config.COMMANDER_WATCHDOG_TIMEOUT_S,
        )

        # 5. Initialize Commander WebSocket Hub
        self.ws_hub = CommanderWebSocketHub(
            router=self.router,
            watchdog=self.watchdog,
            host=config.HOST,
            port=config.WS_PORT,
        )

        # 6. Initialize HTTP Web Server & REST API
        self.web_server = GroundStationWebServer(
            router=self.router,
            watchdog=self.watchdog,
            host=config.HOST,
            port=config.HTTP_PORT,
        )

    def _schedule_coro(self, coro):
        """Safely schedule a coroutine onto the main asyncio event loop from any thread."""
        if not self._loop or self._loop.is_closed():
            return
        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None
        if running_loop is self._loop:
            self._loop.create_task(coro)
        else:
            asyncio.run_coroutine_threadsafe(coro, self._loop)

    def _on_telemetry_broadcast(self, telemetry):
        """Called whenever new telemetry arrives from either IP or LoRa."""
        if self.ws_hub and self.running:
            self._schedule_coro(self.ws_hub.broadcast_telemetry(telemetry))

    def _on_transport_change(self, active_transport: str, mode: str):
        """Broadcast active transport transitions promptly to connected commanders."""
        if self.ws_hub and self.running:
            import time
            from .core.state_store import state_store
            self._schedule_coro(self.ws_hub.broadcast({
                "topic": "mar/groundstation/status",
                "timestamp": time.time(),
                "payload": state_store.get_snapshot(),
            }))

    def _on_watchdog_safety_halt(self, reason: str):
        """Called if commander disconnects while rover is moving."""
        if self.router and self.running:
            print(f"🛑 [SUPERVISOR] Watchdog scattato ({reason}): invio comando di ARRESTO al Rover.")
            self._schedule_coro(self.router.dispatch_command("STOP", source="WATCHDOG_SAFETY"))

    async def run(self):
        self._loop = asyncio.get_running_loop()
        self.running = True
        self.watchdog.start()
        self.router.start()
        await self.ip_client.start()
        await self.ws_hub.start()
        await self.web_server.start()

        print("\n🚀 [GROUND STATION] Sistema avviato e pienamente operativo.\n")

        # Keep running until cancelled
        while self.running:
            self.router.refresh_link_status()
            await asyncio.sleep(1.0)

    async def shutdown(self):
        print("\n🛑 [GROUND STATION] Arresto controllato del sistema in corso...")
        self.running = False
        self._loop = None
        if self.watchdog:
            self.watchdog.stop()
        if self.web_server:
            await self.web_server.stop()
        if self.ws_hub:
            await self.ws_hub.stop()
        if self.ip_client:
            await self.ip_client.stop()
        if self.radio:
            self.radio.close()
        print("✓ [GROUND STATION] Arresto completato con successo.")


def main():
    app = GroundStationApplication()
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    def _signal_handler():
        loop.create_task(app.shutdown())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler)
        except NotImplementedError:
            pass

    try:
        loop.run_until_complete(app.initialize())
        loop.run_until_complete(app.run())
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        loop.run_until_complete(app.shutdown())
        loop.close()


if __name__ == "__main__":
    main()
