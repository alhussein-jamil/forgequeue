"""Cross-platform serial detection and sleep-prevention helpers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from kobra_queue.marlin import (
    MarlinError,
    _port_preference,
    _select_preferred_port,
    default_serial_port_hint,
    find_ch340_port,
)
from kobra_queue.power import prevent_sleep


def _port(**kwargs: Any) -> SimpleNamespace:
    base = {
        "device": "/dev/ttyUSB0",
        "description": "USB-SERIAL CH340",
        "hwid": "USB VID:PID=1A86:7523",
        "vid": 0x1A86,
        "pid": 0x7523,
        "manufacturer": "WCH",
        "product": "USB Serial",
        "serial_number": "0001",
    }
    base.update(kwargs)
    return SimpleNamespace(**base)


def test_default_serial_port_hint_linux() -> None:
    with patch("kobra_queue.marlin.sys.platform", "linux"):
        assert default_serial_port_hint() == "/dev/ttyUSB0"


def test_default_serial_port_hint_darwin() -> None:
    with patch("kobra_queue.marlin.sys.platform", "darwin"):
        assert default_serial_port_hint() == "/dev/cu.usbserial-0001"


def test_default_serial_port_hint_windows() -> None:
    with patch("kobra_queue.marlin.sys.platform", "win32"):
        assert default_serial_port_hint() == "COM3"


def test_port_preference_darwin_prefers_cu() -> None:
    with patch("kobra_queue.marlin.sys.platform", "darwin"):
        assert _port_preference("/dev/cu.wchusbserial1410")[0] < _port_preference(
            "/dev/tty.wchusbserial1410"
        )[0]


def test_port_preference_linux_prefers_ttyusb() -> None:
    with patch("kobra_queue.marlin.sys.platform", "linux"):
        assert _port_preference("/dev/ttyUSB0")[0] < _port_preference("/dev/ttyACM0")[0]
        assert _port_preference("/dev/ttyACM0")[0] < _port_preference("/dev/ttyS0")[0]


def test_select_preferred_port_macos_cu_over_tty() -> None:
    ports = [
        _port(device="/dev/tty.wchusbserial1410"),
        _port(device="/dev/cu.wchusbserial1410"),
    ]
    with patch("kobra_queue.marlin.sys.platform", "darwin"):
        assert _select_preferred_port(ports) == "/dev/cu.wchusbserial1410"


def test_find_ch340_port_single_match() -> None:
    ports = [_port(device="/dev/ttyUSB0")]
    with patch("kobra_queue.marlin.serial.tools.list_ports.comports", return_value=ports):
        assert find_ch340_port() == "/dev/ttyUSB0"


def test_find_ch340_port_collapses_macos_tty_cu_pair() -> None:
    ports = [
        _port(device="/dev/tty.wchusbserial1410"),
        _port(device="/dev/cu.wchusbserial1410"),
    ]
    with (
        patch("kobra_queue.marlin.sys.platform", "darwin"),
        patch("kobra_queue.marlin.serial.tools.list_ports.comports", return_value=ports),
    ):
        assert find_ch340_port() == "/dev/cu.wchusbserial1410"


def test_find_ch340_port_multiple_distinct_devices() -> None:
    ports = [
        _port(device="/dev/ttyUSB0", serial_number="A"),
        _port(device="/dev/ttyUSB1", serial_number="B"),
    ]
    with patch("kobra_queue.marlin.serial.tools.list_ports.comports", return_value=ports):
        with pytest.raises(MarlinError, match="Multiple CH340"):
            find_ch340_port()


def test_find_ch340_port_missing_mentions_dialout_on_linux() -> None:
    with (
        patch("kobra_queue.marlin.sys.platform", "linux"),
        patch("kobra_queue.marlin.serial.tools.list_ports.comports", return_value=[]),
    ):
        with pytest.raises(MarlinError, match="dialout"):
            find_ch340_port()


def test_prevent_sleep_context_runs_on_current_platform() -> None:
    with prevent_sleep():
        pass


def test_prevent_sleep_linux_uses_systemd_inhibit() -> None:
    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    with (
        patch("kobra_queue.power.sys.platform", "linux"),
        patch("kobra_queue.power.shutil.which", return_value="/usr/bin/systemd-inhibit"),
        patch("kobra_queue.power.subprocess.Popen", return_value=fake_proc) as popen,
    ):
        with prevent_sleep():
            pass
    argv = popen.call_args.args[0]
    assert argv[0] == "/usr/bin/systemd-inhibit"
    assert "--what=idle:sleep" in argv
    fake_proc.terminate.assert_called_once()


def test_prevent_sleep_macos_uses_caffeinate() -> None:
    fake_proc = MagicMock()
    fake_proc.poll.return_value = None
    with (
        patch("kobra_queue.power.sys.platform", "darwin"),
        patch("kobra_queue.power.shutil.which", return_value="/usr/bin/caffeinate"),
        patch("kobra_queue.power.subprocess.Popen", return_value=fake_proc) as popen,
    ):
        with prevent_sleep():
            pass
    assert popen.call_args.args[0] == ["caffeinate", "-dims"]
    fake_proc.terminate.assert_called_once()
