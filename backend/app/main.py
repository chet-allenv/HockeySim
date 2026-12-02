import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.exceptions import HTTPException

from app.api.routes import router
from app.api.seasons import router as seasons_router
from app.api.offseason import router as offseason_router
from app.api.trades import router as trades_router
from app.api.ai import router as ai_router
from app.api.history import router as history_router
from app.api.portraits import router as portraits_router
from app.core.config import Settings
from app.db.session import make_engine
from app.services.league import DomainError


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
    application = FastAPI(title="Crossover Hockey League 2.0", version="0.1.0")
    application.state.settings = settings
    application.state.engine = make_engine(database_url or settings.database_url)
    application.state.session_factory = sessionmaker(application.state.engine, expire_on_commit=False)
    application.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Content-Type"])
    application.mount("/portraits", StaticFiles(directory=portraits), name="portraits")
    application.include_router(router)
    application.include_router(seasons_router)
    application.include_router(offseason_router)
    application.include_router(trades_router)
    application.include_router(ai_router)
    application.include_router(history_router)
    application.include_router(portraits_router)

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
