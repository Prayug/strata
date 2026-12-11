"""Who sent a request: the socket peer, and whether it is Starlette's in-process test client.

Two decisions rest on this (the local-only guard in app.py and the import-path confinement in v4_api.py), so they share one
answer. The in-process test client is recognised by what a client cannot send: Starlette's TestClient builds the ASGI scope
itself with client ("testclient", 50000) AND server ("testserver", 80). Under uvicorn `scope["server"]` is the bound socket,
which no header changes. A name alone is not enough: uvicorn's proxy-header support (on by default, trusting 127.0.0.1)
copies an `X-Forwarded-For` value into `request.client.host`, and a DNS-rebinding page that reached the server from loopback
used `X-Forwarded-For: testclient` to skip the guard entirely (V13, api-db-security-1). `strata serve` now also starts
uvicorn with proxy headers off, so the client address is the real peer; this check holds even if it is started otherwise.
"""
from __future__ import annotations

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def client_host(request) -> str:
    return request.client.host if request is not None and request.client else ""


def in_process(request) -> bool:
    """Starlette's TestClient: no socket, so no remote peer."""
    if request is None or client_host(request) != "testclient":
        return False
    server = request.scope.get("server") or (None, None)
    return tuple(server)[:1] == ("testserver",)


def local_peer(request) -> bool:
    """The request came over this computer's loopback (or from the in-process test client)."""
    return client_host(request) in LOOPBACK or in_process(request)
