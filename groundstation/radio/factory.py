"""
M.A.R. Ground Station — Radio Transceiver Factory
Selects and instantiates the appropriate radio backend based on configuration and hardware detection.
"""

import os
from .base import RadioTransceiver
from .sx1262_uart import SX1262UartRadio
from .sx1262_spi import SX1262SpiRadio
from .simulated import SimulatedRadio
from ..config import config


def create_radio_transceiver() -> RadioTransceiver:
    """Instantiate the best available RadioTransceiver."""
    backend = config.LORA_BACKEND.lower()

    if backend == "uart":
        print(f"📡 [RADIO FACTORY] Configurato esplicitamente UART su {config.LORA_PORT} ({config.LORA_BAUD} baud)")
        radio = SX1262UartRadio(port=config.LORA_PORT, baudrate=config.LORA_BAUD)
        if radio.open():
            return radio
        print(f"⚠️ [RADIO FACTORY] Impossibile aprire UART {config.LORA_PORT}: {radio.last_error}")

    elif backend == "spi":
        print(f"📡 [RADIO FACTORY] Configurato esplicitamente SPI bus {config.LORA_SPI_BUS}.{config.LORA_SPI_DEV}")
        radio = SX1262SpiRadio(
            spi_bus=config.LORA_SPI_BUS,
            spi_dev=config.LORA_SPI_DEV,
            cs_pin=config.LORA_CS_PIN,
            rst_pin=config.LORA_RST_PIN,
            busy_pin=config.LORA_BUSY_PIN,
            dio1_pin=config.LORA_DIO1_PIN,
            freq_mhz=config.LORA_FREQ_MHZ,
            tx_power_dbm=config.LORA_TX_POWER_DBM,
        )
        if radio.open():
            return radio
        print(f"⚠️ [RADIO FACTORY] Impossibile aprire SPI: {radio.last_error}")

    elif backend == "simulated":
        print("🧪 [RADIO FACTORY] Modalità SIMULATA abilitata.")
        radio = SimulatedRadio()
        radio.open()
        return radio

    # Auto-detection heuristic
    print("🔍 [RADIO FACTORY] Esecuzione auto-detect hardware radio LoRa...")

    # 1. Probing UART ports (/dev/ttyS0 is Raspberry Pi 3/4 default mini-UART, /dev/ttyAMA0 is PL011)
    for candidate_uart in (config.LORA_PORT, "/dev/ttyS0", "/dev/ttyAMA0", "/dev/ttyUSB0", "/dev/ttyUSB1"):
        if os.path.exists(candidate_uart):
            try:
                radio = SX1262UartRadio(port=candidate_uart, baudrate=config.LORA_BAUD)
                if radio.open():
                    print(f"✓ [RADIO FACTORY] Rilevato SX1262 UART su {candidate_uart}")
                    return radio
            except Exception:
                pass

    # 2. Probing SPI bus (/dev/spidev0.0)
    if os.path.exists(f"/dev/spidev{config.LORA_SPI_BUS}.{config.LORA_SPI_DEV}"):
        try:
            radio = SX1262SpiRadio(
                spi_bus=config.LORA_SPI_BUS,
                spi_dev=config.LORA_SPI_DEV,
                cs_pin=config.LORA_CS_PIN,
                rst_pin=config.LORA_RST_PIN,
                busy_pin=config.LORA_BUSY_PIN,
                dio1_pin=config.LORA_DIO1_PIN,
                freq_mhz=config.LORA_FREQ_MHZ,
                tx_power_dbm=config.LORA_TX_POWER_DBM,
            )
            if radio.open():
                print("✓ [RADIO FACTORY] Rilevato SX1262 nativo su SPI")
                return radio
        except Exception:
            pass

    # 3. Fallback to simulation
    print("🧪 [RADIO FACTORY] Nessun hardware radio fisico rilevato: attivazione backend SIMULATO.")
    radio = SimulatedRadio()
    radio.open()
    return radio
