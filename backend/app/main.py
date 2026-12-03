import logging
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy import inspect, or_, select, and_
from starlette.exceptions import HTTPException

from app.api.routes import router
from app.api.seasons import router as seasons_router
from app.api.offseason import router as offseason_router
from app.api.trades import router as trades_router
from app.api.ai import router as ai_router
from app.api.history import router as history_router
from app.api.portraits import router as portraits_router
from app.api.jobs import router as jobs_router
from app.core.config import Settings
from app.db.session import make_engine
from app.services.league import DomainError
from app.services.workflows import LocalWorkflowRunner, WorkflowService
from app.models import WorkflowJob


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404, detail="API route not found")
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            accepts_html = b"text/html" in dict(scope.get("headers", [])).get(b"accept", b"")
            if error.status_code == 404 and scope["method"] in ("GET", "HEAD") and accepts_html:
                return await super().get_response("index.html", scope)
            raise


def create_app(settings: Settings | None = None, database_url: str | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    portraits = settings.data_dir / "portraits"
    portraits.mkdir(exist_ok=True)
    @asynccontextmanager
    async def lifespan(application):
        application.state.workflow_runner.service.recover_interrupted()
        from app.services.broadcast import recover_recaps
        recover_recaps(application.state.session_factory)
        yield
        application.state.workflow_runner.close()

    application = FastAPI(title="Crossover Hockey League 2.0", version="0.1.0", lifespan=lifespan)
    application.state.settings = settings
    application.state.engine = make_engine(database_url or settings.database_url)
    application.state.session_factory = sessionmaker(application.state.engine, expire_on_commit=False)
    application.state.workflow_runner = LocalWorkflowRunner(WorkflowService(application.state.session_factory, settings))
    mutation_lock = asyncio.Lock()

    @application.middleware("http")
    async def serialize_commissioner_mutations(request: Request, call_next):
        if request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.url.path.startswith("/api/"):
            return await call_next(request)
        # Keep the guard and HTTP mutation together. Worker stages call domain
        # services directly and never need this HTTP lock during network work.
        async with mutation_lock:
            if "/jobs" not in request.url.path and not request.url.path.endswith("/offseason/automate"):
                with application.state.session_factory() as session:
                    if inspect(session.get_bind()).has_table("workflow_jobs"):
                        active = session.scalar(select(WorkflowJob.id).where(or_(WorkflowJob.status.in_(["queued", "running"]), and_(WorkflowJob.stage_index >= 7, WorkflowJob.status == "blocked"))).limit(1))
                        if active:
                            return JSONResponse(status_code=409, content={"error": {"code": "workflow_active", "message": f"Workflow job {active} owns league changes. Wait, cancel at a safe boundary, or resume its final checkpoint before using commissioner controls."}})
            return await call_next(request)
    application.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Content-Type"])
    application.mount("/portraits", StaticFiles(directory=portraits), name="portraits")
    application.include_router(router)
    application.include_router(seasons_router)
    application.include_router(offseason_router)
    application.include_router(trades_router)
    application.include_router(ai_router)
    application.include_router(history_router)
    application.include_router(portraits_router)
    application.include_router(jobs_router)

    @application.exception_handler(DomainError)
    async def domain_error(_request: Request, error: DomainError):
        return JSONResponse(status_code=error.status, content={"error": {"code": "domain_error", "message": error.message}})

    @application.exception_handler(RequestValidationError)
    async def invalid_input(_request: Request, error: RequestValidationError):
        details = [{"field": ".".join(map(str, entry["loc"])), "message": entry["msg"]} for entry in error.errors()]
        return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "Check the supplied fields", "details": details}})

    @application.exception_handler(ValidationError)
    async def invalid_merged_input(_request: Request, _error: ValidationError):
        return JSONResponse(status_code=422, content={"error": {"code": "validation_error", "message": "The supplied or combined fields failed validation; review the requested values and portrait attribution."}})

    @application.exception_handler(SQLAlchemyError)
    async def database_error(_request: Request, error: SQLAlchemyError):
        logging.getLogger(__name__).error("Database unavailable: %s", type(error).__name__)
        return JSONResponse(status_code=503, content={"error": {"code": "database_unavailable", "message": "Database unavailable. Check configuration and run Alembic migrations."}})

    @application.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return JSONResponse(status_code=error.status_code, content={"error": {"code": "http_error", "message": str(error.detail)}})

    @application.exception_handler(Exception)
    async def unexpected_error(_request: Request, error: Exception):
        logging.getLogger(__name__).error("Unexpected server error: %s", type(error).__name__)
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "An unexpected server error occurred."}})

    frontend = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if frontend.is_dir() and (frontend / "index.html").is_file():
        application.mount("/", FrontendFiles(directory=frontend, html=True), name="frontend")

    return application


app = create_app()
