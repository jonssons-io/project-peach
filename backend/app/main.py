"""Project Peach API — FastAPI application entry point."""

import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import Response

from app.auth import get_auth_context
from app.calendar_worker import calendar_worker, freezer_worker, stash_worker, thaw_worker
from app.config import settings
from app.db import engine
from app.household import get_current_household
from app.live_shopping import keep_tokens_out_of_logs
from app.problems import ProblemError, problem_response, validation_detail
from app.routers import (
    calendars,
    events,
    freezer_meals,
    freezer_packs,
    health,
    ingredients,
    join_links,
    plans,
    protein_families,
    push,
    recipes,
    shopping_lists,
    shopping_live,
    status,
    store_categories,
    usual_items,
    webhooks,
)
from app.routers import settings as settings_router

LOG_FORMAT = "%(asctime)s.%(msecs)03d | %(levelname)-8s | %(name)s | %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format=LOG_FORMAT,
    datefmt=LOG_DATE_FORMAT,
)
logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"


def _configure_uvicorn_logging() -> None:
    """Give uvicorn's access and error logs the same timestamped format."""
    formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
    for logger_name in ("uvicorn.access", "uvicorn.error"):
        for handler in logging.getLogger(logger_name).handlers:
            handler.setFormatter(formatter)


_configure_uvicorn_logging()
# The live shopping WebSocket's token travels in a header that a library's debug logging would print.
keep_tokens_out_of_logs()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application startup and shutdown lifecycle."""
    logger.info("%s %s is ready (APP_ENV=%s)", settings.app_name, settings.app_version, settings.app_env)
    if settings.calendar_sync_enabled:
        calendar_worker.start()
    if settings.thaw_reminders_enabled:
        thaw_worker.start()
    if settings.freezer_reminders_enabled:
        freezer_worker.start()
    if settings.stash_worker_enabled:
        stash_worker.start()
    yield
    logger.info("Shutting down %s...", settings.app_name)
    await calendar_worker.stop()
    await thaw_worker.stop()
    await freezer_worker.stop()
    await stash_worker.stop()
    await engine.dispose()
    logger.info("Shutdown complete")


# The interactive docs are open endpoints, so they exist only locally. The contract allows only /health open.
_docs_enabled = settings.app_env == "local"

app = FastAPI(
    title=settings.app_name,
    description="Household dinner planning API. The contract is openapi/peach.yaml.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)


# ── Problem JSON errors ─────────────────────────────────
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> Response:
    """HTTPExceptions raised by our code, plus Starlette's own 404 and 405."""
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    code = exc.code if isinstance(exc, ProblemError) else None
    return problem_response(exc.status_code, detail, headers=getattr(exc, "headers", None), code=code)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> Response:
    return problem_response(422, validation_detail(list(exc.errors())))


@app.middleware("http")
async def unhandled_exception_middleware(request: Request, call_next) -> Response:
    """
    Turn any unhandled exception into a 500 Problem JSON.

    A middleware rather than `exception_handler(Exception)`: Starlette runs that handler outside every
    middleware, so the 500 would miss the CORS headers and the browser would hide it. Added before
    CORSMiddleware, so CORS wraps it.
    """
    try:
        return await call_next(request)
    except Exception as exc:
        logger.exception("Unhandled exception on %s %s", request.method, request.url.path)
        detail = "Database error occurred." if isinstance(exc, SQLAlchemyError) else "Internal server error."
        return problem_response(500, detail)


app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allow_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Routes ──────────────────────────────────────────────
# Outside the versioned API and without a session token: /health, which is open, and /webhooks/clerk, which only
# Clerk calls and which checks its Svix signature instead (app/clerk_webhook.py). Nothing else is added here.
app.include_router(health.router)
app.include_router(webhooks.router)

# Everything under /api/v1 requires sign-in with an active household (401 without a valid token, 403 without
# an active Clerk organization), enforced here once for every router included below. It also creates the
# household's row on its first request. Routes take `CurrentHousehold` (app/household.py) to scope their data.
api_v1 = APIRouter(prefix=API_PREFIX, dependencies=[Depends(get_current_household)])
api_v1.include_router(status.router)
api_v1.include_router(push.router)
api_v1.include_router(settings_router.router)
api_v1.include_router(store_categories.router)
api_v1.include_router(usual_items.router)
api_v1.include_router(ingredients.router)
api_v1.include_router(protein_families.router)
api_v1.include_router(freezer_packs.router)
api_v1.include_router(recipes.router)
api_v1.include_router(freezer_meals.router)
api_v1.include_router(plans.router)
api_v1.include_router(events.router)
api_v1.include_router(shopping_lists.router)
api_v1.include_router(calendars.router)
api_v1.include_router(join_links.household_router)

app.include_router(api_v1)

# The live shopping WebSocket checks its own token (see app/routers/shopping_live.py), so it is not on `api_v1`.
app.include_router(shopping_live.router, prefix=API_PREFIX)

# The one exception to the active-household rule: previewing and accepting a join link need a valid session token but
# no active organization, so someone who has just signed in can join their partner's household without getting an
# empty one first. These two routes touch only the link and its Clerk organization, never the caller's household.
# Nothing else goes here: tests/unit/test_auth.py fails if any other /api/v1 route answers without an organization.
api_v1_joining = APIRouter(prefix=API_PREFIX, dependencies=[Depends(get_auth_context)])
api_v1_joining.include_router(join_links.joining_router)

app.include_router(api_v1_joining)
