"""
M.A.R. Ground Station — Protocol Serialization and Parsing
Supports:
  1. Human-readable ASCII v1 (bidirectional standard used by mar-gateway)
  2. Compact Key-Value / JSON
  3. High-Density Binary v2 (ultra-low airtime, CRC16 checked)
"""

import re
import json
import struct
from typing import Dict, Any, Optional, Tuple

MAGIC_BINARY = b"\x4D\x52"  # 'MR' (M.A.R. Robot)
MSG_TYPE_TELEMETRY = 0x01
MSG_TYPE_MOTION_CMD = 0x02
MSG_TYPE_ESTOP = 0x03
MSG_TYPE_HEARTBEAT = 0x04

# FSM State Mapping for Binary v2
FSM_STATE_TO_ID = {
    "BOOT": 0,
    "READY": 1,
    "PATROL_FORWARD": 2,
    "OBSTACLE_AVOIDANCE": 3,
    "TURNING_LEFT": 4,
    "TURNING_RIGHT": 5,
    "REVERSING": 6,
    "TERRAIN_ADAPTATION": 7,
    "SAFETY_STOP": 8,
    "EMERGENCY_STOP": 9,
    "MANUAL_TELEOP": 10,
    "LOW_BATTERY": 11,
    "UNKNOWN": 15,
}
ID_TO_FSM_STATE = {v: k for k, v in FSM_STATE_TO_ID.items()}

# Motion Verb Mapping for Binary v2
MOTION_VERB_TO_ID = {
    "STOP": 0,
    "FORWARD": 1,
    "BACKWARD": 2,
    "TURN_L": 3,
    "TURN_R": 4,
    "GAIT_TROT": 5,
    "GAIT_WALK": 6,
    "GAIT_STAND": 7,
    "GAIT_SIT": 8,
}
ID_TO_MOTION_VERB = {v: k for k, v in MOTION_VERB_TO_ID.items()}


def crc16_ccitt(data: bytes) -> int:
    """Compute standard CRC16-CCITT (polynomial 0x1021, init 0xFFFF)."""
    crc = 0xFFFF
    for byte in data:
        crc ^= (byte << 8)
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


# Precompiled Regex for ASCII telemetry frames
# Supports both full sensor frames and partial/startup frames with '--' or omitted [US]/[BATT]:
# Example 1: [IMU] R:  1.2° P: -0.5° | [LiDAR] Fr: 138cm | [US]  14cm | [BATT] 16.2V || PATROL_FORWARD [MARCIA REGOLARE]
# Example 2: [IMU] R:  --  P:  --  | [LiDAR] Fr: --  || EMERGENCY_STOP [E-STOP OPERATORE] In attesa di resume
RE_ASCII_FRAME = re.compile(
    r"\[IMU\]\s*R:\s*([+-]?\d+(?:\.\d+)?|--)\s*°?\s*P:\s*([+-]?\d+(?:\.\d+)?|--)\s*°?\s*\|\s*"
    r"\[LiDAR\]\s*Fr:\s*(\d+|--)(?:cm)?\s*"
    r"(?:\|\s*\[US\]\s*(\d+|--)(?:cm)?\s*)?"
    r"(?:\|\s*\[BATT\]\s*([\d\.]+|--)V?\s*)?"
    r"\|\|\s*(\w+)(?:\s*(.+))?"
)

# Alternative compact key-value regex
# Example: TLM:R=1.2;P=-0.5;LIDAR=138;US=14;BATT=16.2;FSM=PATROL_FORWARD
RE_KV_FRAME = re.compile(r"TLM:(.*)")


def parse_telemetry_frame(raw_data: bytes | str) -> Optional[Dict[str, Any]]:
    """
    Parse a raw received frame (binary or text) into a structured dictionary.
    Returns None if the frame is malformed or not a telemetry frame.
    """
    if isinstance(raw_data, bytes):
        # 1. Check for Binary v2 frame
        if raw_data.startswith(MAGIC_BINARY) and len(raw_data) >= 16:
            return _parse_binary_telemetry(raw_data)
        try:
            text = raw_data.decode("utf-8", errors="ignore").strip()
        except Exception:
            return None
    else:
        text = raw_data.strip()

    if not text:
        return None

    # 2. Try JSON format
    if text.startswith("{") and text.endswith("}"):
        try:
            parsed = json.loads(text)
            return {
                "format": "json",
                "imu": {
                    "roll": float(parsed.get("roll", 0.0)),
                    "pitch": float(parsed.get("pitch", 0.0)),
                },
                "lidar": {
                    "front_distance_cm": int(parsed.get("front_cm", parsed.get("front_distance_cm", 0))),
                    "front_distance_m": round(float(parsed.get("front_cm", 0)) / 100.0, 2),
                },
                "ultrasonic": {
                    "distance_cm": int(parsed.get("us_cm", parsed.get("distance_cm", 0))),
                },
                "battery": {
                    "voltage": float(parsed.get("batt_v", parsed.get("voltage", 0.0))),
                },
                "fsm": {
                    "state": str(parsed.get("state", parsed.get("fsm_state", "UNKNOWN"))),
                    "reason": str(parsed.get("reason", "TELEMETRY")),
                },
                "raw": text,
            }
        except Exception:
            pass

    # 3. Try Standard Human-Readable ASCII frame
    match = RE_ASCII_FRAME.search(text)
    if match:
        def _opt_float(val: Optional[str], default: float = 0.0) -> float:
            if not val or val == "--":
                return default
            try:
                return float(val)
            except ValueError:
                return default

        def _opt_int(val: Optional[str], default: int = 0) -> int:
            if not val or val == "--":
                return default
            try:
                return int(float(val))
            except ValueError:
                return default

        roll = _opt_float(match.group(1), 0.0)
        pitch = _opt_float(match.group(2), 0.0)
        front_cm = _opt_int(match.group(3), 0)
        us_cm = _opt_int(match.group(4), 0)
        batt_v = _opt_float(match.group(5), 0.0)
        state = match.group(6)
        raw_reason = (match.group(7) or "OK").strip()
        if raw_reason.startswith("[") and raw_reason.endswith("]"):
            raw_reason = raw_reason[1:-1]

        return {
            "format": "ascii_v1",
            "imu": {"roll": roll, "pitch": pitch},
            "lidar": {
                "front_distance_cm": front_cm,
                "front_distance_m": round(front_cm / 100.0, 2),
            },
            "ultrasonic": {"distance_cm": us_cm},
            "battery": {"voltage": batt_v},
            "fsm": {"state": state, "reason": raw_reason},
            "raw": text,
        }

    # 4. Try Compact Key-Value frame
    kv_match = RE_KV_FRAME.search(text)
    if kv_match:
        items = {}
        for pair in kv_match.group(1).split(";"):
            if "=" in pair:
                k, v = pair.split("=", 1)
                items[k.strip().upper()] = v.strip()

        try:
            roll = float(items.get("R", 0.0))
            pitch = float(items.get("P", 0.0))
            front_cm = int(items.get("LIDAR", 0))
            us_cm = int(items.get("US", 0))
            batt_v = float(items.get("BATT", 0.0))
            state = items.get("FSM", "UNKNOWN")
            reason = items.get("REASON", "KV_TELEMETRY")

            return {
                "format": "kv",
                "imu": {"roll": roll, "pitch": pitch},
                "lidar": {
                    "front_distance_cm": front_cm,
                    "front_distance_m": round(front_cm / 100.0, 2),
                },
                "ultrasonic": {"distance_cm": us_cm},
                "battery": {"voltage": batt_v},
                "fsm": {"state": state, "reason": reason},
                "raw": text,
            }
        except Exception:
            pass

    return None


