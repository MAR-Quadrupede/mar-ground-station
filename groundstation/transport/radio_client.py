"""
M.A.R. Ground Station — Radio Link Client
Bridges the RadioTransceiver with the high-level DualTransportRouter.
"""

import threading
import time
from typing import Callable, Optional, Dict, Any
from ..radio.base import RadioTransceiver, RadioMetrics
from ..radio.protocol import (
    parse_telemetry_frame,
    encode_command_ascii,
    encode_command_binary,
)
from ..core.state_store import state_store
from ..config import config


class RadioLinkClient:
    def __init__(
        self,
        transceiver: RadioTransceiver,
        on_telemetry_received: Optional[Callable[[Dict[str, Any]], None]] = None,
    ):
        self.transceiver = transceiver
        self.on_telemetry_received = on_telemetry_received
        self._seq = 0
        self._telem_gate = threading.Event()
        self._last_telem_mono = 0.0
        self.transceiver.set_receive_callback(self._handle_raw_packet)

    def _handle_raw_packet(self, raw_bytes: bytes, metrics: RadioMetrics):
        telemetry = parse_telemetry_frame(raw_bytes)
        if telemetry:
            self._last_telem_mono = time.monotonic()
            self._telem_gate.set()
            state_store.update_telemetry(telemetry, source="LORA")
            state_store.update_rf_metrics(
                rssi=metrics.rssi_dbm,
                snr=metrics.snr_db,
                tx_count=metrics.tx_count,
                rx_count=metrics.rx_count,
                link_alive=self.is_link_alive,
                backend=self.transceiver.backend_name,
            )
            if self.on_telemetry_received:
                self.on_telemetry_received(telemetry)

    def refresh_metrics(self):
        self._sync_rf_metrics()

    def _sync_rf_metrics(self):
        m = self.transceiver.metrics
        state_store.update_rf_metrics(
            rssi=m.rssi_dbm,
            snr=m.snr_db,
            tx_count=m.tx_count,
            rx_count=m.rx_count,
            link_alive=self.is_link_alive,
            backend=self.transceiver.backend_name,
        )

    def send_motion_command(self, cmd: str, param: str = "") -> bool:
        """Sends motion command to the Rover via LoRa.

        Transparent UART LoRa is half-duplex. Wait for the next telem beacon
        (rover just finished TX → RX), then fire a short burst so at least one
        copy lands in the quiet window.
        """
        frame_ascii = encode_command_ascii(cmd, param)
        # Prefer the post-telem gap; fall back to blind retransmit if silent
        recent = self._last_telem_mono and (time.monotonic() - self._last_telem_mono) < 0.30
        if recent:
            heard = True
            time.sleep(0.05)
        else:
            self._telem_gate.clear()
            heard = self._telem_gate.wait(timeout=3.5)
            if heard:
                time.sleep(0.08)  # airtime settle + rover TX→RX switch
        if heard:
            attempts = 2
            gap = 0.06
        else:
            attempts = 3
            gap = 0.35

        success = False
        for i in range(attempts):
            ok = self.transceiver.send_str(frame_ascii)
            if ok:
                success = True
            if i + 1 < attempts:
                time.sleep(gap)
        self._seq = (self._seq + 1) & 0xFF
        self._sync_rf_metrics()
        return success

    def send_estop(self, count: int = config.ESTOP_RETRANSMIT_COUNT) -> bool:
        """Sends emergency stop frame with burst retransmission."""
        success = False
        frame = "ESTOP\n"
        for i in range(count):
            ok = self.transceiver.send_str(frame)
            if ok:
                success = True
            time.sleep(config.ESTOP_RETRANSMIT_DELAY_MS / 1000.0)
        self._sync_rf_metrics()
        return success

    @property
    def is_link_alive(self) -> bool:
        return bool(
            self.transceiver.is_open
            and self._last_telem_mono
            and time.monotonic() - self._last_telem_mono < 3.5
        )
