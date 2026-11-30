"""
M.A.R. Ground Station — Commander Watchdog (Dead-Man's Switch)
Monitors operator connection and active motion; triggers automated halt if link drops during motion.
"""

import threading
import time
from typing import Callable, Optional
from ..config import config


class CommanderWatchdog:
    """
    Watches Commander activity.
    If the rover was instructed to move and the commander ceases sending heartbeats or commands
    for longer than COMMANDER_WATCHDOG_TIMEOUT_S, fires an immediate safety halt to protect the robot.
    """

    def __init__(
        self,
        on_safety_halt: Optional[Callable[[str], None]] = None,
        timeout_s: float = config.COMMANDER_WATCHDOG_TIMEOUT_S,
    ):
        self.on_safety_halt = on_safety_halt
        self.timeout_s = timeout_s
        self.last_heartbeat_time: float = time.time()
        self.is_moving: bool = False
        self.current_motion_cmd: str = "STOP"
        self._running: bool = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self.tripped: bool = False

    def start(self):
        self._running = True
        self.last_heartbeat_time = time.time()
        self._thread = threading.Thread(target=self._loop, name="commander-watchdog", daemon=True)
        self._thread.start()

    def feed(self, is_heartbeat_only: bool = False):
        """Called whenever any valid command or heartbeat is received from a commander."""
        with self._lock:
            self.last_heartbeat_time = time.time()
            if self.tripped and not is_heartbeat_only:
                self.tripped = False

    def update_motion_state(self, cmd: str):
        """Track whether the rover is currently commanded to move."""
        with self._lock:
            self.last_heartbeat_time = time.time()
            clean = cmd.strip().upper()
            if clean in ("STOP", "CMD:STOP", "ESTOP", "SIT", "STAND"):
                self.is_moving = False
            else:
                self.is_moving = True
            self.current_motion_cmd = clean
            self.tripped = False

    def _loop(self):
        while self._running:
            time.sleep(0.1)
            now = time.time()
            with self._lock:
                if self.is_moving and not self.tripped:
                    elapsed = now - self.last_heartbeat_time
                    if elapsed > self.timeout_s:
                        self.tripped = True
                        self.is_moving = False
                        print(f"🚨 [WATCHDOG] Disconnessione Comandante durante moto ({elapsed:.2f}s > {self.timeout_s}s)! "
                              f"Innesco arresto automatico di sicurezza.")
                        if self.on_safety_halt:
                            try:
                                self.on_safety_halt("COMMANDER_LINK_LOST_TIMEOUT")
                            except Exception as e:
                                print(f"⚠️ [WATCHDOG] Errore esecuzione callback di sicurezza: {e}")

    def stop(self):
        self._running = False
