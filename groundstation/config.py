"""
M.A.R. Ground Station — Configuration Management
Centralized configuration loaded from environment variables with safe defaults.
"""

import os
from dataclasses import dataclass


def _bool_env(name: str, default: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.strip().lower() in ("true", "1", "yes", "on")


@dataclass
class GroundStationConfig:
    # Server & Networking
    HOST: str = os.getenv("GS_HOST", "0.0.0.0")
    WS_PORT: int = int(os.getenv("GS_WS_PORT", "8765"))
    HTTP_PORT: int = int(os.getenv("GS_HTTP_PORT", "8000"))

    # Dual-Transport: Rover IP Connection (Primary high-speed link when reachable)
    ROVER_IP_HOST: str = os.getenv("ROVER_IP_HOST", "192.168.42.100")
    ROVER_IP_WS_PORT: int = int(os.getenv("ROVER_IP_WS_PORT", "8765"))
    ROVER_IP_HTTP_PORT: int = int(os.getenv("ROVER_IP_HTTP_PORT", "8000"))
    ROVER_IP_ENABLED: bool = _bool_env("ROVER_IP_ENABLED", True)
    ROVER_IP_PROBE_INTERVAL_S: float = float(os.getenv("ROVER_IP_PROBE_INTERVAL_S", "2.0"))

    # Dual-Transport: LoRa Radio (Resilient RF link at 868 MHz)
    LORA_ENABLED: bool = _bool_env("LORA_ENABLED", True)
    LORA_BACKEND: str = os.getenv("LORA_BACKEND", "auto").lower()  # auto, uart, spi, simulated
    LORA_PORT: str = os.getenv("LORA_PORT", "/dev/ttyS0")
    LORA_BAUD: int = int(os.getenv("LORA_BAUD", "9600"))
    LORA_FREQ_MHZ: float = float(os.getenv("LORA_FREQ_MHZ", "868.125"))
    LORA_TX_POWER_DBM: int = int(os.getenv("LORA_TX_POWER_DBM", "22"))

    # SX1262 SPI Pinout on Raspberry Pi 3/4 HAT
    LORA_SPI_BUS: int = int(os.getenv("LORA_SPI_BUS", "0"))
    LORA_SPI_DEV: int = int(os.getenv("LORA_SPI_DEV", "0"))
    LORA_CS_PIN: int = int(os.getenv("LORA_CS_PIN", "21"))
    LORA_RST_PIN: int = int(os.getenv("LORA_RST_PIN", "18"))
    LORA_BUSY_PIN: int = int(os.getenv("LORA_BUSY_PIN", "24"))
    LORA_DIO1_PIN: int = int(os.getenv("LORA_DIO1_PIN", "23"))

    # Safety & Watchdog
    COMMANDER_WATCHDOG_TIMEOUT_S: float = float(os.getenv("COMMANDER_WATCHDOG_TIMEOUT_S", "1.5"))
    ESTOP_RETRANSMIT_COUNT: int = int(os.getenv("ESTOP_RETRANSMIT_COUNT", "3"))
    ESTOP_RETRANSMIT_DELAY_MS: int = int(os.getenv("ESTOP_RETRANSMIT_DELAY_MS", "25"))

    # Protocol & Tuning
    MAX_RADIO_THROUGHPUT: bool = _bool_env("MAX_RADIO_THROUGHPUT", True)
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO")


config = GroundStationConfig()
