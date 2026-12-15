import logging
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from pymysql import MySQLError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from backend.api.citizen import CitizenService, RouteBodyLimit, router as citizen_router
from backend.api.editor import router as editor_router
from backend.api.government import router
from backend.api.ml import router as ml_router
from backend.api.online_routing import OnlineRouting, router as online_router
from backend.config import ROOT, Settings
from backend.database.connection import transaction
from backend.government.analytics import SpatialCache
from backend.ml.service import InferenceService
from backend.security.write_policy import SAFE_METHODS
from backend.security.editor_auth import EditorSessions

LOGGER = logging.getLogger("project_k")
FRONTEND = ROOT / "frontend"
API = "/api/v1"


class ServiceStatus(BaseModel):
    status: str


def create_app(settings=None, *, public_tunnel=False):
    settings = settings or Settings.from_env()
    if public_tunnel and settings.write_policy.mode == "disabled" and (settings.ml_enabled
                          or settings.writer_username or settings.writer_password):
        raise ValueError("The read-only public tunnel cannot carry writer credentials or inference")
    if public_tunnel and settings.write_policy.mode not in {"disabled", "editor-session"}:
        raise ValueError("The public tunnel requires disabled writes or authenticated editor sessions")
    if settings.write_policy.mode == "editor-session" and (
            not public_tunnel or not settings.editor_password_hash or not settings.writer_username
            or not settings.writer_password or not settings.ml_enabled or not settings.ml_artifacts):
        raise ValueError("The editor tunnel requires a complete protected demo profile")
    app = FastAPI(title="Project K", version="1.0.0",
                  docs_url=None if settings.production or public_tunnel else "/docs",
                  redoc_url=None, openapi_url=None if public_tunnel else API + "/openapi.json")
    app.state.settings = settings
    app.state.editor_auth = (EditorSessions(settings.editor_password_hash, settings.write_policy.origin)
                             if settings.write_policy.mode == "editor-session" else None)
    app.state.citizen = CitizenService(settings)
    app.state.online = OnlineRouting(settings.providers)
    app.state.government = SpatialCache()
    app.state.inference = InferenceService(settings)
    app.add_middleware(RouteBodyLimit)
    if public_tunnel:
        app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=5)
    app.include_router(router, prefix=API)
    app.include_router(citizen_router, prefix=API)
    app.include_router(ml_router, prefix=API)
    app.include_router(online_router, prefix=API)
    app.include_router(editor_router, prefix=API)
    app.mount("/vendor", StaticFiles(directory=FRONTEND / "vendor"), name="vendor")
    app.mount("/css", StaticFiles(directory=FRONTEND / "css"), name="styles")
    app.mount("/js", StaticFiles(directory=FRONTEND / "js"), name="scripts")

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        request.state.request_id = uuid4().hex
        government_api = request.url.path == API + "/government" or request.url.path.startswith(API + "/government/")
        model_api = request.url.path.startswith(API + "/ml/")
        if request.url.path.rstrip("/") == API + "/ml/predict" and request.method == "POST" and settings.write_policy.actor(request) is None:
            response = error(request, 403, "prediction_forbidden",
                             "Model prediction requires authorized editor or trusted demonstration access")
        elif government_api and request.method not in SAFE_METHODS:
            actor = settings.write_policy.actor(request)
            if actor is None:
                response = error(request, 403, "dataset_writes_disabled", "Dataset writes are disabled for this request")
            else:
                request.state.write_actor = actor
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path != "/docs":
            policy = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"
            if settings.providers.tile_url and request.url.path in {"/citizen", "/government"}:
                policy += f"; img-src 'self' {settings.providers.tile_origin} data:"
                response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
            response.headers["Content-Security-Policy"] = policy
        if request.url.path in {"/", "/citizen", "/government"} or request.url.path.startswith(("/js/", "/css/")):
            response.headers["Cache-Control"] = "no-cache"
        if government_api or model_api or request.url.path.startswith((API + "/editor/", API + "/routes/", API + "/catalog/", API + "/routing/")):
            response.headers["Cache-Control"] = "no-store"
        if settings.production or public_tunnel:
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        return response

    def error(request, status, code, message, headers=None):
        return JSONResponse({"code": code, "message": message, "requestId": request.state.request_id},
                            status_code=status, headers=headers)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        codes = {403: "forbidden", 404: "not_found", 405: "method_not_allowed", 409: "revision_conflict", 413: "request_too_large", 429: "busy", 503: "database_unavailable"}
        return error(request, exc.status_code, codes.get(exc.status_code, "request_failed"), exc.detail, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        fields = ", ".join(dict.fromkeys(str(item["loc"][-1]) for item in exc.errors() if item["loc"]))
        return error(request, 422, "invalid_request", f"Check the submitted values ({fields or 'request'}).")

    @app.exception_handler(MySQLError)
    async def database_error(request, exc):
        LOGGER.warning("Database request failed (%s)", type(exc).__name__)
        return error(request, 503, "database_unavailable", "Database temporarily unavailable")

    @app.get(API + "/health", response_model=ServiceStatus, tags=["service"])
    def health():
        return ServiceStatus(status="ok")

    @app.get(API + "/ready", response_model=ServiceStatus, tags=["service"])
    def ready():
        with transaction(settings) as db:
            db.execute("SELECT 1 FROM schema_migrations WHERE filename='009_citizen_road_choices.sql'")
            if not db.fetchone():
                raise HTTPException(503, "Database migrations are incomplete")
        return ServiceStatus(status="ready")

    @app.get("/", include_in_schema=False)
    def landing():
        return FileResponse(FRONTEND / "index.html")

    @app.get("/citizen", include_in_schema=False)
    def citizen():
        return FileResponse(FRONTEND / "citizen.html")

    @app.get("/assets/government-basemap.json", include_in_schema=False)
    def government_basemap():
        asset = FRONTEND / "assets/government-basemap.json.gz"
        if not asset.is_file():
            raise HTTPException(404, "Context basemap is unavailable.")
        return FileResponse(asset, media_type="application/json",
                            headers={"Content-Encoding": "gzip", "Cache-Control": "public,max-age=86400"})

    @app.get("/government", include_in_schema=False)
    def government():
        return FileResponse(FRONTEND / "government.html")

    return app


app = create_app()
