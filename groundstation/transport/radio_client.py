"""
M.A.R. Ground Station — Radio Link Client
Bridges the RadioTransceiver with the high-level DualTransportRouter.
"""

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
        self.transceiver.set_receive_callback(self._handle_raw_packet)

    def _handle_raw_packet(self, raw_bytes: bytes, metrics: RadioMetrics):
        telemetry = parse_telemetry_frame(raw_bytes)
        if telemetry:
            state_store.update_telemetry(telemetry, source="LORA")
            state_store.update_rf_metrics(
                rssi=metrics.rssi_dbm,
                snr=metrics.snr_db,
                tx_count=metrics.tx_count,
                rx_count=metrics.rx_count,
                link_alive=metrics.link_alive,
                backend=self.transceiver.backend_name,
            )
            if self.on_telemetry_received:
                self.on_telemetry_received(telemetry)

    def _sync_rf_metrics(self):
        m = self.transceiver.metrics
        state_store.update_rf_metrics(
            rssi=m.rssi_dbm,
            snr=m.snr_db,
            tx_count=m.tx_count,
            rx_count=m.rx_count,
            link_alive=m.link_alive,
            backend=self.transceiver.backend_name,
        )

    def send_motion_command(self, cmd: str, param: str = "") -> bool:
        """Sends motion command to the Rover via LoRa."""
        frame_ascii = encode_command_ascii(cmd, param)
        ok = self.transceiver.send_str(frame_ascii)
        self._seq = (self._seq + 1) & 0xFF
        self._sync_rf_metrics()
        return ok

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
        return self.transceiver.metrics.link_alive
