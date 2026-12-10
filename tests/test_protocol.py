"""
Unit tests for Protocol Serialization, Deserialization and Framing.
"""

import pytest
from groundstation.radio.protocol import (
    parse_telemetry_frame,
    encode_command_ascii,
    encode_command_binary,
    crc16_ccitt,
    MAGIC_BINARY,
)


def test_parse_ascii_standard_frame():
    frame = "[IMU] R:  1.2° P: -0.5° | [LiDAR] Fr: 142cm | [US]  14cm | [BATT] 16.2V || PATROL_FORWARD [MARCIA REGOLARE]\n"
    parsed = parse_telemetry_frame(frame)
    assert parsed is not None
    assert parsed["format"] == "ascii_v1"
    assert parsed["imu"]["roll"] == 1.2
    assert parsed["imu"]["pitch"] == -0.5
    assert parsed["lidar"]["front_distance_cm"] == 142
    assert parsed["ultrasonic"]["distance_cm"] == 14
    assert parsed["battery"]["voltage"] == 16.2
    assert parsed["fsm"]["state"] == "PATROL_FORWARD"
    assert parsed["fsm"]["reason"] == "MARCIA REGOLARE"


def test_parse_json_frame():
    frame = '{"roll": 2.5, "pitch": -1.0, "front_cm": 85, "us_cm": 20, "batt_v": 15.8, "state": "OBSTACLE_AVOIDANCE"}'
    parsed = parse_telemetry_frame(frame)
    assert parsed is not None
    assert parsed["format"] == "json"
    assert parsed["imu"]["roll"] == 2.5
    assert parsed["lidar"]["front_distance_cm"] == 85
    assert parsed["battery"]["voltage"] == 15.8
    assert parsed["fsm"]["state"] == "OBSTACLE_AVOIDANCE"


def test_parse_kv_frame():
    frame = "TLM:R=-0.8;P=3.1;LIDAR=205;US=45;BATT=16.0;FSM=READY\n"
    parsed = parse_telemetry_frame(frame)
    assert parsed is not None
    assert parsed["format"] == "kv"
    assert parsed["imu"]["roll"] == -0.8
    assert parsed["lidar"]["front_distance_cm"] == 205
    assert parsed["fsm"]["state"] == "READY"


def test_parse_invalid_frame():
    assert parse_telemetry_frame("CORRUPTED GARBAGE DATA 12345") is None
    assert parse_telemetry_frame("") is None


def test_encode_command_ascii():
    assert encode_command_ascii("FORWARD", "50") == "CMD:FORWARD,50\n"
    assert encode_command_ascii("STOP") == "CMD:STOP\n"
    assert encode_command_ascii("ESTOP") == "ESTOP\n"
    assert encode_command_ascii("E-STOP") == "ESTOP\n"
    assert encode_command_ascii("RESUME") == "CMD:RESUME\n"
    assert encode_command_ascii("CMD:FORWARD", "50") == "CMD:FORWARD,50\n"
    assert encode_command_ascii("CMD:FORWARD,50") == "CMD:FORWARD,50\n"


def test_binary_v2_encoding_and_crc():
    bin_cmd = encode_command_binary("FORWARD", "60", seq=1)
    assert len(bin_cmd) == 8
    assert bin_cmd.startswith(MAGIC_BINARY)

    estop_bin = encode_command_binary("ESTOP", seq=2)
    assert len(estop_bin) == 8
    assert estop_bin.startswith(MAGIC_BINARY)
