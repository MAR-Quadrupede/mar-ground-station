"""
M.A.R. Ground Station — Waveshare SX1262 SPI Native Driver
Communicates with the SX1262 LoRa transceiver over SPI bus with GPIO interrupt handling.
"""

import threading
import time
from typing import Optional, Callable
from .base import RadioTransceiver, RadioMetrics

try:
    import spidev
except ImportError:
    spidev = None

try:
    import RPi.GPIO as GPIO
except ImportError:
    GPIO = None

# SX1262 Direct SPI Commands
CMD_SET_SLEEP = 0x84
CMD_SET_STANDBY = 0x80
CMD_SET_FS = 0xC1
CMD_SET_TX = 0x83
CMD_SET_RX = 0x82
CMD_SET_STOP_TIMER_ON_PREAMBLE = 0x9F
CMD_SET_MODULATION_PARAMS = 0x8B
CMD_SET_PACKET_PARAMS = 0x8C
CMD_SET_TX_PARAMS = 0x8E
CMD_SET_BUFFER_BASE_ADDRESS = 0x8F
CMD_SET_RF_FREQUENCY = 0x86
CMD_SET_PACKET_TYPE = 0x8A
CMD_GET_STATUS = 0xC0
CMD_GET_PACKET_STATUS = 0x14
CMD_GET_RX_BUFFER_STATUS = 0x13
CMD_WRITE_BUFFER = 0x0E
CMD_READ_BUFFER = 0x1E
CMD_CLEAR_IRQ_STATUS = 0x02
CMD_GET_IRQ_STATUS = 0x12
CMD_SET_DIO_IRQ_PARAMS = 0x08

PACKET_TYPE_LORA = 0x01
STANDBY_RC = 0x00
STANDBY_XOSC = 0x01


