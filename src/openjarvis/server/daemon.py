"""Register daemon state only after Uvicorn has opened its listening socket."""

from __future__ import annotations

import os
import socket
from typing import Any

import uvicorn

from openjarvis.cli.daemon_cmd import clear_server_state, record_server_state
from openjarvis.security.idle_lock import mark_served

# Vor dem Sperren: so lange dürfen offene Verbindungen das Ende aufhalten.
LOCK_GRACE_SECONDS = 10


class DaemonServer(uvicorn.Server):
    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets=sockets)
        if not self.started:
            return
        listener = next(
            sock for server in self.servers for sock in (server.sockets or [])
        )
        host, port = listener.getsockname()[:2]
        try:
            record_server_state(os.getpid(), host, port)
        except Exception:
            # A second supervised server must not take over an existing live
            # daemon's entry. Close this listener and its application cleanly.
            await self.shutdown(sockets=sockets)
            raise
        mark_served()


def run_server(
    app: Any,
    *,
    host: str,
    port: int,
    log_level: str = "info",
    grace: int | None = None,
) -> None:
    server = DaemonServer(
        uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level=log_level,
            timeout_graceful_shutdown=grace,
        )
    )

    def _idle_stop() -> None:
        # Kein Signal: uvicorn löst es nach dem Ende erneut aus, und Dienste
        # hielten den Exit-Code 1 für einen Absturz und starteten neu.
        server.config.timeout_graceful_shutdown = LOCK_GRACE_SECONDS
        server.should_exit = True

    if getattr(getattr(app, "state", None), "idle_lock", None) is not None:
        app.state.idle_shutdown = _idle_stop
    try:
        server.run()
    finally:
        # Includes startup failure: remove a parent-created pending entry, but
        # never an entry belonging to a different server process.
        clear_server_state(os.getpid())
