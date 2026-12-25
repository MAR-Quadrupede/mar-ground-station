"""
Integration tests for REST API endpoints and state store.
"""

import pytest
import pytest_asyncio
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request
from groundstation.server.operator_auth import require_operator
from groundstation.server.websocket_hub import CommanderWebSocketHub
from unittest.mock import AsyncMock, Mock
from groundstation.server.web_server import GroundStationWebServer
from groundstation.core.state_store import state_store
from groundstation.core.watchdog import CommanderWatchdog
from groundstation.transport.dual_transport_router import DualTransportRouter
from groundstation.transport.radio_client import RadioLinkClient
from groundstation.transport.ip_client import IpLinkClient
from groundstation.radio.simulated import SimulatedRadio


@pytest_asyncio.fixture
async def cli():
    radio = SimulatedRadio(auto_generate_telemetry=False)
    radio.open()
    radio_client = RadioLinkClient(radio)
    radio.inject_receive(b"[IMU] R: 0.0 P: 0.0 | [LiDAR] Fr: 100cm | [US] 10cm | [BATT] 16.0V || READY [OK]\n")
    ip_client = IpLinkClient(rover_host="127.0.0.1", rover_port=9999)
    router = DualTransportRouter(radio_client=radio_client, ip_client=ip_client)
    watchdog = CommanderWatchdog(timeout_s=1.0)

    server = GroundStationWebServer(router=router, watchdog=watchdog, port=8888)
    async with TestClient(TestServer(server.app)) as client:
        yield client


@pytest.mark.asyncio
async def test_api_status_endpoint(cli):
    resp = await cli.get("/api/status")
    assert resp.status == 200
    data = await resp.json()
    assert "active_transport" in data
    assert "telemetry" in data
    assert "rf_metrics" in data


@pytest.mark.asyncio
async def test_api_telemetry_endpoint(cli):
    state_store.update_telemetry({
        "battery": {"voltage": 16.2},
        "fsm": {"state": "READY"}
    }, source="TEST")

    resp = await cli.get("/api/telemetry")
    assert resp.status == 200
    data = await resp.json()
    assert data["battery"]["voltage"] == 16.2
    assert data["fsm"]["state"] == "READY"


@pytest.mark.asyncio
async def test_operator_endpoints_reject_cleartext(cli, monkeypatch):
    key = "a" * 43
    monkeypatch.setenv("GS_OPERATOR_KEY", key)
    for path in ("operator/session", "command", "estop", "transport"):
        response = await cli.post(f"/api/{path}", headers={"Authorization": f"Bearer {key}"})
        assert response.status == 503
    assert (await cli.get("/health")).status == 200
    assert (await cli.get("/api/camera/left")).status == 503


@pytest.mark.asyncio
async def test_camera_only_allows_stereo_sides(monkeypatch):
    from groundstation.server import camera

    camera_upstream = AsyncMock(return_value=web.Response(body=b'jpeg', content_type='image/jpeg'))
    monkeypatch.setattr(camera, 'read_camera', camera_upstream)
    request = Mock(match_info={'side': 'other'})
    with pytest.raises(web.HTTPNotFound):
        await camera.camera_snapshot(request)
    camera_upstream.assert_not_called()
    request.match_info = {'side': 'right'}
    assert (await camera.camera_snapshot(request)).content_type == 'image/jpeg'
    camera_upstream.assert_awaited_once_with('right')


@pytest.mark.asyncio
async def test_operator_requires_valid_key_over_tls(monkeypatch):
    key = "b" * 43
    monkeypatch.setenv("GS_OPERATOR_KEY", key)

    async def accept(_):
        return web.Response(status=204)

    for value in (None, "Bearer invalid", f"Bearer {key}"):
        request = make_mocked_request("POST", "/api/operator/session",
                                      headers={"Authorization": value} if value else {}, sslcontext=True)
        if value == f"Bearer {key}":
            assert (await require_operator(request, accept)).status == 204
        else:
            with pytest.raises(web.HTTPUnauthorized):
                await require_operator(request, accept)


@pytest.mark.asyncio
async def test_ws_auth_precedes_watchdog_and_commands(monkeypatch):
    monkeypatch.setenv("GS_OPERATOR_KEY", "b" * 43)
    watchdog = Mock()
    hub = CommanderWebSocketHub(router=Mock(), watchdog=watchdog)
    hub.tls = object()
    client = Mock()
    client.recv = AsyncMock(return_value='{"type":"HEARTBEAT"}')
    client.close = AsyncMock()
    await hub._handle_client(client)
    client.close.assert_awaited_once_with(code=1008, reason="Operator authorization required")
    watchdog.feed.assert_not_called()
    assert not hub.clients


@pytest.mark.asyncio
async def test_ws_valid_operator_receives_status(monkeypatch):
    monkeypatch.setenv("GS_OPERATOR_KEY", "b" * 43)
    hub = CommanderWebSocketHub(router=Mock(), watchdog=Mock())
    hub.tls = object()
    client = AsyncMock()
    client.recv.return_value = '{"type":"AUTH","authorization":"Bearer ' + "b" * 43 + '"}'
    client.__aiter__.return_value = []
    await hub._handle_client(client)
    client.close.assert_not_awaited()
    assert "mar/groundstation/status" in client.send.await_args.args[0]
    assert not hub.clients
