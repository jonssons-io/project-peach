"""The live shopping WebSocket (#237): the household's open apps hear when its shopping lists changed."""

from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import APIRouter, HTTPException, WebSocket
from starlette.websockets import WebSocketDisconnect, WebSocketState

from app.auth import ActiveOrganization, auth_context_from_token, get_active_organization
from app.db import async_session_factory
from app.live_shopping import (
    CLOSE_RECONNECT,
    CLOSE_TOO_BIG,
    SUBPROTOCOL,
    TOKEN_SUBPROTOCOL_PREFIX,
    LiveConnection,
    LiveLimits,
    shopping_hub,
)
from app.problems import problem_response
from app.repositories.household import HouseholdRepository
from app.services.household import Household, HouseholdService

logger = logging.getLogger(__name__)

# Not on the `api_v1` router: its dependencies read an HTTP request's Authorization header, and a browser's WebSocket
# sends its token as a subprotocol, so this route checks the token itself. The plain-HTTP side of the same path
# (`openLiveShopping`, 426) is on the shopping lists router.
router = APIRouter(prefix="/shopping-lists")

CHANGED = '{"type":"shoppingListsChanged"}'
HEARTBEAT = '{"type":"heartbeat"}'
CLOSE_REASONS = {CLOSE_RECONNECT: "reconnect", 4008: "tooMany", CLOSE_TOO_BIG: "message too big"}


def _token(websocket: WebSocket) -> str | None:
    """The session token: the `bearer.<token>` subprotocol of a browser, or an Authorization header."""
    for protocol in websocket.scope.get("subprotocols", []):
        if protocol.lower().startswith(TOKEN_SUBPROTOCOL_PREFIX):
            return protocol[len(TOKEN_SUBPROTOCOL_PREFIX) :]
    authorization = websocket.headers.get("authorization", "")
    scheme, _, value = authorization.partition(" ")
    return value.strip() or None if scheme.lower() == "bearer" else None


async def _household(websocket: WebSocket) -> Household:
    """The caller's household, with the REST API's rules: HTTPException 401, 403 or 500."""
    token = _token(websocket)
    if token is None:
        raise HTTPException(401, "Missing Bearer token.", headers={"WWW-Authenticate": "Bearer"})
    context = await auth_context_from_token(token)
    return await _ensure_household(await get_active_organization(context))


async def _ensure_household(organization: ActiveOrganization) -> Household:
    # Its own short session: the connection lives for up to an hour and must not hold a database connection.
    async with async_session_factory() as session:
        household = await HouseholdService(HouseholdRepository(session)).get_or_create(organization)
        await session.commit()
    return household


async def _deny(websocket: WebSocket, exc: HTTPException) -> None:
    """Refuse the upgrade with an ordinary Problem JSON response, so the client can tell 401 from 403 from 500."""
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    try:
        await websocket.send_denial_response(problem_response(exc.status_code, detail, headers=exc.headers))
    except RuntimeError:
        # A server without the denial response extension: all that is left is to refuse.
        await websocket.close(code=1008)


async def _send_loop(websocket: WebSocket, connection: LiveConnection, limits: LiveLimits) -> None:
    loop = asyncio.get_running_loop()
    expires = loop.time() + limits.max_age_seconds
    next_heartbeat = loop.time() + limits.heartbeat_seconds

    async def send(text: str) -> None:
        await asyncio.wait_for(websocket.send_text(text), limits.send_timeout_seconds)

    while True:
        now = loop.time()
        if connection.close_code is not None or now >= expires:
            code = connection.close_code if connection.close_code is not None else CLOSE_RECONNECT
            await websocket.close(code=code, reason=CLOSE_REASONS.get(code, ""))
            return
        if connection.dirty:
            # Cleared before sending: a change during the send gives the next message, and changes before it share one.
            connection.dirty = False
            await send(CHANGED)
            next_heartbeat = loop.time() + limits.heartbeat_seconds
            continue
        if now >= next_heartbeat:
            await send(HEARTBEAT)
            next_heartbeat = loop.time() + limits.heartbeat_seconds
            continue
        connection.wake.clear()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(connection.wake.wait(), min(next_heartbeat, expires) - now)


async def _receive_loop(websocket: WebSocket, connection: LiveConnection, limits: LiveLimits) -> None:
    """The client sends nothing: whatever arrives is ignored, and a large message closes the connection."""
    while True:
        message = await websocket.receive()
        if message["type"] == "websocket.disconnect":
            return
        data = message.get("bytes") or (message.get("text") or "").encode()
        if len(data) >= limits.max_client_message_bytes:
            connection.close(CLOSE_TOO_BIG)


@router.websocket("/live")
async def live_shopping(websocket: WebSocket) -> None:
    try:
        household = await _household(websocket)
    except HTTPException as exc:
        await _deny(websocket, exc)
        return

    hub = shopping_hub
    connection = hub.open(household.id, household.user_id)
    offered = SUBPROTOCOL in websocket.scope.get("subprotocols", [])
    try:
        await websocket.accept(subprotocol=SUBPROTOCOL if offered else None)
        logger.info("liveShopping | opened household=%s connections=%d", household.id, hub.count(household.id))
        tasks = [
            asyncio.create_task(_send_loop(websocket, connection, hub.limits)),
            asyncio.create_task(_receive_loop(websocket, connection, hub.limits)),
        ]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            results = await asyncio.gather(*tasks, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception) and not isinstance(result, (WebSocketDisconnect, asyncio.CancelledError)):
                logger.info("liveShopping | dropped household=%s (%s)", household.id, type(result).__name__)
    finally:
        hub.release(connection)
        if websocket.application_state == WebSocketState.CONNECTED:
            with contextlib.suppress(Exception):
                await websocket.close()
        logger.info("liveShopping | closed household=%s connections=%d", household.id, hub.count(household.id))
