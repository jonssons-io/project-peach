"""The live shopping WebSocket (#237): the household's open apps hear when its shopping lists changed."""

from fastapi import APIRouter, WebSocket

from app.problems import problem_response

# Not on the `api_v1` router: its dependencies read an HTTP request's Authorization header, and a browser's WebSocket
# sends its token as a subprotocol, so this route checks the token itself. The plain-HTTP side of the same path
# (`openLiveShopping`, 426) is on the shopping lists router.
router = APIRouter(prefix="/shopping-lists")


@router.websocket("/live")
async def live_shopping(websocket: WebSocket) -> None:
    # TODO(#237): check the token and the household, accept with the subprotocol `peach.v1` and send the messages.
    # Until then the upgrade is refused with a 501 Problem JSON, as an unbuilt operation is.
    await websocket.send_denial_response(problem_response(501, "Not implemented yet."))