class SX1262SpiRadio(RadioTransceiver):
    """
    Direct SPI hardware driver for Waveshare SX1262 LoRa HAT.
    Provides precise control over frequency, spreading factor, bandwidth, TX power, and RSSI/SNR reading.
    """

    def __init__(
        self,
        spi_bus: int = 0,
        spi_dev: int = 0,
        cs_pin: int = 21,
        rst_pin: int = 18,
        busy_pin: int = 24,
        dio1_pin: int = 23,
        freq_mhz: float = 868.125,
        tx_power_dbm: int = 22,
        on_receive: Optional[Callable[[bytes, RadioMetrics], None]] = None,
    ):
        super().__init__(on_receive=on_receive)
        self.spi_bus = spi_bus
        self.spi_dev = spi_dev
        self.cs_pin = cs_pin
        self.rst_pin = rst_pin
        self.busy_pin = busy_pin
        self.dio1_pin = dio1_pin
        self.freq_mhz = freq_mhz
        self.tx_power_dbm = tx_power_dbm
        self.backend_name = "sx1262_spi"

        self._spi = None
        self._gpio = GPIO
        self._running = False
        self._rx_thread: Optional[threading.Thread] = None
        self._spi_lock = threading.Lock()

    def open(self) -> bool:
        if spidev is None or GPIO is None:
            self.last_error = "spidev or RPi.GPIO not available on this host"
            return False

        try:
            # 1. Initialize GPIO
            GPIO.setmode(GPIO.BCM)
            GPIO.setwarnings(False)
            GPIO.setup(self.cs_pin, GPIO.OUT, initial=GPIO.HIGH)
            GPIO.setup(self.rst_pin, GPIO.OUT, initial=GPIO.HIGH)
            GPIO.setup(self.busy_pin, GPIO.IN)
            GPIO.setup(self.dio1_pin, GPIO.IN)

            # 2. Hardware Reset Pulse
            self._reset_chip()

            # 3. Open SPI Bus
            self._spi = spidev.SpiDev()
            self._spi.open(self.spi_bus, self.spi_dev)
            self._spi.max_speed_hz = 8_000_000
            self._spi.mode = 0

            # 4. Configure SX1262 Transceiver
            self._set_standby(STANDBY_RC)
            self._set_packet_type(PACKET_TYPE_LORA)
            self._set_rf_frequency(self.freq_mhz)
            self._set_tx_params(self.tx_power_dbm)
            self._set_buffer_base_address(0x00, 0x00)

            # 5. Enable IRQ on DIO1 for RxDone / TxDone
            self._write_cmd(CMD_SET_DIO_IRQ_PARAMS, [0x03, 0xFF, 0x03, 0xFF, 0x00, 0x00, 0x00, 0x00])

            # 6. Start in Continuous RX mode
            self._set_rx(0xFFFFFF)  # continuous RX timeout

            self.is_open = True
            self._running = True
            self._rx_thread = threading.Thread(target=self._rx_poll_worker, name="sx1262-spi-rx", daemon=True)
            self._rx_thread.start()
            return True

        except Exception as e:
            self.last_error = f"SPI Init failed: {e}"
            self.is_open = False
            return False

    def _reset_chip(self):
        GPIO.output(self.rst_pin, GPIO.LOW)
        time.sleep(0.02)
        GPIO.output(self.rst_pin, GPIO.HIGH)
        time.sleep(0.05)
        self._wait_busy()

    def _wait_busy(self, timeout_s: float = 0.5):
        start = time.time()
        while GPIO and GPIO.input(self.busy_pin) == GPIO.HIGH:
            if time.time() - start > timeout_s:
                break
            time.sleep(0.001)

    def _write_cmd(self, opcode: int, params: list):
        self._wait_busy()
        with self._spi_lock:
            GPIO.output(self.cs_pin, GPIO.LOW)
            self._spi.xfer2([opcode] + params)
            GPIO.output(self.cs_pin, GPIO.HIGH)
        self._wait_busy()

    def _read_cmd(self, opcode: int, num_bytes: int) -> list:
        self._wait_busy()
        with self._spi_lock:
            GPIO.output(self.cs_pin, GPIO.LOW)
            # Send opcode + N dummy bytes, receive response
            res = self._spi.xfer2([opcode] + [0x00] * (num_bytes + 1))
            GPIO.output(self.cs_pin, GPIO.HIGH)
        self._wait_busy()
        return res[2:]  # skip opcode echo and status byte

    def _set_standby(self, mode: int):
        self._write_cmd(CMD_SET_STANDBY, [mode])

    def _set_packet_type(self, ptype: int):
        self._write_cmd(CMD_SET_PACKET_TYPE, [ptype])

    def _set_rf_frequency(self, freq_mhz: float):
        # Frf = freq_in_hz / 32MHz * 2^25
        rf_freq = int((freq_mhz * 1_000_000) * (2**25) / 32_000_000)
        self._write_cmd(
            CMD_SET_RF_FREQUENCY,
            [(rf_freq >> 24) & 0xFF, (rf_freq >> 16) & 0xFF, (rf_freq >> 8) & 0xFF, rf_freq & 0xFF],
        )

    def _set_tx_params(self, power_dbm: int):
        # SX1262 power range -9 to +22 dBm
        pwr = max(-9, min(22, power_dbm))
        self._write_cmd(CMD_SET_TX_PARAMS, [pwr & 0xFF, 0x04])  # 0x04 = 200us ramp time

    def _set_buffer_base_address(self, tx_base: int = 0x00, rx_base: int = 0x00):
        self._write_cmd(CMD_SET_BUFFER_BASE_ADDRESS, [tx_base & 0xFF, rx_base & 0xFF])

    def _set_rx(self, timeout: int = 0xFFFFFF):
        self._write_cmd(CMD_SET_RX, [(timeout >> 16) & 0xFF, (timeout >> 8) & 0xFF, timeout & 0xFF])

    def send(self, payload: bytes) -> bool:
        if not self.is_open or not self._spi:
            self.metrics.tx_errors += 1
            return False

        try:
            self._set_standby(STANDBY_RC)
            # Write payload into SX1262 buffer starting at 0x00
            self._wait_busy()
            with self._spi_lock:
                GPIO.output(self.cs_pin, GPIO.LOW)
                self._spi.xfer2([CMD_WRITE_BUFFER, 0x00] + list(payload))
                GPIO.output(self.cs_pin, GPIO.HIGH)
            self._wait_busy()

            # Set packet length
            self._write_cmd(CMD_SET_PACKET_PARAMS, [0x00, 0x08, 0x00, len(payload), 0x01, 0x00])

            # Trigger TX (timeout ~ 2 seconds)
            self._write_cmd(CMD_SET_TX, [0x03, 0x0D, 0x40])

            # Wait for TxDone
            start = time.time()
            while time.time() - start < 2.0:
                irq = self._read_cmd(CMD_GET_IRQ_STATUS, 2)
                irq_val = (irq[0] << 8) | irq[1] if len(irq) >= 2 else 0
                if irq_val & 0x01:  # TxDone bit
                    break
                time.sleep(0.005)

            # Clear IRQ
            self._write_cmd(CMD_CLEAR_IRQ_STATUS, [0xFF, 0xFF])
            self.metrics.tx_count += 1
            self.metrics.last_tx_time = time.time()

            # Return to continuous RX
            self._set_rx(0xFFFFFF)
            return True

        except Exception as e:
            self.last_error = f"SPI Send failed: {e}"
            self.metrics.tx_errors += 1
            self._set_rx(0xFFFFFF)
            return False

    def _rx_poll_worker(self):
        while self._running:
            try:
                irq = self._read_cmd(CMD_GET_IRQ_STATUS, 2)
                irq_val = (irq[0] << 8) | irq[1] if len(irq) >= 2 else 0

                if irq_val & 0x02:  # RxDone bit
                    # Read buffer status (payload length and rx start buffer pointer)
                    status = self._read_cmd(CMD_GET_RX_BUFFER_STATUS, 2)
                    payload_len = status[0] if len(status) >= 1 else 0
                    rx_start_ptr = status[1] if len(status) >= 2 else 0

                    if payload_len > 0:
                        # Read payload from buffer
                        self._wait_busy()
                        with self._spi_lock:
                            GPIO.output(self.cs_pin, GPIO.LOW)
                            raw = self._spi.xfer2([CMD_READ_BUFFER, rx_start_ptr, 0x00] + [0x00] * payload_len)
                            GPIO.output(self.cs_pin, GPIO.HIGH)
                        self._wait_busy()
                        payload = bytes(raw[3:])

                        # Read Packet RSSI & SNR
                        pkt_status = self._read_cmd(CMD_GET_PACKET_STATUS, 3)
                        if len(pkt_status) >= 2:
                            self.metrics.rssi_dbm = -float(pkt_status[0]) / 2.0
                            self.metrics.snr_db = float(pkt_status[1]) / 4.0

                        self.metrics.rx_count += 1
                        self.metrics.last_rx_time = time.time()

                        if self.on_receive:
                            self.on_receive(payload, self.metrics)

                    # Clear IRQ and restore RX
                    self._write_cmd(CMD_CLEAR_IRQ_STATUS, [0xFF, 0xFF])
                    self._set_rx(0xFFFFFF)

                time.sleep(0.01)
            except Exception:
                time.sleep(0.1)

    def close(self):
        self._running = False
        if self._spi:
            try:
                self._spi.close()
            except Exception:
                pass
            self._spi = None
        if GPIO:
            try:
                GPIO.cleanup([self.cs_pin, self.rst_pin, self.busy_pin, self.dio1_pin])
            except Exception:
                pass
        self.is_open = False
