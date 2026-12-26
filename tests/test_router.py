"""
Unit tests for Dual-Transport Arbitrator and Router.
"""

import pytest
import asyncio
from groundstation.radio.simulated import SimulatedRadio
from groundstation.transport.radio_client import RadioLinkClient
from groundstation.transport.ip_client import IpLinkClient
from groundstation.transport.dual_transport_router import DualTransportRouter
from groundstation.core.state_store import state_store


@pytest.mark.asyncio
async def test_dual_transport_router_auto_fallback():
    radio = SimulatedRadio(auto_generate_telemetry=False)
    radio.open()
    radio_client = RadioLinkClient(radio)

    # Ip client not connected to any server
    ip_client = IpLinkClient(rover_host="127.0.0.1", rover_port=9999)
    ip_client.is_connected = False

    router = DualTransportRouter(radio_client=radio_client, ip_client=ip_client)
    router.start()

    state_store.transport_mode = "AUTO"
    assert router._update_active_transport() == "DISCONNECTED"
    received = []
    router.on_telemetry_broadcast = received.append
    ip_client.is_connected = True
    message = '{"topic":"mar/imu/telemetry","payload":{"roll":-72,"pitch":43}}'
    ip_client._process_rover_message(message)
    assert state_store.active_transport == "IP"
    assert received[-1]["imu"] == {"roll": -72, "pitch": 43}
    ip_client._process_rover_message('{"topic":"mar/imu/raw","payload":{"ax":1}}')
    assert state_store.get_snapshot()["telemetry"]["imu"] == {"roll": -72, "pitch": 43}

    radio.inject_receive(b"[IMU] R: 0.0 P: 0.0 | [LiDAR] Fr: 100cm | [US] 10cm | [BATT] 16.0V || READY [OK]\n")
    assert state_store.active_transport == "LORA"
    radio_client._last_telem_mono -= 4
    router.refresh_link_status()
    assert radio.is_open and state_store.active_transport == "IP"
    assert not state_store.get_snapshot()["rf_metrics"]["link_alive"]

    # When radio drops, router automatically falls back to IP
    radio.close()
    active_fallback = router._update_active_transport()
    assert active_fallback == "IP"
    assert state_store.active_transport == "IP"

    # Battery telemetry must not be zeroed by mar/hardware/status without battery_voltage
    ip_client._process_rover_message('{"topic":"mar/hardware/telemetry","payload":{"batt":16.1,"us_cm":42,"simulated":false}}')
    ip_client._process_rover_message('{"topic":"mar/hardware/status","payload":{"motion_connected":true}}')
    ip_client._process_rover_message('{"topic":"mar/lidar/scan","payload":{"front_distance_m":null}}')
    snap = state_store.get_snapshot()["telemetry"]
    assert snap["battery"]["voltage"] == 16.1
    assert snap["ultrasonic"]["distance_cm"] == 42
    assert received[-1]["_envelope"]["topic"] == "mar/lidar/scan"

    # Emergency Stop must succeed and broadcast to both
    await router.dispatch_command("ESTOP", source="TEST_ESTOP")
