"""
M.A.R. Ground Station — Radio Transceiver Base Interface
Abstract base class and data structures for LoRa hardware drivers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional
import time


@dataclass
class RadioMetrics:
    rssi_dbm: float = -999.0
    snr_db: float = 0.0
    tx_count: int = 0
    rx_count: int = 0
    tx_errors: int = 0
    rx_errors: int = 0
    last_tx_time: float = 0.0
    last_rx_time: float = 0.0

    @property
    def link_alive(self) -> bool:
        """Link is considered alive if a valid frame was received within the last 3.5 seconds."""
        if self.last_rx_time == 0.0:
            return False
        return (time.time() - self.last_rx_time) < 3.5


class RadioTransceiver(ABC):
    """Abstract interface implemented by all radio backends (UART, SPI, Simulated)."""

    def __init__(self, on_receive: Optional[Callable[[bytes, RadioMetrics], None]] = None):
        self.on_receive = on_receive
        self.metrics = RadioMetrics()
        self.is_open: bool = False
        self.backend_name: str = "base"
        self.last_error: str = ""

    @abstractmethod
    def open(self) -> bool:
        """Initialize the radio hardware and begin background RX listening."""
        pass

    @abstractmethod
    def send(self, payload: bytes) -> bool:
        """Transmit raw payload over radiofrequence."""
        pass

    def send_str(self, text: str) -> bool:
        """Convenience method to transmit a string frame."""
        if not text.endswith("\n"):
            text += "\n"
        return self.send(text.encode("utf-8", errors="ignore"))

    @abstractmethod
    def close(self):
        """Release hardware resources and terminate background threads."""
        pass

    def set_receive_callback(self, callback: Callable[[bytes, RadioMetrics], None]):
        self.on_receive = callback
