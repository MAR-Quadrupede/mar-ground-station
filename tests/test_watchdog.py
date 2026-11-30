"""
Unit tests for Commander Watchdog (Dead-Man's Switch).
"""

import time
import pytest
from groundstation.core.watchdog import CommanderWatchdog


def test_watchdog_triggers_on_timeout_when_moving():
    tripped_reasons = []

    def on_halt(reason):
        tripped_reasons.append(reason)

    watchdog = CommanderWatchdog(on_safety_halt=on_halt, timeout_s=0.2)
    watchdog.start()

    # Rover starts moving
    watchdog.update_motion_state("FORWARD")
    assert watchdog.is_moving is True

    # Sleep longer than timeout (0.2s) without feeding
    time.sleep(0.35)

    assert len(tripped_reasons) == 1
    assert "COMMANDER_LINK_LOST_TIMEOUT" in tripped_reasons[0]
    assert watchdog.tripped is True
    assert watchdog.is_moving is False

    watchdog.stop()


def test_watchdog_does_not_trigger_when_stopped():
    tripped_reasons = []

    def on_halt(reason):
        tripped_reasons.append(reason)

    watchdog = CommanderWatchdog(on_safety_halt=on_halt, timeout_s=0.2)
    watchdog.start()

    # Rover is stationary
    watchdog.update_motion_state("STOP")
    assert watchdog.is_moving is False

    # Sleep longer than timeout
    time.sleep(0.3)

    # Should not trip because rover is already STOP
    assert len(tripped_reasons) == 0
    assert watchdog.tripped is False

    watchdog.stop()
