"""FastAPI dependencies for the websocket routes."""

from fastapi import WebSocket, WebSocketException, status

import core.dependencies as core_dependencies
import modules.websocket.ticket_store as websocket_ticket_store

# The page origin of the mobile app, a Capacitor shell served with `androidScheme: 'https'`. Accepting it at the
# handshake opens nothing: the single-use ticket, issued only on `Authorization`, is still what authenticates. It
# must stay out of `cors_allow_origins`, which also grants credentialed CORS and gates the cookie routes.
EMBEDDED_APP_ORIGIN = "https://localhost"


def get_ws_ticket_store(
    state: core_dependencies.PlatformState,
    clock: core_dependencies.PlatformClock,
) -> websocket_ticket_store.WsTicketStore:
    """Provide the ticket store over the platform state.

    Args:
        state: The platform state provider.
        clock: The platform clock.

    Returns:
        A ticket store backed by that state.
    """
    return websocket_ticket_store.WsTicketStore(state, clock)


def require_allowed_origin(websocket: WebSocket) -> None:
    """Refuse a browser connection from an origin that is neither served by the API nor the embedded app's.

    Browsers attach the ``Origin`` header to a websocket handshake and do not apply
    CORS to it, so a page on another site could otherwise open the socket with the
    user's credentials. A client that sends no ``Origin`` is not a browser and is
    let through; the ticket still authenticates it. The allowed origins are
    ``EMBEDDED_APP_ORIGIN``, always, and the CORS ones set at startup; when those are
    missing every other browser origin is refused.

    Args:
        websocket: The connection being opened.

    Raises:
        WebSocketException: With a policy-violation close code when the origin is not allowed.
    """
    origin = websocket.headers.get("origin")
    if origin is None or origin == EMBEDDED_APP_ORIGIN:
        return
    if origin not in getattr(websocket.app.state, "cors_allow_origins", ()):
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason="Origin not allowed")
