"""Health router — liveness only. No sign-in and no database, so a database outage doesn't restart the API."""

from fastapi import APIRouter

from app.config import settings
from app.generated.models import Health

router = APIRouter(tags=["Health"])


@router.get("/health", operation_id="getHealth", response_model=Health)
async def get_health() -> Health:
    return Health(status="ok", version=settings.app_version)
