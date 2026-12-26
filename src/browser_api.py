"""Browser-only same-origin login and rotating HttpOnly session cookies."""

import os
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response

from src.auth_api import Database, Login, Principal, end_session, source
from src.services import security
from src.services.approval_policy import Forbidden


def browser(request: Request, x_resolve_tab: Annotated[str, Header(pattern=r"^[a-f0-9]{32}$")]):
    origin = os.getenv("RESOLVE_BROWSER_ORIGIN", "http://127.0.0.1:5173")
    if (
        request.headers.get("origin") != origin
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        or (
            not origin.startswith("https://")
            and (
                os.getenv("RESOLVE_ENV") == "production"
                or not origin.startswith("http://127.0.0.1:")
            )
        )
    ):
        raise Forbidden("Sign-in is blocked from this origin. Open the configured dashboard URL.")
    return "resolve_refresh_" + x_resolve_tab


CookieName = Annotated[str, Depends(browser)]
router = APIRouter(prefix="/v1/browser", tags=["Dashboard session"])
COOKIE_PATH = "/api/v1/browser"


def issue(response, name, tokens):
    response.set_cookie(
        name,
        tokens["refresh_token"],
        httponly=True,
        secure=os.getenv("RESOLVE_BROWSER_ORIGIN", "").startswith("https://"),
        samesite="strict",
        path=COOKIE_PATH,
        max_age=security.setting("SESSION_SECONDS", 604800, 60, 2592000),
    )
    return {"access_token": tokens["access_token"], "expires_in": tokens["expires_in"]}


@router.post("/login")
def login(request: Request, response: Response, db: Database, name: CookieName, body: Login):
    return issue(
        response,
        name,
        security.login(
            db, body.email, body.password.get_secret_value(), body.tenant_id, source(request)
        ),
    )


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Database, name: CookieName):
    raw = request.cookies.get(name)
    if not raw:
        raise security.Unauthorized()
    return issue(response, name, security.refresh(db, raw, source(request)))


@router.post("/logout")
def logout(
    response: Response, db: Database, name: CookieName, actor: Principal, everywhere: bool = False
):
    result = end_session(
        db,
        actor,
        "logout.all" if everywhere else "logout",
        None if everywhere else actor.session_id,
    )
    response.delete_cookie(name, path=COOKIE_PATH, httponly=True, samesite="strict")
    return result
