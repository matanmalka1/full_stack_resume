"""The one cookie that carries a session (architecture §18.4).

`__Host-` binds it to this origin: `Secure`, `Path=/`, and no `Domain`. The token is
never in a response body.

Chromium and Firefox treat `http://localhost` as secure and keep a `Secure` cookie
there, but Safari (WebKit, iOS included) drops it, and no browser keeps one on a plain
`http://` LAN address (`./scripts/dev.sh --mobile`). So a development instance - one
with a plain-`http://` dev origin and no public HTTPS origin - sets `cv_session`
without `Secure` instead. Production never has a dev origin, so it always gets the
`__Host-` cookie.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request, Response

from ..application.accounts import SessionGrant, UserView
from ..application.actor import Actor
from .dependencies import Services, get_services
from .services import ApiLimits

SESSION_COOKIE = "__Host-cv_session"
#: The development name: `__Host-` requires `Secure`, which plain http cannot keep.
DEV_SESSION_COOKIE = "cv_session"


def _is_plain_http_dev(limits: ApiLimits) -> bool:
    return (
        limits.public_origin is None
        and limits.dev_origin is not None
        and limits.dev_origin.startswith("http://")
    )


def session_cookie_name(limits: ApiLimits) -> str:
    return DEV_SESSION_COOKIE if _is_plain_http_dev(limits) else SESSION_COOKIE


def _session_token(request: Request) -> str | None:
    """The cookie's value, or None: a missing session is the service's 401, not a 422."""
    return request.cookies.get(session_cookie_name(get_services(request).limits))


SessionToken = Annotated[str | None, Depends(_session_token)]


def set_session_cookie(response: Response, grant: SessionGrant, limits: ApiLimits) -> None:
    response.set_cookie(
        session_cookie_name(limits),
        grant.token,
        expires=datetime.fromisoformat(grant.expires_at),
        path="/",
        secure=not _is_plain_http_dev(limits),
        httponly=True,
        samesite="lax",
    )


def clear_session_cookie(response: Response, limits: ApiLimits) -> None:
    response.delete_cookie(
        session_cookie_name(limits),
        path="/",
        secure=not _is_plain_http_dev(limits),
        httponly=True,
        samesite="lax",
    )


def require_session(services: Services, token: SessionToken) -> UserView:
    """Every route but sign-in and health: a valid session or `401 AUTHENTICATION_REQUIRED`."""
    return services.accounts.current_user(token)


def current_actor(user: Annotated[UserView, Depends(require_session)]) -> Actor:
    """Who the request acts for. FastAPI resolves `require_session` once per request, so
    the router-level check and this share one session lookup."""
    return Actor(user_id=user.id)


#: The signed-in user a route passes to every service call (architecture §18.3).
CurrentActor = Annotated[Actor, Depends(current_actor)]
