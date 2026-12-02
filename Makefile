# ForgeQueue — Continuous Marlin Print Queue & Live Web Dashboard
# Usage: make <target> [VAR=value]

PORT       ?=
BAUD       ?= 115200
WEB_PORT   ?= 8765
HOST       ?= 0.0.0.0
EJECT_TEMP ?= 28.0
SWEEP_Z    ?= 2.0
Z_OFFSET   ?= -3.00

PORT_FLAG  := $(if $(PORT),--port $(PORT),)
UNAME_S    := $(shell uname -s 2>/dev/null || echo Unknown)

.DEFAULT_GOAL := help
.PHONY: help install check dry-sweep web web-local run watch test mesh z-offset stop firmware-download firewall clean lint

help: ## Show available make targets
	@echo "ForgeQueue — Kobra Neo Queue & Live Dashboard"
	@echo "============================================="
	@echo "  make install           Install dependencies via uv"
	@echo "  make check             Verify CH340 serial port, M115 firmware, and M105 temps"
	@echo "  make dry-sweep         Home (G28) and test push-off sweep at Z=$(SWEEP_Z)mm (heaters OFF)"
	@echo "  make web               Start live web dashboard on http://$(HOST):$(WEB_PORT) (LAN + phone)"
	@echo "  make web-local         Start web dashboard on localhost only (127.0.0.1:$(WEB_PORT))"
	@echo "  make run               Drain all .gcode files in queue/ -> done/ with cooldown & push-off"
	@echo "  make watch             Continuously watch queue/ for newly dropped .gcode files"
	@echo "  make test              Run pytest unit test suite"
	@echo "  make lint              Run ruff on src/ and tests/"
	@echo "  make mesh              Read current 5x5 M420 V bed leveling mesh from EEPROM"
	@echo "  make z-offset          Save Z-offset to EEPROM (usage: make z-offset Z_OFFSET=-2.85)"
	@echo "  make stop              Emergency stop: heaters off (M104/M140 S0) + lift Z+10mm"
	@echo "  make firmware-download Download custom Marlin v1.3.3 firmware.bin into firmware/"
	@echo "  make firewall          Print OS firewall command to allow phone/LAN access on $(WEB_PORT)"
	@echo "  make clean             Remove caches and temporary logs"

install: ## Sync Python environment and dependencies with uv
	uv sync --extra dev

check: ## Verify serial port, M115 firmware info, and M105 temperatures
	uv run forgequeue check $(PORT_FLAG) --baud $(BAUD)

dry-sweep: ## Home (G28) and run push-off sweep with heaters off
	uv run forgequeue dry-sweep $(PORT_FLAG) --baud $(BAUD) --sweep-z $(SWEEP_Z)

web: ## Start live multi-user web dashboard (LAN + mobile accessible)
	uv run forgequeue web $(PORT_FLAG) --baud $(BAUD) --host $(HOST) --web-port $(WEB_PORT) --eject-temp $(EJECT_TEMP) --sweep-z $(SWEEP_Z) --auto-connect

web-local: ## Start live web dashboard on localhost only
	uv run forgequeue web $(PORT_FLAG) --baud $(BAUD) --host 127.0.0.1 --web-port $(WEB_PORT) --eject-temp $(EJECT_TEMP) --sweep-z $(SWEEP_Z) --auto-connect

run: ## Run folder queue (queue/ -> done/) with automated cooldown & push-off
	uv run forgequeue run $(PORT_FLAG) --baud $(BAUD) --eject-temp $(EJECT_TEMP) --sweep-z $(SWEEP_Z)

watch: ## Watch queue/ continuously for new .gcode files
	uv run forgequeue run $(PORT_FLAG) --baud $(BAUD) --eject-temp $(EJECT_TEMP) --sweep-z $(SWEEP_Z) --watch

test: ## Run unit test suite
	uv run --extra dev pytest -v

lint: ## Lint with ruff
	uv run --extra dev ruff check src tests

mesh: ## Print current M420 V bed leveling mesh from printer
	uv run forgequeue mesh $(PORT_FLAG) --baud $(BAUD)

z-offset: ## Set and save Z-offset (e.g. make z-offset Z_OFFSET=-2.85)
	uv run forgequeue z-offset $(Z_OFFSET) $(PORT_FLAG) --baud $(BAUD)

stop: ## Emergency stop: heaters off and lift Z+10mm
	uv run forgequeue stop $(PORT_FLAG) --baud $(BAUD)

firmware-download: ## Download Kobra Neo v1.3.3 Linear Advance firmware.bin to firmware/
	uv run forgequeue firmware-download

firewall: ## Show host firewall command to allow phone/LAN access (Windows / Linux / macOS)
ifeq ($(OS),Windows_NT)
	@echo 'Run in an Administrator PowerShell:'
	@echo 'New-NetFirewallRule -DisplayName "Kobra Neo Web UI ($(WEB_PORT))" -Direction Inbound -Protocol TCP -LocalPort $(WEB_PORT) -Action Allow -Profile Private'
else ifeq ($(UNAME_S),Darwin)
	@echo 'macOS: allow TCP $(WEB_PORT) in System Settings → Network → Firewall, or temporarily:'
	@echo 'sudo /usr/libexec/ApplicationFirewall/socketfilterfw --add $$(command -v python3)'
	@echo 'sudo /usr/libexec/ApplicationFirewall/socketfilterfw --unblockapp $$(command -v python3)'
else
	@echo 'Linux ufw:'
	@echo 'sudo ufw allow $(WEB_PORT)/tcp comment "Kobra Neo Web UI"'
	@echo
	@echo 'Linux firewalld:'
	@echo 'sudo firewall-cmd --add-port=$(WEB_PORT)/tcp --permanent && sudo firewall-cmd --reload'
	@echo
	@echo 'Serial access (once per user):'
	@echo 'sudo usermod -aG dialout $$USER && echo "Re-login for dialout group to apply"'
endif

clean: ## Clean pytest cache and log files
	uv run python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in (pathlib.Path('.pytest_cache'), pathlib.Path('logs'), pathlib.Path('.ruff_cache'))]"
