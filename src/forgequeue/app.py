"""FastAPI HTTP/WebSocket surface for ForgeQueue."""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Optional

from fastapi import (
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import HTMLResponse

from .manager import PrinterManager
from .models import (
    GcodeRequest,
    JogRequest,
    OptionsRequest,
    PaperStepRequest,
    QtyRequest,
    QueueFileRequest,
    ReorderRequest,
    SweepSettingsRequest,
    TuneRequest,
)

STATIC_DIR = Path(__file__).parent / "static"


def create_app(manager: PrinterManager) -> FastAPI:
    app = FastAPI(title="ForgeQueue")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    @app.get("/api/state")
    def get_state() -> dict[str, Any]:
        return manager.snapshot()

    @app.get("/api/files")
    def list_available_files() -> dict[str, Any]:
        library = (
            sorted(p.name for p in manager.library_dir.glob("*.gcode"))
            if manager.library_dir.exists()
            else []
        )
        queued = (
            sorted(p.name for p in manager.upload_dir.glob("*.gcode"))
            if manager.upload_dir.exists()
            else []
        )
        meta: list[dict[str, Any]] = []
        seen: set[str] = set()
        for folder in (manager.upload_dir, manager.library_dir):
            if not folder.exists():
                continue
            for p in sorted(folder.glob("*.gcode")):
                if p.name in seen:
                    continue
                seen.add(p.name)
                meta.append(
                    {
                        "name": p.name,
                        "size_mb": round(p.stat().st_size / (1024 * 1024), 2),
                        "source": folder.name,
                    }
                )
        return {"library": library, "queue_dir": queued, "files": meta}

    @app.delete("/api/files/{filename}")
    def delete_library_file(filename: str) -> dict[str, bool]:
        safe_name = Path(filename).name
        for folder in (manager.upload_dir, manager.library_dir):
            cand = folder / safe_name
            if cand.is_file():
                cand.unlink()
                return {"ok": True}
        raise HTTPException(status_code=404, detail=f"File not found: {safe_name}")

    @app.get("/api/gcode/{filename}/preview")
    def gcode_preview(filename: str) -> dict:
        for folder in (manager.library_dir, manager.upload_dir):
            cand = folder / filename
            if cand.is_file():
                return manager.get_preview(cand)
        raise HTTPException(status_code=404, detail=f"G-code not found: {filename}")

    @app.post("/api/upload")
    async def upload_gcode(
        file: UploadFile = File(...),
        repeat_count: int = Form(1),
        submitted_by: str = Form("User"),
        auto_start: bool = Form(False),
    ) -> dict[str, Any]:
        if not file.filename or not file.filename.lower().endswith(".gcode"):
            raise HTTPException(status_code=400, detail="Only .gcode files are supported.")
        safe_name = Path(file.filename).name
        dest = manager.upload_dir / safe_name
        data = await file.read()
        dest.write_bytes(data)
        item = manager.add_job(dest, repeat_count=repeat_count, submitted_by=submitted_by)
        if auto_start:
            manager.start_queue()
        return {"job": asdict(item)}

    @app.post("/api/queue")
    def queue_existing(req: QueueFileRequest) -> dict[str, Any]:
        for folder in (manager.library_dir, manager.upload_dir):
            cand = folder / req.filename
            if cand.is_file():
                item = manager.add_job(
                    cand, repeat_count=req.repeat_count, submitted_by=req.submitted_by
                )
                return {"job": asdict(item)}
        raise HTTPException(status_code=404, detail=f"File not found: {req.filename}")

    @app.delete("/api/queue/{job_id}")
    def delete_job(job_id: str) -> dict[str, bool]:
        manager.remove_job(job_id)
        return {"ok": True}

    @app.post("/api/queue/{job_id}/qty")
    def update_qty(job_id: str, req: QtyRequest) -> dict[str, bool]:
        manager.update_job_qty(job_id, req.delta)
        return {"ok": True}

    @app.post("/api/queue/{job_id}/move/{direction}")
    def move_job(job_id: str, direction: int) -> dict[str, bool]:
        manager.move_job(job_id, -1 if direction < 0 else 1)
        return {"ok": True}

    @app.post("/api/queue/{job_id}/top")
    def move_top(job_id: str) -> dict[str, bool]:
        manager.move_job_to_top(job_id)
        return {"ok": True}

    @app.put("/api/queue/reorder")
    def reorder_queue_api(req: ReorderRequest) -> dict[str, bool]:
        manager.reorder_queue(req.order)
        return {"ok": True}

    @app.post("/api/history/{job_id}/requeue")
    def requeue_history(job_id: str, submitted_by: str = "User") -> dict[str, Any]:
        item = manager.requeue_history(job_id, submitted_by=submitted_by)
        return {"job": asdict(item)}

    @app.post("/api/queue/start")
    def start_queue() -> dict[str, bool]:
        manager.start_queue()
        return {"ok": True}

    @app.post("/api/queue/bed-clear")
    def bed_clear() -> dict[str, bool]:
        manager.confirm_bed_clear()
        return {"ok": True}

    @app.post("/api/printer/connect")
    def connect(port: Optional[str] = None) -> dict[str, Any]:
        try:
            manager.connect(port=port)
            return {"ok": True, "port": manager.connected_port}
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    @app.post("/api/printer/disconnect")
    def disconnect() -> dict[str, bool]:
        manager.disconnect()
        return {"ok": True}

    @app.post("/api/printer/pause")
    def pause() -> dict[str, bool]:
        manager.pause()
        return {"ok": True}

    @app.post("/api/printer/resume")
    def resume() -> dict[str, bool]:
        manager.resume()
        return {"ok": True}

    @app.post("/api/printer/skip-cooldown")
    def skip_cooldown() -> dict[str, bool]:
        manager.skip_cooldown()
        return {"ok": True}

    @app.post("/api/printer/estop")
    def estop() -> dict[str, bool]:
        manager.emergency_stop()
        return {"ok": True}

    @app.post("/api/printer/tune")
    def live_tune(req: TuneRequest) -> dict[str, Any]:
        cmds = manager.apply_live_tune(
            speed_pct=req.speed_pct,
            flow_pct=req.flow_pct,
            fan_pct=req.fan_pct,
            hotend_target=req.hotend_target,
            bed_target=req.bed_target,
            babystep_z=req.babystep_z,
            linear_advance_k=req.linear_advance_k,
        )
        return {"sent": cmds, "tune": manager.tune, "z_offset": manager.z_offset}

    @app.post("/api/printer/jog")
    def jog(req: JogRequest) -> dict[str, Any]:
        return {"lines": manager.jog(req.axis, req.delta, req.feed)}

    @app.post("/api/printer/dry-sweep")
    def dry_sweep_api() -> dict[str, bool]:
        manager.run_dry_sweep()
        return {"ok": True}

    @app.post("/api/printer/mesh")
    def refresh_mesh_api() -> dict[str, Any]:
        return {"mesh": manager.refresh_mesh()}

    @app.post("/api/printer/autolevel")
    def autolevel_api() -> dict[str, bool]:
        manager.start_autolevel()
        return {"ok": True}

    @app.post("/api/calibrate/paper/start")
    def paper_start() -> dict[str, bool]:
        manager.start_paper_test()
        return {"ok": True}

    @app.post("/api/calibrate/paper/step")
    def paper_step(req: PaperStepRequest) -> dict[str, bool]:
        manager.step_paper_test(req.delta)
        return {"ok": True}

    @app.post("/api/calibrate/paper/finish")
    def paper_finish() -> dict[str, bool]:
        manager.finish_paper_test()
        return {"ok": True}

    @app.post("/api/printer/filament/{action}")
    def filament_api(action: str) -> dict[str, bool]:
        manager.run_filament_macro(action)
        return {"ok": True}

    @app.post("/api/printer/gcode")
    def gcode_api(req: GcodeRequest) -> dict[str, Any]:
        return {"lines": manager.send_manual_gcode(req.command)}

    @app.post("/api/settings/options")
    def update_options(req: OptionsRequest) -> dict[str, Any]:
        manager.update_options(
            auto_push=req.auto_push,
            recalibrate_g29=req.recalibrate_g29,
            pause_after_job=req.pause_after_job,
        )
        return {"options": asdict(manager.options)}

    @app.post("/api/settings/sweep")
    def update_sweep(req: SweepSettingsRequest) -> dict[str, Any]:
        manager.update_sweep(eject_temp=req.eject_temp, sweep_z=req.sweep_z)
        return {"sweep": asdict(manager.sweep)}

    @app.websocket("/ws")
    async def ws_endpoint(websocket: WebSocket, user: str = Query(default="Guest")) -> None:
        await websocket.accept()
        client_id = uuid.uuid4().hex[:8]
        manager.register_ws_user(client_id, user)
        try:
            while True:
                await websocket.send_json(manager.snapshot())
                await asyncio.sleep(0.5)
        except WebSocketDisconnect:
            return
        finally:
            manager.unregister_ws_user(client_id)

    return app
