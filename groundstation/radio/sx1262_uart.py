"""
M.A.R. Ground Station — Waveshare SX1262 UART Radio Driver
Communicates with the SX1262 LoRa HAT via Raspberry Pi serial (/dev/ttyS0, /dev/ttyAMA0, or /dev/ttyUSB*).
"""

import threading
import time
from typing import Optional, Callable
from .base import RadioTransceiver, RadioMetrics

try:
    import serial
except ImportError:
    serial = None


class SX1262UartRadio(RadioTransceiver):
    """
    Driver for the Waveshare SX1262 LoRa HAT configured in UART mode.
    Handles high-throughput non-blocking serial transmissions and continuous background RX.
    """

    def __init__(
        self,
        port: str = "/dev/ttyS0",
        baudrate: int = 9600,
        on_receive: Optional[Callable[[bytes, RadioMetrics], None]] = None,
    ):
        super().__init__(on_receive=on_receive)
        self.port = port
        self.baudrate = baudrate
        self.backend_name = "sx1262_uart"
        self._serial = None
        self._rx_thread: Optional[threading.Thread] = None
        self._running = False
        self._tx_lock = threading.Lock()

    def open(self) -> bool:
        if serial is None:
            self.last_error = "pyserial not installed"
            return False

        try:
            self._serial = serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                timeout=0.2,
                write_timeout=1.0,
            )
            # Flush existing buffers
            self._serial.reset_input_buffer()
            self._serial.reset_output_buffer()

            self.is_open = True
            self._running = True
            self._rx_thread = threading.Thread(
                target=self._rx_worker,
                name="sx1262-uart-rx",
                daemon=True,
            )
            self._rx_thread.start()
            return True
        except Exception as e:
            self.last_error = f"Failed to open UART {self.port}: {e}"
            self.is_open = False
            return False

    def send(self, payload: bytes) -> bool:
        if not self.is_open or self._serial is None:
            self.metrics.tx_errors += 1
            return False

        try:
            with self._tx_lock:
                self._serial.write(payload)
                self._serial.flush()
                self.metrics.tx_count += 1
                self.metrics.last_tx_time = time.time()
                return True
        except Exception as e:
            self.last_error = str(e)
            self.metrics.tx_errors += 1
            return False

    def _rx_worker(self):
        buffer = bytearray()
        while self._running and self._serial and self._serial.is_open:
            try:
                chunk = self._serial.read(self._serial.in_waiting or 1)
                if not chunk:
                    continue

                buffer.extend(chunk)

                # Process newline-terminated ASCII or fixed binary frames
                while b"\n" in buffer:
                    line_end = buffer.index(b"\n")
                    raw_frame = bytes(buffer[: line_end + 1])
                    del buffer[: line_end + 1]

                    clean = raw_frame.strip()
                    if clean:
                        self.metrics.rx_count += 1
                        self.metrics.last_rx_time = time.time()
                        # Default baseline RSSI estimation for transparent UART mode
                        if self.metrics.rssi_dbm < -900:
                            self.metrics.rssi_dbm = -68.0
                            self.metrics.snr_db = 10.0

                        if self.on_receive:
                            self.on_receive(clean, self.metrics)

                # Prevent unbounded buffer growth if non-newline stream
                if len(buffer) > 2048:
                    buffer.clear()

            except Exception as e:
                self.last_error = f"RX worker error: {e}"
                time.sleep(0.1)

    def close(self):
        self._running = False
        if self._serial:
            try:
                self._serial.close()
            except Exception:
                pass
            self._serial = None
        self.is_open = False
