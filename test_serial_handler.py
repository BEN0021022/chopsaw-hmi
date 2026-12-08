"""Unit tests for serial_handler Teensy USB auto-detection and chunked line framing."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import threading
from types import SimpleNamespace
import unittest

import serial
from PyQt6.QtWidgets import QApplication

from serial_handler import (
    SignalBridge,
    TEENSY_USB_VID,
    is_teensy_port,
    listen_for_data,
    pick_preferred_serial_port,
)


class _FakeBlockingSerial(serial.Serial):
    """Subclass of serial.Serial that feeds arbitrary byte chunks (including partial lines and empty timeouts)."""

    def __init__(self, chunks):
        self.is_open = True
        self._chunks = list(chunks)
        self._buf = bytearray()

    @property
    def in_waiting(self):
        return len(self._buf)

    def read(self, size=1):
        if not self._buf:
            if not self._chunks:
                self.is_open = False
                return b""
            next_chunk = self._chunks.pop(0)
            if not next_chunk:
                return b""  # simulate read timeout with 0 bytes
            self._buf.extend(next_chunk)
        take = min(len(self._buf), max(1, size))
        out = bytes(self._buf[:take])
        del self._buf[:take]
        return out


class SerialHandlerTests(unittest.TestCase):
    def test_teensy_port_detection_and_preference(self):
        bt = SimpleNamespace(device="COM3", description="Standard Serial over Bluetooth", vid=0x0A12, manufacturer="")
        teensy = SimpleNamespace(device="COM7", description="USB Serial Device", vid=TEENSY_USB_VID, manufacturer="PJRC")
        named = SimpleNamespace(device="COM9", description="Teensy 4.1 Serial", vid=None, manufacturer="")

        self.assertFalse(is_teensy_port(bt))
        self.assertTrue(is_teensy_port(teensy))
        self.assertTrue(is_teensy_port(named))

        # Reassigned COM port (saved COM4 is gone) -> auto-selects Teensy COM7 instead of Bluetooth COM3
        self.assertEqual(pick_preferred_serial_port([bt, teensy], "COM4"), "COM7")
        # Saved port still present -> keep it
        self.assertEqual(pick_preferred_serial_port([bt, teensy], "COM3"), "COM3")
        # Explicit SIM preference preserved
        self.assertEqual(pick_preferred_serial_port([bt, teensy], "SIM"), "SIM")
        # No ports -> SIM
        self.assertEqual(pick_preferred_serial_port([], "COM4"), "SIM")

    def test_blocking_serial_listener_dispatches_lines_without_polling(self):
        app = QApplication.instance() or QApplication([])
        bridge = SignalBridge()
        messages = []
        positions = []
        bridge.message_received.connect(messages.append)
        bridge.position_updated.connect(positions.append)

        fake = _FakeBlockingSerial([b"BENCH_HELLO,FW:0.28.0\n", b"POS:42.50,HOMED:1\n"])
        stop_event = threading.Event()
        listen_for_data(fake, bridge, stop_event)
        self.assertEqual(messages, ["BENCH_HELLO,FW:0.28.0", "POS:42.50,HOMED:1"])
        self.assertEqual(positions, [42.5])
        _ = app

    def test_partial_line_across_timeout_is_never_dispatched_truncated(self):
        app = QApplication.instance() or QApplication([])
        bridge = SignalBridge()
        messages = []
        bridge.message_received.connect(messages.append)

        # Simulate a long BENCH_X line split across 3 USB packets with a read timeout in between,
        # followed by a burst of multiple lines arriving in a single chunk.
        fake = _FakeBlockingSerial([
            b"BENCH_X,ARMED:0,CONFIGURED:1,",
            b"",  # 0.15s timeout mid-line — must NOT emit partial BENCH_X!
            b"CAL_SPI:127.12,",
            b"UP_MS:1234\r\nBENCH_DRY,STATE:OFF\r\nBENCH_SAFETY,READY:1\r\n",
        ])
        listen_for_data(fake, bridge, threading.Event())
        self.assertEqual(
            messages,
            [
                "BENCH_X,ARMED:0,CONFIGURED:1,CAL_SPI:127.12,UP_MS:1234",
                "BENCH_DRY,STATE:OFF",
                "BENCH_SAFETY,READY:1",
            ],
        )
        _ = app


if __name__ == "__main__":
    unittest.main()
