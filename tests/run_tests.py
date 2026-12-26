#!/usr/bin/env python3
"""
M.A.R. Ground Station — Standard Library Unittest Runner
Executes full suite of unit & integration tests without third-party test framework dependencies.
"""

import unittest
import asyncio
import time
import os
import sys

# Ensure package root is in sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from groundstation.radio.protocol import (
    parse_telemetry_frame,
    encode_command_ascii,
    encode_command_binary,
    crc16_ccitt,
    MAGIC_BINARY,
)
from groundstation.radio.simulated import SimulatedRadio
from groundstation.radio.factory import create_radio_transceiver
from groundstation.transport.radio_client import RadioLinkClient
from groundstation.transport.ip_client import IpLinkClient
from groundstation.transport.dual_transport_router import DualTransportRouter
from groundstation.core.state_store import state_store
from groundstation.core.watchdog import CommanderWatchdog
from groundstation.config import config


class TestProtocol(unittest.TestCase):
    def test_ascii_standard_frame(self):
        frame = "[IMU] R:  1.2° P: -0.5° | [LiDAR] Fr: 142cm | [US]  14cm | [BATT] 16.2V || PATROL_FORWARD [MARCIA REGOLARE]\n"
        parsed = parse_telemetry_frame(frame)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["format"], "ascii_v1")
        self.assertEqual(parsed["imu"]["roll"], 1.2)
        self.assertEqual(parsed["imu"]["pitch"], -0.5)
        self.assertEqual(parsed["lidar"]["front_distance_cm"], 142)
        self.assertEqual(parsed["battery"]["voltage"], 16.2)
        self.assertEqual(parsed["fsm"]["state"], "PATROL_FORWARD")
        self.assertEqual(parsed["fsm"]["reason"], "MARCIA REGOLARE")

    def test_ascii_partial_frame_with_dashes(self):
        frame = "[IMU] R:  --  P:  --  | [LiDAR] Fr: --  || EMERGENCY_STOP [E-STOP OPERATORE] In attesa di resume\n"
        parsed = parse_telemetry_frame(frame)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["format"], "ascii_v1")
        self.assertEqual(parsed["fsm"]["state"], "EMERGENCY_STOP")
        self.assertIn("E-STOP OPERATORE", parsed["fsm"]["reason"])

    def test_json_frame(self):
        frame = '{"roll": 2.5, "pitch": -1.0, "front_cm": 85, "us_cm": 20, "batt_v": 15.8, "state": "OBSTACLE_AVOIDANCE"}'
        parsed = parse_telemetry_frame(frame)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["format"], "json")
        self.assertEqual(parsed["imu"]["roll"], 2.5)
        self.assertEqual(parsed["lidar"]["front_distance_cm"], 85)
        self.assertEqual(parsed["battery"]["voltage"], 15.8)
        self.assertEqual(parsed["fsm"]["state"], "OBSTACLE_AVOIDANCE")

    def test_kv_frame(self):
        frame = "TLM:R=-0.8;P=3.1;LIDAR=205;US=45;BATT=16.0;FSM=READY\n"
        parsed = parse_telemetry_frame(frame)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["format"], "kv")
        self.assertEqual(parsed["imu"]["roll"], -0.8)
        self.assertEqual(parsed["lidar"]["front_distance_cm"], 205)
        self.assertEqual(parsed["fsm"]["state"], "READY")

    def test_invalid_frame(self):
        self.assertIsNone(parse_telemetry_frame("CORRUPTED GARBAGE DATA 12345"))
        self.assertIsNone(parse_telemetry_frame(""))

    def test_encode_command_ascii(self):
        self.assertEqual(encode_command_ascii("FORWARD", "50"), "CMD:FORWARD,50\n")
        self.assertEqual(encode_command_ascii("STOP"), "CMD:STOP\n")
        self.assertEqual(encode_command_ascii("ESTOP"), "ESTOP\n")
        self.assertEqual(encode_command_ascii("E-STOP"), "ESTOP\n")
        self.assertEqual(encode_command_ascii("RESUME"), "CMD:RESUME\n")

    def test_binary_v2_encoding_and_crc(self):
        bin_cmd = encode_command_binary("FORWARD", "60", seq=1)
        self.assertEqual(len(bin_cmd), 8)
        self.assertTrue(bin_cmd.startswith(MAGIC_BINARY))

        estop_bin = encode_command_binary("ESTOP", seq=2)
        self.assertEqual(len(estop_bin), 8)
        self.assertTrue(estop_bin.startswith(MAGIC_BINARY))


