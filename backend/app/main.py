import logging
from contextlib import asynccontextmanager

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.ai.providers.local import use_local_hf_cache
from app.api.routes import (databases, datasets, evaluation, history, models, projects, prompts, query, schemas,
                            training, validation, voter_ai)
from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import AppError
from app.core.security import check_encryption_key
from app.database.session import SessionLocal
from app.services import evaluation_service, training_service

logger = logging.getLogger("querycraft")
FRONTEND = BACKEND_DIR.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_: FastAPI):
    check_encryption_key()
    use_local_hf_cache()
    config = Config(BACKEND_DIR / "alembic.ini")
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")
    with SessionLocal() as session:
        training_service.mark_interrupted(session)
        evaluation_service.mark_interrupted(session)
    yield


app = FastAPI(title="QueryCraft AI", version="1.0.0", lifespan=lifespan,
              description="Configurable natural language to SQL platform.")
app.add_middleware(CORSMiddleware, allow_origins=get_settings().cors_origins.split(","),
                   allow_methods=["*"], allow_headers=["*"])
# There is no login, so requests for unexpected host names (DNS rebinding) are refused.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_settings().allowed_hosts.split(","))


def _error(status: int, code: str, message: str, details=None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message, "details": details}}, status)


@app.exception_handler(AppError)
async def app_error(_: Request, exc: AppError):
    return _error(exc.status, exc.code, exc.message, exc.details)


@app.exception_handler(RequestValidationError)
async def validation_error(_: Request, exc: RequestValidationError):
    # The rejected input is left out because it can contain a password or an API key.
    details = [{"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"].removeprefix("Value error, ")}
               for e in exc.errors()]
    text = "; ".join(f"{d['field']}: {d['message']}" if d["field"] else d["message"] for d in details)
    return _error(422, "validation_error", text, details)


@app.exception_handler(Exception)
async def unexpected_error(request: Request, exc: Exception):
    logger.error("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return _error(500, "internal_error", "Something went wrong on the server. Check the backend log.")


for module in (projects, databases, schemas, prompts, models, query, validation, history, datasets, training,
               evaluation, voter_ai):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok"}


@app.get("/{path:path}", include_in_schema=False)
def frontend(path: str):
    """Serve the built React app, falling back to index.html for client-side routes."""
    if path.startswith("api/"):
        return _error(404, "not_found", "No such API endpoint.")
    root = FRONTEND.resolve()
    target = (root / path).resolve()
    if path and target.is_file() and target.is_relative_to(root):
        return FileResponse(target)
    if (root / "index.html").is_file():
        return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
    return _error(404, "frontend_not_built", "Run 'npm run build' in the frontend folder. API docs are at /docs.")
