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

    # In AUTO mode with IP disconnected, active transport must be LORA
    state_store.transport_mode = "AUTO"
    active = router._update_active_transport()
    assert active == "LORA"
    assert state_store.active_transport == "LORA"

    # Dispatch normal motion command -> must go through radio
    ok = await router.dispatch_command("FORWARD", "50", source="TEST")
    assert ok is True
    assert radio.metrics.tx_count >= 1

    # LoRa is the primary main link: even with IP connected, active stays LORA
    ip_client.is_connected = True
    active_lora = router._update_active_transport()
    assert active_lora == "LORA"
    assert state_store.active_transport == "LORA"

    # When radio drops, router automatically falls back to IP
    radio.close()
    active_fallback = router._update_active_transport()
    assert active_fallback == "IP"
    assert state_store.active_transport == "IP"

    # Emergency Stop must succeed and broadcast to both
    await router.dispatch_command("ESTOP", source="TEST_ESTOP")
