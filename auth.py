# auth.py

import os
from authlib.integrations.starlette_client import OAuth
from starlette.requests import Request
from fastapi.responses import RedirectResponse
from dotenv import load_dotenv

load_dotenv()   # Load .env before reading os.getenv

# ── OAuth Client Setup ────────────────────────────────────────────────────────
# Authlib's OAuth client. We register Auth0 as a provider using their
# OpenID Connect discovery URL — this auto-configures all endpoints.

oauth = OAuth()

oauth.register(
    name="auth0",
    client_id=os.getenv("AUTH0_CLIENT_ID"),
    client_secret=os.getenv("AUTH0_CLIENT_SECRET"),
    # This URL tells authlib where Auth0's login, token, and userinfo endpoints are.
    # Auth0 hosts this as a standard OIDC discovery document.
    server_metadata_url=(
        f'https://{os.getenv("AUTH0_DOMAIN")}/.well-known/openid-configuration'
    ),
    client_kwargs={
        "scope": "openid profile email",  # Request basic profile info from Auth0
    },
)


# ── Session Helpers ───────────────────────────────────────────────────────────

def get_current_user(request: Request) -> dict | None:
    """
    Returns the user dict stored in the session, or None.
    Use this in routes that handle both authenticated and unauthenticated states.

    The session dict looks like:
        {"sub": "auth0|abc123", "name": "Jane Doe", "email": "jane@example.com"}
    """
    return request.session.get("user")


def require_user(request: Request) -> dict:
    """
    Returns the current user or raises an error.
    Use this in routes that must be protected — saves writing the None check every time.
    """
    user = get_current_user(request)
    if not user:
        raise PermissionError("Login required")
    return user


# ── Auth Route Handlers ───────────────────────────────────────────────────────
# These are functions, not FastAPI route decorators.
# The actual @app.get decorators live in main.py — keeping this file focused on auth logic.

async def login(request: Request):
    """Redirect the user to Auth0's login page."""
    redirect_uri = os.getenv("AUTH0_CALLBACK_URL")
    return await oauth.auth0.authorize_redirect(request, redirect_uri)


async def auth_callback(request: Request):
    """
    Auth0 redirects here after the user logs in.
    Exchange the authorization code for tokens, extract user info,
    save it to the session, redirect to dashboard.
    """
    # Exchange the code Auth0 sent us for an actual token
    token = await oauth.auth0.authorize_access_token(request)

    # The ID token is a JWT. authlib decodes it for us into a dict.
    user_info = token.get("userinfo")
    if not user_info:
        # If something went wrong with Auth0, fail gracefully
        return RedirectResponse("/")

    # Store only what we need — don't store the full token in the session
    request.session["user"] = {
        "sub":   user_info["sub"],             # Unique user ID — e.g. "auth0|64abc123"
        "name":  user_info.get("name", ""),
        "email": user_info.get("email", ""),
        "picture": user_info.get("picture", ""), # Profile photo URL from Google/GitHub login
    }
    return RedirectResponse("/dashboard")


async def logout(request: Request):
    """
    Two-step logout:
    1. Clear the local session cookie
    2. Hit Auth0's logout endpoint to clear their session too

    Step 2 is critical. Without it, the user clicks Login and gets
    silently re-authenticated without seeing a login form.
    Auth0 still remembers them.
    """
    request.session.clear()

    domain      = os.getenv("AUTH0_DOMAIN")
    client_id   = os.getenv("AUTH0_CLIENT_ID")
    return_to   = "http://localhost:8000"

    logout_url = (
        f"https://{domain}/v2/logout"
        f"?returnTo={return_to}"
        f"&client_id={client_id}"
    )
    return RedirectResponse(logout_url)
