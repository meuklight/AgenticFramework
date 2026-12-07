from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .a2ui import surface
from .config import ROOT, Settings
from .models import ChatAction, CreateRun, ReviewAction, RevisionAction
from .store import Conflict, Store
from .workflow import Workflow


def create_app(settings=None, adapter=None):
    settings = settings or Settings.from_env()
    store = Store(settings.data_dir / "ticketflow.sqlite3")
    workflow = Workflow(settings, store, adapter)

    @asynccontextmanager
    async def lifespan(app):
        store.recover()
        yield
        await workflow.close()

    app = FastAPI(title="TicketFlow", version="0.1.0", lifespan=lifespan)
    app.state.workflow = workflow
    app.state.store = store
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def local_requests(request: Request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            allowed = {
                f"http://{host}:{port}" for host in ["localhost", "127.0.0.1"] for port in [8000, 5173, 4173]
            }
            if origin and origin not in allowed:
                return JSONResponse(
                    {"detail": "Only the local TicketFlow UI can submit actions"}, status_code=403
                )
            if int(request.headers.get("content-length", "0")) > 100000:
                return JSONResponse({"detail": "Request too large"}, status_code=413)
        return await call_next(request)

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(KeyError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Run not found"}, status_code=404)

    @app.get("/api/health")
    def health():
        return {"devin": workflow.adapter.health(), "storage": "sqlite", "sequential": True}

    @app.get("/api/runs")
    def list_runs():
        fields = ["id", "title", "ticket", "stage", "status", "updated_at"]
        return [{key: getattr(item, key) for key in fields} for item in store.list()]

    @app.post("/api/runs", status_code=201)
    async def create_run(body: CreateRun):
        return workflow.create(body)

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str):
        return store.get(run_id)

    @app.get("/api/runs/{run_id}/surface")
    def get_surface(run_id: str, stage: str):
        return surface(store.get(run_id), stage)

    @app.post("/api/runs/{run_id}/approve")
    async def approve_run(run_id: str, body: ReviewAction):
        return workflow.approve(run_id, body)

    @app.post("/api/runs/{run_id}/chat")
    async def chat(run_id: str, body: ChatAction):
        return workflow.chat(run_id, body)

    @app.post("/api/runs/{run_id}/pause")
    async def pause(run_id: str, body: RevisionAction):
        return workflow.pause(run_id, body.revision)

    @app.post("/api/runs/{run_id}/resume")
    async def resume(run_id: str, body: RevisionAction):
        return workflow.resume(run_id, body.revision)

    @app.post("/api/runs/{run_id}/publish")
    async def publish(run_id: str, body: RevisionAction):
        return workflow.publish(run_id, body.revision)

    @app.post("/api/runs/{run_id}/actions")
    async def a2ui_action(run_id: str, request: Request):
        body = await request.json()
        if body.get("version") != "1.0" or not isinstance(body.get("action"), dict):
            raise HTTPException(400, "Expected an A2UI v1 action envelope")
        action = body["action"]
        if action.get("name") != "approve":
            raise HTTPException(400, "Unsupported review action")
        try:
            review = ReviewAction.model_validate(action.get("context", {}))
        except ValidationError as exc:
            raise HTTPException(422, "Invalid approval action context") from exc
        return workflow.approve(run_id, review)

    dist = ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
    return app
