"""Implementation: pure ASGI request boundary, safe metadata only, no body buffering."""

from time import perf_counter
from .context import CURRENT, new_request_context
from .events import Event
from .filelog import safe_emit


class SecurityLogMiddleware:
    def __init__(self, app, sink_provider):
        self.app, self.sink_provider = app, sink_provider

    async def __call__(self, scope, receive, send):
        """Non-HTTP scopes pass through unchanged.

        For HTTP create a fresh mutable RequestContext, set its sink from
        sink_provider() and set/reset CURRENT
        in try/finally. Never accept incoming X-Request-ID as your own id.
        Wrap response.start: replace any X-Request-ID with the server UUID.
        Forward messages unchanged otherwise. Do not read/store request/response
        bodies. On completion record http.completed or http.failed with status,
        method, route template (or '<unmatched>'), elapsed_ms from perf_counter.
        Use the same request object seen by sync FastAPI dependency threads.
        No raw path/query/IP/client headers, tracebacks or exception text.
        Log validation/denial once per relevant request; database.failed comes
        from the controlled DB error adapter, not from guessing every 500. If an
        unhandled exception occurs, record failure and reraise, do not invent
        successful completion. Do not duplicate domain events emitted by service.
        """
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from .hooks import emit_domain

        ctx = new_request_context()
        ctx.sink = self.sink_provider()
        token = CURRENT.set(ctx)
        start = perf_counter()
        status = 500

        async def wrap(msg):
            nonlocal status
            if msg["type"] == "http.response.start":
                status = msg["status"]
                headers = [
                    (k, v)
                    for k, v in msg.get("headers", [])
                    if k.lower() != b"x-request-id"
                ]
                msg = dict(
                    msg, headers=headers + [(b"x-request-id", ctx.request_id.encode())]
                )
            await send(msg)

        try:
            await self.app(scope, receive, wrap)
        except BaseException:
            status = 500
            raise
        finally:
            try:
                route = getattr(scope.get("route"), "path", "<unmatched>")
                if scope.get("practice08_route_template") == "/api/v1/auth/login":
                    route = "/api/v1/auth/login"
                method = scope.get("method")
                if method not in {
                    "GET",
                    "POST",
                    "PUT",
                    "PATCH",
                    "DELETE",
                    "HEAD",
                    "OPTIONS",
                }:
                    method = "OTHER"
                event = {
                    401: "auth.login_failed"
                    if route == "/api/v1/auth/login"
                    else "auth.token_rejected",
                    403: "access.denied",
                    404: "access.denied",
                    409: "operation.failed",
                    422: "input.rejected",
                }.get(status)
                if event and route != "<unmatched>":
                    emit_domain(
                        event,
                        "denied" if status in (403, 404) else "failure",
                        status=status,
                    )
                emit_domain(
                    "http.failed" if status >= 500 else "http.completed",
                    "success" if status < 400 else "failure",
                    status=status,
                    route=route,
                    method=method,
                    elapsed_ms=(perf_counter() - start) * 1000,
                )
            finally:
                CURRENT.reset(token)
