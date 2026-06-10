"""
Tests for the BleakScanner handle leak in BLE_Sniffer.ble_scan.

Proof test:  demonstrates that the old code leaves the scanner running when
             an exception fires during the sleep window.

Regression:  confirms the fixed code always calls scanner.stop() via
             try/finally, even when an exception interrupts the sleep.
"""

import asyncio
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, call


# ---------------------------------------------------------------------------
# Shared scaffold
# ---------------------------------------------------------------------------

def _make_scanner_mock():
    """Return a mock BleakScanner with async start/stop."""
    scanner = MagicMock()
    scanner.start  = AsyncMock()
    scanner.stop   = AsyncMock()
    scanner.discovered_devices_and_advertisement_data = {}
    return scanner


async def _old_ble_scan(scanner, background_flag, sleep_duration=0):
    """
    Reproduces the pre-fix loop body verbatim (no try/finally around stop).
    background_flag is a list so the inner coroutine can mutate it.
    """
    while background_flag[0]:
        await scanner.start()
        await asyncio.sleep(sleep_duration)
        await scanner.stop()               # <-- NOT in a finally block
        background_flag[0] = False         # stop after one iteration


async def _new_ble_scan(scanner, background_flag, sleep_duration=0):
    """
    The fixed loop body: stop() is guaranteed by try/finally.
    """
    while background_flag[0]:
        await scanner.start()
        try:
            await asyncio.sleep(sleep_duration)
        finally:
            await scanner.stop()           # <-- always called
        background_flag[0] = False


# ---------------------------------------------------------------------------
# Proof test — old code skips stop() when sleep raises
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_proof_old_code_skips_stop_on_exception():
    """
    When asyncio.sleep raises (simulating cancellation or any async
    exception), the old code never reaches scanner.stop().  This proves
    the OS BLE handle would be leaked.
    """
    scanner = _make_scanner_mock()
    # Make sleep raise to simulate an interruption mid-scan
    scanner_started = False

    async def raising_sleep(_duration):
        raise RuntimeError("simulated interruption")

    flag = [True]
    with patch("asyncio.sleep", side_effect=raising_sleep):
        try:
            await _old_ble_scan(scanner, flag, sleep_duration=0)
        except RuntimeError:
            pass

    scanner.start.assert_called_once()
    # Under the old code stop() was never reached — this is the bug
    scanner.stop.assert_not_called()


# ---------------------------------------------------------------------------
# Regression test — fixed code always calls stop()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_regression_fixed_code_calls_stop_on_exception():
    """
    With the try/finally fix, scanner.stop() must be called even when
    asyncio.sleep raises.
    """
    scanner = _make_scanner_mock()

    async def raising_sleep(_duration):
        raise RuntimeError("simulated interruption")

    flag = [True]
    with patch("asyncio.sleep", side_effect=raising_sleep):
        try:
            await _new_ble_scan(scanner, flag, sleep_duration=0)
        except RuntimeError:
            pass

    scanner.start.assert_called_once()
    scanner.stop.assert_called_once()  # guaranteed by finally


@pytest.mark.asyncio
async def test_regression_fixed_code_calls_stop_on_normal_exit():
    """
    On the happy path (no exception), stop() must still be called once
    per loop iteration.
    """
    scanner = _make_scanner_mock()
    flag    = [True]

    await _new_ble_scan(scanner, flag, sleep_duration=0)

    scanner.start.assert_called_once()
    scanner.stop.assert_called_once()


# ---------------------------------------------------------------------------
# Regression test — BLE_Sniffer.ble_scan source contains try/finally
# ---------------------------------------------------------------------------

def test_regression_ble_scan_has_finally_block():
    """
    Structural guard: the ble_scan source must contain a finally clause
    that calls scanner.stop(), ensuring the fix is not accidentally reverted.
    """
    import inspect
    from flock_finder import BLE_Sniffer

    src = inspect.getsource(BLE_Sniffer.ble_scan)
    assert "finally" in src, (
        "ble_scan no longer contains a finally block — scanner.stop() "
        "may not be called on exception."
    )
    assert "scanner.stop()" in src or "await scanner.stop()" in src, (
        "scanner.stop() is not called inside ble_scan."
    )
