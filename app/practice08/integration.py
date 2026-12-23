"""Implementation: install into the actual existing application before startup."""

from fastapi import FastAPI
from .limiter import FixedWindowLimiter
from .settings import LimitSettings, get_limit_settings


def install_practice08(
    app: FastAPI, *, settings: LimitSettings | None = None, clock=None
) -> None:
    """Require completed P7, no previous P8 and middleware_stack is None.

    Reject invalid/duplicate setup BEFORE side effects. Require exactly one
    P7 SecurityLogMiddleware in app.user_middleware. Register the limit catalog
    entry, create ONE limiter in app.state.practice08_limiter, insert Starlette
    Middleware(LoginThrottleMiddleware,limiter_provider=...) immediately AFTER
    that P7 entry. The provider reads app.state, enabling independent test
    policies; do not cache a different instance or create one per request.
    app.add_middleware alone would put the gate OUTSIDE P7; do not do that.
    Preserve every route, dependency, exception adapter and lifespan. No new app,
    new HTTP endpoint, automatic migration, database cleanup or account change.
    Add the 429 response/headers to the existing POST login OpenAPI operation,
    version0.8.0, invalidate openapi_schema; flag practice08_installed=True.
    Separately adapt the existing P7 safe route resolver to use the fixed marker
    only when its value equals LOGIN_PATH (never use raw client path/query).
    """
    from starlette.middleware import Middleware
    from app.practice07.middleware import SecurityLogMiddleware
    from .middleware import LoginThrottleMiddleware
    from .events import register_limit_event

    positions = [
        i for i, m in enumerate(app.user_middleware) if m.cls is SecurityLogMiddleware
    ]
    if (
        len(positions) != 1
        or not getattr(app.state, "practice07_installed", False)
        or getattr(app.state, "practice08_installed", False)
        or app.middleware_stack is not None
    ):
        raise RuntimeError("invalid installation order")
    policy = settings if settings is not None else get_limit_settings()
    limiter = (
        FixedWindowLimiter(policy)
        if clock is None
        else FixedWindowLimiter(policy, clock)
    )
    register_limit_event()
    app.state.practice08_limiter = limiter
    app.user_middleware.insert(
        positions[0] + 1,
        Middleware(
            LoginThrottleMiddleware,
            limiter_provider=lambda: app.state.practice08_limiter,
        ),
    )
    app.version = "0.8.0"
    app.openapi_schema = None
    app.state.practice08_installed = True
