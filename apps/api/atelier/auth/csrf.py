"""Double-submit CSRF for the cookie-authenticated storefront (brief §16).

SameSite=Lax already blocks classic cross-site POSTs; this is the second
layer. Every customer session carries a bound CSRF value, mirrored in a
JS-readable cookie; mutating requests that present a session cookie must echo
it in ``X-CSRF-Token``. Bearer-auth'd dashboard calls carry no cookies, so
they pass through untouched.

Exemptions: endpoints that establish a session (login/register — a stale
cookie must not lock users out), secret-token endpoints (verify/reset, which
are unguessable and rate-limited), and the signature-verified Stripe webhook.
"""

from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from .sessions import SESSION_COOKIE, session_csrf_token

MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

EXEMPT_PATHS = {
    "/auth/customer/login",
    "/auth/customer/register",
    "/auth/owner/login",
    "/auth/owner/signup",
    "/auth/owner/refresh",
    "/auth/verify",
    "/auth/password-reset/request",
    "/auth/password-reset/confirm",
    "/stripe/webhook",
}


async def csrf_middleware(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    if request.method in MUTATING_METHODS and request.url.path not in EXEMPT_PATHS:
        session_token = request.cookies.get(SESSION_COOKIE)
        if session_token:
            expected = await session_csrf_token(session_token)
            provided = request.headers.get("x-csrf-token")
            if expected is None or provided != expected:
                return JSONResponse({"detail": "csrf_failed"}, status_code=403)
    return await call_next(request)
