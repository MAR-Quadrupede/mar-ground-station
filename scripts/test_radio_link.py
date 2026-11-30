#!/usr/bin/env python3
"""
M.A.R. Ground Station — Interactive Radio Diagnostic Tool
Run directly on the Ground Station (RPi) to test LoRa TX/RX, signal strength, and ping the rover.
"""

import sys
import time
import os

# Add root directory to python path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from groundstation.radio.factory import create_radio_transceiver
from groundstation.radio.protocol import parse_telemetry_frame, encode_command_ascii


def main():
    print("=" * 60)
    print("  M.A.R. LoRa 868 MHz Diagnostic Tool")
    print("  In ascolto su radio SX1262...")
    print("  Premi [Ctrl+C] per uscire.")
    print("=" * 60)

    def on_frame_received(raw_bytes, metrics):
        now_str = time.strftime("%H:%M:%S")
        telemetry = parse_telemetry_frame(raw_bytes)
        print(f"\n[{now_str}] 📡 RX ({len(raw_bytes)} bytes) | RSSI: {metrics.rssi_dbm:.1f} dBm | SNR: {metrics.snr_db:.1f} dB")
        if telemetry:
            fsm = telemetry.get("fsm", {})
            lidar = telemetry.get("lidar", {})
            batt = telemetry.get("battery", {})
            imu = telemetry.get("imu", {})
            print(f"       Robot State: {fsm.get('state')} ({fsm.get('reason')})")
            print(f"       Batteria: {batt.get('voltage')}V | Front LiDAR: {lidar.get('front_distance_cm')}cm")
            print(f"       IMU: Roll={imu.get('roll')}°, Pitch={imu.get('pitch')}°")
        else:
            print(f"       Grezzo: {raw_bytes.decode('utf-8', errors='ignore').strip()}")

    radio = create_radio_transceiver()
    radio.set_receive_callback(on_frame_received)

    if not radio.open():
        print(f"❌ Impossibile inizializzare la radio: {radio.last_error}")
        sys.exit(1)

    print(f"✓ Radio pronta (Backend: {radio.backend_name})")
    print("Opzioni: digita 'f' per FORWARD, 's' per STOP, 'e' per ESTOP, oppure scrivi un comando libero.\n")

    try:
        while True:
            cmd = input("MAR-Radio> ").strip().upper()
            if not cmd:
                continue
            if cmd == "E" or cmd == "ESTOP":
                radio.send_str("ESTOP\n")
                print("🚨 Trasmesso: ESTOP (x3)")
            elif cmd == "S" or cmd == "STOP":
                radio.send_str("CMD:STOP\n")
                print("⏹ Trasmesso: CMD:STOP")
            elif cmd == "F" or cmd == "FORWARD":
                radio.send_str("CMD:FORWARD,50\n")
                print("⬆ Trasmesso: CMD:FORWARD,50")
            elif cmd == "B" or cmd == "BACKWARD":
                radio.send_str("CMD:BACKWARD,50\n")
                print("⬇ Trasmesso: CMD:BACKWARD,50")
            else:
                radio.send_str(f"CMD:{cmd}\n")
                print(f"📡 Trasmesso: CMD:{cmd}")
    except (KeyboardInterrupt, EOFError):
        print("\nUscita.")
    finally:
        radio.close()


if __name__ == "__main__":
    main()