def _parse_binary_telemetry(data: bytes) -> Optional[Dict[str, Any]]:
    """Parse a 16-byte Binary v2 telemetry frame."""
    if len(data) < 16:
        return None

    # Check CRC
    payload = data[:-2]
    expected_crc = struct.unpack(">H", data[-2:])[0]
    if crc16_ccitt(payload) != expected_crc:
        return None

    # Header: Magic(2), MsgType(1), Seq(1), Roll*100(int16), Pitch*100(int16),
    # FrontDist(uint16), UsDist(uint16), BattMv(uint16), FsmState(uint8), Flags(uint8)
    try:
        magic, msg_type, seq, roll_i, pitch_i, front_cm, us_cm, batt_mv, state_id, flags = (
            struct.unpack(">2sBBhhHHHBB", payload)
        )
        if magic != MAGIC_BINARY or msg_type != MSG_TYPE_TELEMETRY:
            return None

        state_str = ID_TO_FSM_STATE.get(state_id, "UNKNOWN")
        return {
            "format": "binary_v2",
            "seq": seq,
            "imu": {"roll": roll_i / 100.0, "pitch": pitch_i / 100.0},
            "lidar": {
                "front_distance_cm": front_cm,
                "front_distance_m": round(front_cm / 100.0, 2),
            },
            "ultrasonic": {"distance_cm": us_cm},
            "battery": {"voltage": round(batt_mv / 1000.0, 2)},
            "fsm": {"state": state_str, "reason": "BINARY_TELEMETRY"},
            "raw_hex": data.hex(),
        }
    except Exception:
        return None


def encode_command_ascii(cmd: str, param: str = "") -> str:
    """Encode motion command or ESTOP as standard ASCII frame with trailing newline."""
    cmd_clean = cmd.strip().upper()
    if cmd_clean.startswith("CMD:"):
        cmd_clean = cmd_clean[4:].strip()
    # Allow "FORWARD,50" style in the cmd field when param omitted
    if not param and "," in cmd_clean:
        verb, embedded = cmd_clean.split(",", 1)
        cmd_clean = verb.strip()
        param = embedded.strip()
    if cmd_clean in ("ESTOP", "E-STOP", "E_STOP", "STOP_EMERGENCY"):
        return "ESTOP\n"
    if cmd_clean in ("RESUME", "RESET"):
        return "CMD:RESUME\n"
    if param:
        return f"CMD:{cmd_clean},{param}\n"
    return f"CMD:{cmd_clean}\n"


def encode_command_binary(cmd: str, param: str = "", seq: int = 0) -> bytes:
    """Encode motion command as compact 8-byte Binary v2 frame with CRC16."""
    cmd_clean = cmd.strip().upper()
    if cmd_clean in ("ESTOP", "E-STOP", "E_STOP"):
        # ESTOP Frame: Magic(2) + Type(1: 0x03) + Seq(1) + MagicToken(2: 0xDEAD) + CRC(2)
        payload = struct.pack(">2sBBH", MAGIC_BINARY, MSG_TYPE_ESTOP, seq & 0xFF, 0xDEAD)
        crc = crc16_ccitt(payload)
        return payload + struct.pack(">H", crc)

    verb_id = MOTION_VERB_TO_ID.get(cmd_clean, 0)
    try:
        val = int(float(param)) if param else 0
        val = max(0, min(100, val))
    except Exception:
        val = 0

    # Motion Frame: Magic(2) + Type(1: 0x02) + Seq(1) + Verb(1) + Param(1) + CRC(2)
    payload = struct.pack(">2sBBBB", MAGIC_BINARY, MSG_TYPE_MOTION_CMD, seq & 0xFF, verb_id, val)
    crc = crc16_ccitt(payload)
    return payload + struct.pack(">H", crc)
