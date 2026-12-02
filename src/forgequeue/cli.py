"""CLI entry point for ForgeQueue."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional, Sequence

from .gcode import parse_queue_args
from .marlin import MarlinError, MarlinPrinter, find_ch340_port
from .runner import (
    SweepConfig,
    check_printer,
    dry_sweep,
    run_explicit_queue,
    run_folder_queue,
)


def _setup_logging(log_dir: Path, verbose: bool = False) -> Path:
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = log_dir / f"forgequeue_{stamp}.log"

    level = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s [%(levelname)s] %(message)s"
    datefmt = "%Y-%m-%d %H:%M:%S"

    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setLevel(level)
    stream_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter(fmt, datefmt=datefmt))

    root.addHandler(stream_handler)
    root.addHandler(file_handler)

    logging.getLogger(__name__).info("Logging to %s", log_path)
    return log_path


def _add_connection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--port",
        default=None,
        help="Serial port (COM3, /dev/ttyUSB0, /dev/cu.usbserial-*). Auto-detects CH340 if omitted.",
    )
    parser.add_argument(
        "--baud",
        type=int,
        default=115200,
        help="Serial baud rate (default: 115200).",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("logs"),
        help="Directory for timestamped log files (default: logs/).",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )


def _add_sweep_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--eject-temp",
        type=float,
        default=28.0,
        help="Bed temperature (°C) to wait for before push-off sweep (default: 28.0).",
    )
    parser.add_argument(
        "--sweep-z",
        type=float,
        default=2.0,
        help="Z height (mm) for push-off sweep (default: 2.0).",
    )
    parser.add_argument(
        "--sweep-x",
        type=float,
        default=110.0,
        help="X position (mm) for push-off sweep (default: 110.0).",
    )
    parser.add_argument(
        "--sweep-y-back",
        type=float,
        default=215.0,
        help="Back Y position (mm) behind part before sweeping to Y=0 (default: 215.0).",
    )


def _open_printer(port: Optional[str], baud: int) -> MarlinPrinter:
    resolved = port or find_ch340_port()
    printer = MarlinPrinter(resolved, baud=baud)
    printer.connect()
    return printer


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="forgequeue",
        description="ForgeQueue — continuous Marlin print queue with cooldown & gantry push-off for Anycubic Kobra Neo.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Verify serial port, M115 firmware info, and M105 temps.")
    _add_connection_args(p_check)

    p_dry = sub.add_parser(
        "dry-sweep",
        help="Home (G28) and run only the push-off sweep with heaters off.",
    )
    _add_connection_args(p_dry)
    _add_sweep_args(p_dry)

    p_run = sub.add_parser(
        "run",
        help="Run a print queue from explicit files (with optional xN repeats) or from queue/ folder.",
    )
    _add_connection_args(p_run)
    _add_sweep_args(p_run)
    p_run.add_argument(
        "files",
        nargs="*",
        help="Optional .gcode files with optional repeat counts (e.g. partA.gcode x3 partB.gcode x2). "
        "If omitted, drains --queue-dir.",
    )
    p_run.add_argument(
        "--queue-dir",
        type=Path,
        default=Path("queue"),
        help="Folder to pull .gcode files from when no files are passed (default: queue/).",
    )
    p_run.add_argument(
        "--done-dir",
        type=Path,
        default=Path("done"),
        help="Folder to move completed .gcode files into in folder mode (default: done/).",
    )
    p_run.add_argument(
        "--watch",
        action="store_true",
        help="In folder mode, keep waiting for new .gcode files instead of exiting when empty.",
    )
    p_run.add_argument(
        "--skip-final-eject",
        action="store_true",
        help="In explicit file mode, skip cooldown/push-off after the last job.",
    )

    p_web = sub.add_parser(
        "web",
        help="Launch the multi-user localhost 3D print monitor & control server.",
    )
    _add_connection_args(p_web)
    _add_sweep_args(p_web)
    p_web.add_argument(
        "--host",
        default="0.0.0.0",
        help="Bind host (default: 0.0.0.0 for localhost & LAN multi-user access).",
    )
    p_web.add_argument(
        "--web-port",
        type=int,
        default=8765,
        help="HTTP/WebSocket port (default: 8765).",
    )
    p_web.add_argument(
        "--auto-connect",
        action="store_true",
        help="Automatically connect to the printer on server startup.",
    )

    p_mesh = sub.add_parser("mesh", help="Print current M420 V bed leveling mesh.")
    _add_connection_args(p_mesh)

    p_z = sub.add_parser("z-offset", help="Set M851 Z offset and save with M500.")
    _add_connection_args(p_z)
    p_z.add_argument("offset", type=float, help="Z offset value (e.g. -2.85).")

    p_stop = sub.add_parser("stop", help="Emergency stop: heaters off + lift Z.")
    _add_connection_args(p_stop)

    p_fw = sub.add_parser(
        "firmware-download",
        help="Download custom Marlin v1.3.3 firmware.bin into firmware/.",
    )
    p_fw.add_argument(
        "--log-dir",
        type=Path,
        default=Path("logs"),
        help="Directory for timestamped log files (default: logs/).",
    )
    p_fw.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.log_dir, verbose=args.verbose)
    logger = logging.getLogger(__name__)

    try:
        if args.command == "check":
            check_printer(port=args.port, baud=args.baud)
            return 0

        if args.command == "firmware-download":
            rel = json.loads(
                urllib.request.urlopen(
                    "https://api.github.com/repos/ElijahCuff/Kobra_Neo_1.3.3_Firmware/releases/latest"
                ).read()
            )
            url = next(
                a["browser_download_url"] for a in rel["assets"] if a["name"] == "firmware.bin"
            )
            out = Path("firmware/firmware.bin")
            out.parent.mkdir(exist_ok=True)
            urllib.request.urlretrieve(url, out)
            logger.info("Downloaded %s (%d bytes)", out, out.stat().st_size)
            return 0

        if args.command == "mesh":
            printer = _open_printer(args.port, args.baud)
            try:
                print("\n".join(printer.send_command("M420 V")))
            finally:
                printer.close()
            return 0

        if args.command == "z-offset":
            printer = _open_printer(args.port, args.baud)
            try:
                printer.send_command(f"M851 Z{args.offset}")
                printer.send_command("M500")
                print("\n".join(printer.send_command("M851")))
            finally:
                printer.close()
            return 0

        if args.command == "stop":
            printer = _open_printer(args.port, args.baud)
            try:
                printer.emergency_stop()
                printer.send_command("M107")
            finally:
                printer.close()
            return 0

        sweep = SweepConfig(
            eject_temp=args.eject_temp,
            sweep_z=args.sweep_z,
            sweep_x=args.sweep_x,
            sweep_y_back=args.sweep_y_back,
        )

        if args.command == "dry-sweep":
            dry_sweep(port=args.port, baud=args.baud, sweep=sweep)
            return 0

        if args.command == "run":
            if args.files:
                jobs = parse_queue_args(args.files)
                run_explicit_queue(
                    jobs=jobs,
                    port=args.port,
                    baud=args.baud,
                    sweep=sweep,
                    skip_final_eject=args.skip_final_eject,
                )
            else:
                run_folder_queue(
                    queue_dir=args.queue_dir,
                    done_dir=args.done_dir,
                    port=args.port,
                    baud=args.baud,
                    sweep=sweep,
                    watch=args.watch,
                )
            return 0

        if args.command == "web":
            import uvicorn

            from .app import create_app
            from .manager import PrinterManager

            manager = PrinterManager(port=args.port, baud=args.baud, sweep=sweep)
            if args.auto_connect:
                try:
                    manager.connect()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Auto-connect skipped: %s", exc)
            app = create_app(manager)
            logger.info("Starting web UI on http://127.0.0.1:%d (bind %s)", args.web_port, args.host)
            uvicorn.run(app, host=args.host, port=args.web_port, log_level="warning")
            return 0

        parser.print_help()
        return 2
    except KeyboardInterrupt:
        logger.warning("Exited cleanly after interrupt.")
        return 130
    except (FileNotFoundError, ValueError, MarlinError) as exc:
        logger.error("%s", exc)
        return 1
