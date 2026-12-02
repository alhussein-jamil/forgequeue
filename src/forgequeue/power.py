"""Keep the host awake while a print queue runs (Windows / macOS / Linux)."""

from __future__ import annotations

import ctypes
import logging
import shutil
import subprocess
import sys
from contextlib import contextmanager
from typing import Iterator, Optional

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

logger = logging.getLogger(__name__)


def _terminate(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


@contextmanager
def _inhibit_subprocess(argv: list[str], label: str) -> Iterator[None]:
    try:
        proc: Optional[subprocess.Popen[bytes]] = subprocess.Popen(
            argv,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        logger.warning("Failed to start %s sleep inhibitor (%s): %s", label, argv[0], exc)
        yield
        return

    logger.info("%s sleep prevention enabled (%s).", label, " ".join(argv[:3]))
    try:
        yield
    finally:
        if proc is not None:
            _terminate(proc)
            logger.info("%s sleep prevention cleared.", label)


@contextmanager
def _prevent_windows_sleep() -> Iterator[None]:
    kernel32 = ctypes.windll.kernel32
    prev = kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    if prev == 0:
        logger.warning("SetThreadExecutionState failed to enable sleep prevention.")
    else:
        logger.info("Windows sleep prevention enabled (ES_CONTINUOUS | ES_SYSTEM_REQUIRED).")

    try:
        yield
    finally:
        res = kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        if res == 0:
            logger.warning("SetThreadExecutionState failed to restore normal sleep state.")
        else:
            logger.info("Windows sleep prevention cleared.")


@contextmanager
def prevent_sleep() -> Iterator[None]:
    """Block host idle/system sleep while printing so USB serial stays alive."""
    if sys.platform == "win32":
        with _prevent_windows_sleep():
            yield
        return

    if sys.platform == "darwin":
        if shutil.which("caffeinate") is None:
            logger.warning("caffeinate not found; macOS sleep prevention skipped.")
            yield
            return
        # -d display, -i idle, -m disk, -s system (AC) — keep USB session alive.
        with _inhibit_subprocess(["caffeinate", "-dims"], "macOS"):
            yield
        return

    if sys.platform.startswith("linux"):
        inhibit = shutil.which("systemd-inhibit")
        if inhibit is None:
            logger.warning("systemd-inhibit not found; Linux sleep prevention skipped.")
            yield
            return
        with _inhibit_subprocess(
            [
                inhibit,
                "--what=idle:sleep",
                "--who=kobra-queue",
                "--why=Print queue active",
                "--mode=block",
                "sleep",
                "infinity",
            ],
            "Linux",
        ):
            yield
        return

    logger.info("Sleep prevention unsupported on platform %s; continuing.", sys.platform)
    yield
