"""
Integration tests for REST API endpoints and state store.
"""

import pytest
import pytest_asyncio
from aiohttp.test_utils import TestClient, TestServer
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
async def test_api_command_and_estop(cli):
    resp_cmd = await cli.post("/api/command", json={"cmd": "FORWARD", "param": "50"})
    assert resp_cmd.status == 200
    res_json = await resp_cmd.json()
    assert res_json["success"] is True

    resp_estop = await cli.post("/api/estop")
    assert resp_estop.status == 200
    estop_json = await resp_estop.json()
    assert estop_json["action"] == "ESTOP_TRIGGERED"
