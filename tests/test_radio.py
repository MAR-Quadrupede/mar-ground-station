"""
Unit tests for Radio Drivers and Simulation Transceiver.
"""

import time
import pytest
from groundstation.radio.simulated import SimulatedRadio
from groundstation.radio.factory import create_radio_transceiver
from groundstation.config import config


def test_simulated_radio_lifecycle():
    received_frames = []

    def on_rx(raw_bytes, metrics):
        received_frames.append((raw_bytes, metrics))

    radio = SimulatedRadio(auto_generate_telemetry=False, on_receive=on_rx)
    assert radio.open() is True
    assert radio.is_open is True
    assert radio.backend_name == "simulated"

    # Send command
    ok = radio.send(b"CMD:FORWARD,50\n")
    assert ok is True
    assert radio.metrics.tx_count == 1

    # Inject frame
    test_frame = b"[IMU] R:  0.0 P:  0.0 | [LiDAR] Fr: 100cm | [US]  10cm | [BATT] 16.0V || READY [OK]\n"
    radio.inject_receive(test_frame)

    assert len(received_frames) == 1
    assert received_frames[0][0] == test_frame
    assert radio.metrics.rx_count == 1
    assert radio.metrics.rssi_dbm == -72.0

    radio.close()
    assert radio.is_open is False


def test_radio_factory_simulated_fallback():
    config.LORA_BACKEND = "simulated"
    radio = create_radio_transceiver()
    assert radio is not None
    assert radio.backend_name == "simulated"
    radio.close()
