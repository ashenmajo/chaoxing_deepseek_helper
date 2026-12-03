import os
import sys
import asyncio
from typing import Optional
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# Ensure root directory is in sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import AppConfig
from core.browser_manager import BrowserManager
from core.task_worker import AutomationWorker
from core.event_bus import manager
from core.connection_recovery import install_loop_exception_handler
from licensing import LicenseManager

app = FastAPI(title="AutoCourseBackend")
SERVICE_ID = "chaoxing-deepseek-helper"

# Global state
config = AppConfig.load()
current_worker: Optional[AutomationWorker] = None
license_manager = LicenseManager()

# Request Models
class LaunchBrowserReq(BaseModel):
    force_restart: bool = False

class OpenTabReq(BaseModel):
    url: str

class ActivateLicenseReq(BaseModel):
    license_key: str

class ModeReq(BaseModel):
    mode: str

class ConfigReq(BaseModel):
    app_mode: str = "chaoxing"
    browser_type: str = "edge"
    cdp_port: int = 9222
    video_speed: float = Field(default=1.0, ge=1.0, le=16.0)
    video_mute: bool = True
    auto_next_chapter: bool = True
    auto_submit_test: bool = True
    answer_delay: float = 2.0
    deepseek_mode: str = "web"
    deepseek_api_key: str = ""

@app.on_event("startup")
async def startup_event():
    # Bind event loop for thread-safe websocket broadcasts
    manager.set_loop(asyncio.get_running_loop())
    install_loop_exception_handler()

@app.get("/api/health")
def health_check():
    return {"service": SERVICE_ID, "status": "ok"}

def require_license():
    if not license_manager.is_licensed():
        raise HTTPException(status_code=403, detail="软件尚未激活")

@app.get("/api/license/status")
def get_license_status():
    return {
        "licensed": license_manager.is_licensed(),
        "device_code": license_manager.device_code,
    }

@app.post("/api/license/activate")
def activate_license(req: ActivateLicenseReq):
    try:
        activated = license_manager.activate(req.license_key)
    except (OSError, ValueError):
        activated = False
    if not activated:
        return {"success": False, "message": "授权码无效，请核对设备码和授权码"}
    return {"success": True, "message": "授权成功"}

@app.get("/api/status")
def get_status():
    require_license()
    global current_worker
    scan = BrowserManager.scan_tabs(config.cdp_port)
    is_running = bool(current_worker and current_worker.is_alive() and current_worker.is_active)
    is_paused = bool(current_worker and current_worker._is_paused)
    return {
        "cdp": scan,
        "task": {
            "running": is_running,
            "paused": is_paused,
            "reconnecting": bool(current_worker and current_worker.reconnecting),
            "mode": config.app_mode,
        },
        "mode": config.app_mode,
    }

@app.post("/api/mode")
def set_mode(req: ModeReq):
    require_license()
    global config, current_worker
    if req.mode not in {"chaoxing", "ulearning"}:
        return {"success": False, "message": "不支持的运行模式"}
    if current_worker and current_worker.is_alive() and current_worker.is_active:
        return {"success": False, "message": "请先停止当前任务再切换模式"}
    config.app_mode = req.mode
    config.save()
    return {"success": True, "mode": config.app_mode, "message": "模式已切换"}

@app.post("/api/browser/launch")
def launch_browser(req: LaunchBrowserReq):
    require_license()
    ok, msg = BrowserManager.launch_browser_debug(
        browser_type=config.browser_type,
        port=config.cdp_port,
        custom_path=config.custom_browser_path,
        force_restart=req.force_restart,
        app_mode=config.app_mode,
    )
    return {"success": ok, "message": msg}

@app.post("/api/browser/open-tab")
def open_tab(req: OpenTabReq):
    require_license()
    ok = BrowserManager.open_tab(req.url, port=config.cdp_port)
    return {"success": ok}

@app.post("/api/browser/shortcut")
def create_shortcut():
    require_license()
    ok, msg = BrowserManager.create_desktop_shortcut(
        browser_type=config.browser_type,
        port=config.cdp_port
    )
    return {"success": ok, "message": msg}

@app.get("/api/config")
def get_config():
    require_license()
    return config.__dict__

@app.post("/api/config")
def save_config(req: ConfigReq):
    require_license()
    global config
    if req.app_mode not in {"chaoxing", "ulearning"}:
        return {"success": False, "message": "不支持的运行模式"}
    config.app_mode = req.app_mode
    config.browser_type = "edge"
    config.cdp_port = req.cdp_port
    config.video_speed = req.video_speed
    config.video_mute = req.video_mute
    config.auto_next_chapter = req.auto_next_chapter
    config.auto_submit_test = req.auto_submit_test
    config.answer_delay = req.answer_delay
    config.deepseek_mode = req.deepseek_mode
    config.deepseek_api_key = req.deepseek_api_key
    config.save()
    return {"success": True, "config": config.__dict__}

@app.post("/api/task/start")
def start_task():
    require_license()
    global current_worker
    if current_worker and current_worker.is_alive() and current_worker.is_active:
        if current_worker._is_paused:
            current_worker.resume()
            return {"success": True, "message": "任务已恢复"}
        return {"success": False, "message": "任务已在运行中"}

    if config.app_mode == "ulearning":
        from core.ulearning_worker import UlearningWorker

        current_worker = UlearningWorker(config)
    else:
        import importlib
        import core.chaoxing_controller
        import core.task_worker
        importlib.reload(core.chaoxing_controller)
        importlib.reload(core.task_worker)
        from core.task_worker import AutomationWorker

        current_worker = AutomationWorker(config)
    current_worker.start()
    return {"success": True, "message": "任务已启动"}

@app.post("/api/task/pause")
def pause_task():
    require_license()
    global current_worker
    if current_worker and current_worker.is_alive():
        current_worker.pause()
        return {"success": True, "message": "任务已暂停"}
    return {"success": False, "message": "任务未在运行"}

@app.post("/api/task/resume")
def resume_task():
    require_license()
    global current_worker
    if current_worker and current_worker.is_alive():
        current_worker.resume()
        return {"success": True, "message": "任务已恢复"}
    return {"success": False, "message": "任务未在运行"}

@app.post("/api/task/stop")
def stop_task():
    require_license()
    global current_worker
    if current_worker and current_worker.is_alive():
        current_worker.stop()
        return {"success": True, "message": "任务已停止"}
    return {"success": False, "message": "任务未在运行"}

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    if not license_manager.is_licensed():
        await websocket.close(code=1008, reason="软件尚未激活")
        return
    await manager.connect(websocket)
    try:
        while True:
            # Keep connection alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)

# Mount Web frontend
web_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
os.makedirs(web_dir, exist_ok=True)

@app.get("/")
def serve_index():
    return FileResponse(os.path.join(web_dir, "index.html"))

app.mount("/static", StaticFiles(directory=web_dir), name="static")
