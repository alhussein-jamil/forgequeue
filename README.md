# Kobra Neo Queue & Live Print Studio

A local, multi-user **continuous 3D printing queue runner** and **pure-black OLED live web dashboard** for the **Anycubic Kobra Neo** (and compatible Marlin bedslingers over CH340 USB-to-serial at `115200` baud).

---

## Features

- **Pipelined Marlin USB Streaming:** Keeps Marlin's serial RX buffer full (up to 6 commands / 96 bytes in-flight) with `N<line> <cmd>*<checksum>` framing, `Resend:` replay, `echo:busy:` keepalive handling, and long-command timeouts for `G28`/`G29`/`M109`/`M190`—eliminating USB curve stuttering.
- **Automated Cooldown & Gantry Push-Off Ejection:**
  - Retracts, lifts Z clear, turns heaters off (`M104 S0` / `M140 S0`), runs part fan at 100% (`M106 S255`), and polls `M105` every 5s until bed `<= 28.0°C` (configurable via `--eject-temp`).
  - Sweeps the part off the front of the PEI sheet (`X110 Y215 -> Z2.0 -> Y0 -> Z30`, configurable via `--sweep-z`).
- **Safe Manual-Clear Handoff (`Auto-Push OFF`):**
  - When Auto-Push is unchecked and more jobs are queued, the printer presents the bed forward (`G1 Y215`), double-beeps (`M300`), shows `M117 Remove part!` on the LCD, and holds the queue with a prominent **Bed Clear — Start Next** banner in the web UI.
- **Pure-Black OLED Live Web Dashboard (Desktop & Mobile):**
  - **Interactive 3D G-code Toolpath Viewer** with live nozzle cone, `X/Y/Z` HUD, layer scrubber, **Follow** mode, and full phone touch controls (1-finger orbit, 2-finger pinch-zoom & pan).
  - **Mid-Print Live Tuning (Priority Command Injection):** Speed `10–300%` (`M220`), Flow (`M221`), Fan (`M106`), Live Temps (`M104`/`M140`), Linear Advance `K` (`M900`), and Live BabyStepping (`M290 Z±0.02/±0.05` + `M500`).
  - **5×5 Bed Leveling Mesh Heatmap (`M420 V`)**, **Guided Paper-Test Z-Offset Wizard**, **Filament Load/Unload**, **PID Autotune**, and **Live Serial Console** with `↑`/`↓` history.
  - **Multi-User LAN Support:** Multiple browsers/phones stay synced via WebSockets with live user presence, drag-and-drop `.gcode` uploads, inline repeat editing, and completed history re-queue.
- **Windows Safety:** Prevents Windows sleep/USB suspend (`SetThreadExecutionState`) while printing, and cleanly handles Ctrl+C / E-STOP (`M108`, `M104 S0`, `M140 S0`, `Z+10 mm`).

---

## Quick Start

Requires Python 3.10+ and [`uv`](https://docs.astral.sh/uv/) (plus `make` if using Makefile targets).

```bash
# 1. Install dependencies
make install

# 2. Verify CH340 COM port, M115 firmware, and M105 temperatures
make check

# 3. Test push-off clearance (heaters OFF, Z=2.0mm) before real prints
make dry-sweep

# 4. Launch the live web dashboard (PC + phone on LAN)
make web
```

Open **http://127.0.0.1:8765** on your PC, or **`http://<YOUR-PC-LAN-IP>:8765`** on your phone (see `make firewall` if Windows Firewall blocks port `8765`).

---

## Makefile Commands

| Command | Description |
| --- | --- |
| `make help` | Show all available targets |
| `make install` | Sync Python dependencies via `uv` |
| `make check` | Auto-detect CH340 COM port, verify `M115` & `M105` |
| `make dry-sweep SWEEP_Z=2.0` | Home (`G28`) and test push-off sweep with heaters off |
| `make web WEB_PORT=8765` | Start multi-user web dashboard (`0.0.0.0:8765`) |
| `make web-local` | Start web dashboard on `127.0.0.1` only |
| `make run` | Drain `.gcode` files from `queue/` → `done/` |
| `make watch` | Continuously watch `queue/` for newly dropped `.gcode` files |
| `make mesh` | Print current 5×5 `M420 V` bed leveling mesh |
| `make z-offset Z_OFFSET=-2.85` | Set `M851 Z` and save to EEPROM (`M500`) |
| `make stop` | Emergency stop (heaters off + lift Z+10 mm) |
| `make firmware-download` | Download custom Marlin v1.3.3 `firmware.bin` to `firmware/` |
| `make test` | Run `pytest` unit tests |
| `make clean` | Clean caches and logs |

---

## CLI Usage (Without `make`)

```bash
# Explicit files with repeat counts
uv run kobra-queue run partA.gcode x3 partB.gcode x2 --eject-temp 28.0 --sweep-z 2.0

# Folder queue mode
uv run kobra-queue run --queue-dir queue --done-dir done --watch

# Web dashboard
uv run kobra-queue web --host 0.0.0.0 --web-port 8765 --auto-connect
```

---

## Firmware & Calibration

See **[FIRMWARE.md](FIRMWARE.md)** for open-source firmware upgrades (Custom Marlin v1.3.3 with Linear Advance & Klipper on `HC32F460`), microSD flashing steps, and `M420 S1`-aware Z-offset calibration.
