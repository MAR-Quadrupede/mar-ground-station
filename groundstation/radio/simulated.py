"""
M.A.R. Ground Station — Simulated / Virtual Radio Transceiver
Simulates bidirectional LoRa 868 MHz communication for testing, CI, and hardware-less development.
"""

import threading
import time
import random
from typing import Optional, Callable
from .base import RadioTransceiver, RadioMetrics


class SimulatedRadio(RadioTransceiver):
    """
    Virtual radio transceiver.
    Simulates a live M.A.R. quadruped rover transmitting periodic telemetry over 868 MHz LoRa,
    and acknowledges received motion commands.
    """

    def __init__(
        self,
        auto_generate_telemetry: bool = True,
        telemetry_interval_s: float = 1.0,
        on_receive: Optional[Callable[[bytes, RadioMetrics], None]] = None,
    ):
        super().__init__(on_receive=on_receive)
        self.auto_generate = auto_generate_telemetry
        self.telemetry_interval = telemetry_interval_s
        self.backend_name = "simulated"

        # Rover state simulation
        self._fsm_state = "PATROL_FORWARD"
        self._fsm_reason = "MARCIA REGOLARE"
        self._roll = 1.2
        self._pitch = -0.5
        self._front_cm = 142
        self._batt_v = 16.2
        self._running = False
        self._sim_thread: Optional[threading.Thread] = None

    def open(self) -> bool:
        self.is_open = True
        self._running = True
        self.metrics.rssi_dbm = -72.0
        self.metrics.snr_db = 9.5

        if self.auto_generate:
            self._sim_thread = threading.Thread(
                target=self._telemetry_generator,
                name="sim-radio-gen",
                daemon=True,
            )
            self._sim_thread.start()
        return True

    def send(self, payload: bytes) -> bool:
        if not self.is_open:
            return False

        self.metrics.tx_count += 1
        self.metrics.last_tx_time = time.time()

        # Simulate reaction to commands
        try:
            text = payload.decode("utf-8", errors="ignore").strip().upper()
            if "ESTOP" in text:
                self._fsm_state = "EMERGENCY_STOP"
                self._fsm_reason = "LORA_ESTOP_TRIGGERED"
            elif "STOP" in text:
                self._fsm_state = "READY"
                self._fsm_reason = "OPERATOR_HALT"
            elif "FORWARD" in text:
                self._fsm_state = "PATROL_FORWARD"
                self._fsm_reason = "MANUAL_TELEOP_FORWARD"
            elif "BACKWARD" in text:
                self._fsm_state = "REVERSING"
                self._fsm_reason = "MANUAL_TELEOP_REVERSE"
            elif "TURN" in text:
                self._fsm_state = "TURNING_LEFT" if "TURN_L" in text else "TURNING_RIGHT"
                self._fsm_reason = "MANUAL_TELEOP_ROTATION"
        except Exception:
            pass

        return True

    def inject_receive(self, data: bytes):
        """Allow unit tests to inject arbitrary radio frames."""
        self.metrics.rx_count += 1
        self.metrics.last_rx_time = time.time()
        if self.on_receive:
            self.on_receive(data, self.metrics)

    def _telemetry_generator(self):
        while self._running:
            time.sleep(self.telemetry_interval)
            if not self._running:
                break

            # Add subtle jitter to sensor readings
            self._roll = round(self._roll + random.uniform(-0.1, 0.1), 1)
            self._pitch = round(self._pitch + random.uniform(-0.1, 0.1), 1)
            self._front_cm = max(15, min(300, self._front_cm + random.randint(-5, 5)))
            self._batt_v = max(14.0, round(self._batt_v - 0.001, 2))

            # Simulate realistic radio propagation fluctuations
            self.metrics.rssi_dbm = round(-72.0 + random.uniform(-3.0, 3.0), 1)
            self.metrics.snr_db = round(9.5 + random.uniform(-1.0, 1.0), 1)

            # Generate standard human-readable ASCII frame
            frame = (
                f"[IMU] R: {self._roll:+5.1f}° P: {self._pitch:+5.1f}° | "
                f"[LiDAR] Fr: {self._front_cm:3d}cm | [US]  14cm | "
                f"[BATT] {self._batt_v:4.1f}V || {self._fsm_state} [{self._fsm_reason}]\n"
            )

            self.inject_receive(frame.encode("utf-8"))

    def close(self):
        self._running = False
        self.is_open = False
