"""
M.A.R. Ground Station — HTTP Web Server & REST API
Serves the embedded field Cockpit Web UI and REST endpoints on port 8000 using aiohttp.
"""

import os
import json
from aiohttp import web
from ..core.state_store import state_store
from ..core.watchdog import CommanderWatchdog
from ..transport.dual_transport_router import DualTransportRouter
from ..config import config
from .camera import camera_snapshot, close_camera_session
from .operator_auth import operator_provisioned, operator_tls, require_operator, valid_operator


class GroundStationWebServer:
    def __init__(
        self,
        router: DualTransportRouter,
        watchdog: CommanderWatchdog,
        host: str = config.HOST,
        port: int = config.HTTP_PORT,
    ):
        self.router = router
        self.watchdog = watchdog
        self.host = host
        self.port = port
        self.tls = operator_tls()
        self.app = web.Application(middlewares=[require_operator])
        self._runner = None
        self._site = None
        self._setup_routes()

    def _setup_routes(self):
        # API endpoints for Mobile App and Dashboard
        self.app.router.add_get("/", self._handle_root)
        self.app.router.add_get("/health", self._handle_root)
        self.app.router.add_get("/api/status", self._handle_status)
        self.app.router.add_get("/api/telemetry", self._handle_telemetry)
        self.app.router.add_get("/api/camera/{side}", camera_snapshot)
        self.app.router.add_post("/api/operator/session", self._handle_operator_session)
        self.app.router.add_post("/api/command", self._handle_command)
        self.app.router.add_post("/api/estop", self._handle_estop)
        self.app.router.add_post("/api/transport", self._handle_transport)

    async def _handle_operator_session(self, request):
        return web.json_response({"authenticated": True}, headers={"Cache-Control": "no-store"})

    async def _handle_root(self, request):
        snapshot = state_store.get_snapshot()
        return web.json_response({
            "service": "mar-ground-station",
            "version": "1.0.0",
            "status": "healthy",
            "active_transport": snapshot["active_transport"],
            "operator_ready": bool(self.tls and operator_provisioned()),
            "endpoints": {
                "ws": f"{'wss' if self.tls else 'ws'}://{request.host.split(':')[0]}:{config.WS_PORT}",
                "status": "/api/status",
                "telemetry": "/api/telemetry",
                "command": "/api/command",
                "estop": "/api/estop",
            }
        })

    async def _handle_status(self, request):
        return web.json_response(state_store.get_snapshot())

    async def _handle_telemetry(self, request):
        return web.json_response(state_store.telemetry)

    async def _handle_command(self, request):
        try:
            data = await request.json()
            cmd = str(data.get("cmd", "")).upper()
            param = str(data.get("param", ""))
            self.watchdog.update_motion_state(cmd)
            ok = await self.router.dispatch_command(cmd, param, source="REST_API")
            return web.json_response({"success": ok, "cmd": cmd, "param": param})
        except Exception as e:
            return web.json_response({"success": False, "error": str(e)}, status=400)

    async def _handle_estop(self, request):
        self.watchdog.update_motion_state("STOP")
        ok = await self.router.dispatch_command("ESTOP", source="REST_ESTOP")
        return web.json_response({"success": ok, "action": "ESTOP_TRIGGERED"})

    async def _handle_transport(self, request):
        try:
            data = await request.json()
            mode = str(data.get("mode", "AUTO")).upper()
            if mode in ("AUTO", "FORCE_IP", "FORCE_LORA"):
                state_store.transport_mode = mode
                active = self.router._update_active_transport()
                return web.json_response({"success": True, "mode": mode, "active_transport": active})
            return web.json_response({"success": False, "error": "Invalid mode"}, status=400)
        except Exception as e:
            return web.json_response({"success": False, "error": str(e)}, status=400)

    async def start(self):
        self._runner = web.AppRunner(self.app)
        await self._runner.setup()
        self._site = web.TCPSite(self._runner, self.host, self.port, ssl_context=self.tls)
        await self._site.start()
        print(f"✓ [WEB SERVER] Web UI & REST API attivi su http://{self.host}:{self.port}")

    async def stop(self):
        await close_camera_session()
        if self._runner:
            await self._runner.cleanup()
