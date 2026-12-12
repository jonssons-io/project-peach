"""
Join links router — thin HTTP layer delegating to JoinLinkService.

Two routers, because they are signed in differently (app/main.py):
- `household_router`: a member's own household's link. Under `api_v1`, so it needs an active organization.
- `joining_router`: preview and accept, for someone opening a link. Under `api_v1_joining`, which checks the session
  token but needs no active organization. Nothing else may be added to it; tests/unit/test_auth.py fails if a route
  other than these two skips the organization check.

The token travels in request and response bodies only, and is never logged.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.auth import AuthContext, get_auth_context
from app.generated.models import JoinedHousehold, JoinLink, JoinLinkPreview, JoinLinkTokenInput, NewJoinLink
from app.household import CurrentHousehold
from app.services.deps import get_join_link_service
from app.services.join_links import JoinLinkService

logger = logging.getLogger(__name__)

household_router = APIRouter(prefix="/household/join-link", tags=["JoinLinks"])
joining_router = APIRouter(prefix="/join-links", tags=["JoinLinks"])

Service = Annotated[JoinLinkService, Depends(get_join_link_service)]


@household_router.get("", operation_id="getJoinLink", response_model=JoinLink)
async def get_join_link(household: CurrentHousehold, service: Service) -> JoinLink:
    logger.info("getJoinLink | household=%s user=%s", household.id, household.user_id)
    return await service.get(household.id)


@household_router.post(
    "", operation_id="createJoinLink", response_model=NewJoinLink, status_code=status.HTTP_201_CREATED
)
async def create_join_link(household: CurrentHousehold, service: Service) -> NewJoinLink:
    logger.info("createJoinLink | household=%s user=%s", household.id, household.user_id)
    return await service.create(household.id, household.user_id)


@household_router.delete("", operation_id="deleteJoinLink", status_code=status.HTTP_204_NO_CONTENT)
async def delete_join_link(household: CurrentHousehold, service: Service) -> None:
    logger.info("deleteJoinLink | household=%s user=%s", household.id, household.user_id)
    await service.delete(household.id)


@joining_router.post("/preview", operation_id="previewJoinLink", response_model=JoinLinkPreview)
async def preview_join_link(
    body: JoinLinkTokenInput,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    service: Service,
) -> JoinLinkPreview:
    logger.info("previewJoinLink | user=%s", auth.user_id)
    return await service.preview(body.token)


@joining_router.post("/accept", operation_id="acceptJoinLink", response_model=JoinedHousehold)
async def accept_join_link(
    body: JoinLinkTokenInput,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    service: Service,
) -> JoinedHousehold:
    logger.info("acceptJoinLink | user=%s", auth.user_id)
    return await service.accept(body.token, auth.user_id)