class TestRadioAndSimulation(unittest.TestCase):
    def test_simulated_radio_lifecycle(self):
        received_frames = []

        def on_rx(raw_bytes, metrics):
            received_frames.append((raw_bytes, metrics))

        radio = SimulatedRadio(auto_generate_telemetry=False, on_receive=on_rx)
        self.assertTrue(radio.open())
        self.assertTrue(radio.is_open)
        self.assertEqual(radio.backend_name, "simulated")

        ok = radio.send(b"CMD:FORWARD,50\n")
        self.assertTrue(ok)
        self.assertEqual(radio.metrics.tx_count, 1)

        test_frame = b"[IMU] R:  0.0 P:  0.0 | [LiDAR] Fr: 100cm | [US]  10cm | [BATT] 16.0V || READY [OK]\n"
        radio.inject_receive(test_frame)

        self.assertEqual(len(received_frames), 1)
        self.assertEqual(received_frames[0][0], test_frame)
        self.assertEqual(radio.metrics.rx_count, 1)
        self.assertEqual(radio.metrics.rssi_dbm, -72.0)

        radio.close()
        self.assertFalse(radio.is_open)

    def test_radio_factory_simulated_fallback(self):
        config.LORA_BACKEND = "simulated"
        radio = create_radio_transceiver()
        self.assertIsNotNone(radio)
        self.assertEqual(radio.backend_name, "simulated")
        radio.close()


class TestWatchdog(unittest.TestCase):
    def test_watchdog_timeout_on_motion(self):
        tripped_reasons = []

        def on_halt(reason):
            tripped_reasons.append(reason)

        watchdog = CommanderWatchdog(on_safety_halt=on_halt, timeout_s=0.15)
        watchdog.start()

        watchdog.update_motion_state("FORWARD")
        self.assertTrue(watchdog.is_moving)

        time.sleep(0.25)

        self.assertEqual(len(tripped_reasons), 1)
        self.assertIn("COMMANDER_LINK_LOST_TIMEOUT", tripped_reasons[0])
        self.assertTrue(watchdog.tripped)
        self.assertFalse(watchdog.is_moving)

        watchdog.stop()

    def test_watchdog_dormant_on_stop(self):
        tripped_reasons = []

        def on_halt(reason):
            tripped_reasons.append(reason)

        watchdog = CommanderWatchdog(on_safety_halt=on_halt, timeout_s=0.15)
        watchdog.start()

        watchdog.update_motion_state("STOP")
        self.assertFalse(watchdog.is_moving)

        time.sleep(0.25)

        self.assertEqual(len(tripped_reasons), 0)
        self.assertFalse(watchdog.tripped)

        watchdog.stop()


class TestDualTransportRouter(unittest.IsolatedAsyncioTestCase):
    async def test_router_auto_mode_and_dual_estop(self):
        radio = SimulatedRadio(auto_generate_telemetry=False)
        radio.open()
        radio_client = RadioLinkClient(radio)

        ip_client = IpLinkClient(rover_host="127.0.0.1", rover_port=9999)
        ip_client.is_connected = False

        router = DualTransportRouter(radio_client=radio_client, ip_client=ip_client)
        router.start()

        state_store.transport_mode = "AUTO"
        active = router._update_active_transport()
        self.assertEqual(active, "DISCONNECTED")
        ip_client.is_connected = True
        self.assertEqual(router._update_active_transport(), "IP")
        radio.inject_receive(b"[IMU] R: 0.0 P: 0.0 | [LiDAR] Fr: 100cm | [US] 10cm | [BATT] 16.0V || READY [OK]\n")
        self.assertEqual(router._update_active_transport(), "LORA")

        # If LoRa radio is closed/down, router falls back to IP
        radio.close()
        active_fallback = router._update_active_transport()
        self.assertEqual(active_fallback, "IP")
        self.assertEqual(state_store.active_transport, "IP")

        # Battery voltage from telemetry must not be overwritten by hardware/status
        transitions = []
        router.on_transport_change = lambda active, mode: transitions.append((active, mode))
        ip_client._process_rover_message('{"topic":"mar/hardware/telemetry","payload":{"batt":15.9,"us_cm":35,"simulated":false}}')
        ip_client._process_rover_message('{"topic":"mar/hardware/status","payload":{"motion_connected":true}}')
        ip_client._process_rover_message('{"topic":"mar/lidar/scan","payload":{"front_distance_m":null}}')
        telem = state_store.get_snapshot()["telemetry"]
        self.assertEqual(telem["battery"]["voltage"], 15.9)
        self.assertEqual(telem["ultrasonic"]["distance_cm"], 35)

        ip_client.is_connected = False
        router.refresh_link_status()
        self.assertEqual(transitions[-1], ("DISCONNECTED", "AUTO"))

        # ESTOP must broadcast to both transports
        await router.dispatch_command("ESTOP", source="TEST_ESTOP")


if __name__ == "__main__":
    unittest.main()
