# main.py

import os
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from sqlmodel import Session, select
from dotenv import load_dotenv

from models import Bookmark, BookmarkCreate
from database import create_db_and_tables, get_session
from auth import oauth, get_current_user, require_user, login, auth_callback, logout

load_dotenv()

# ── App Initialization ────────────────────────────────────────────────────────
app = FastAPI(title="Bookmark Manager")

# Session middleware — must be added before any route that uses request.session
# The secret_key signs the cookie. If it changes, all existing sessions are invalidated.
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("APP_SECRET_KEY")
)

# Serve files from /static at the /static URL path
app.mount("/static", StaticFiles(directory="static"), name="static")

# Jinja2 templates — FastAPI will look for .html files in the /templates folder
templates = Jinja2Templates(directory="templates")


# ── Startup ───────────────────────────────────────────────────────────────────
@app.on_event("startup")
def on_startup():
    """
    Runs once when the server starts.
    Creates database tables if they don't exist yet.
    Safe to call on every restart — won't drop existing data.
    """
    create_db_and_tables()

    # ── Page Routes ───────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    """
    Root route — redirect based on login state.
    Logged in → dashboard. Not logged in → login page.
    """
    user = get_current_user(request)
    if user:
        return RedirectResponse("/dashboard")
    return templates.TemplateResponse("login.html", {"request": request})


@app.get("/dashboard", response_class=HTMLResponse)
async def dashboard(
    request: Request,
    session: Session = Depends(get_session)
):
    """
    Main app page. Only accessible when logged in.
    Loads the user's bookmarks and renders the full dashboard.
    """
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/")

    # Fetch this user's bookmarks, newest first
    bookmarks = session.exec(
        select(Bookmark)
        .where(Bookmark.owner_id == user["sub"])   # Filter by current user only
        .order_by(Bookmark.created_at.desc())      # Newest at the top
    ).all()

    return templates.TemplateResponse("dashboard.html", {
        "request":   request,
        "user":      user,
        "bookmarks": bookmarks,
    })


# ── Auth Routes ───────────────────────────────────────────────────────────────
# These just delegate to the functions in auth.py

@app.get("/auth/login")
async def auth_login(request: Request):
    return await login(request)

@app.get("/auth/callback")
async def auth_callback_route(request: Request):
    return await auth_callback(request)

@app.get("/auth/logout")
async def auth_logout(request: Request):
    return await logout(request)

# ── HTMX Routes ───────────────────────────────────────────────────────────────

@app.post("/bookmarks", response_class=HTMLResponse)
async def create_bookmark(
    request: Request,
    url:   str = Form(...),      # Form(...) means required — 400 if missing
    title: str = Form(...),
    tags:  str = Form(""),       # Optional — default to empty string
    session: Session = Depends(get_session)
):
    """
    Creates a new bookmark. Called by HTMX when the user submits the add form.
    Returns the updated bookmark list so HTMX can swap it into the page.
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    # Validate with BookmarkCreate (Pydantic runs min_length checks here)
    bookmark_data = BookmarkCreate(url=url, title=title, tags=tags)

    # Create the DB model with the owner tied to this user
    bookmark = Bookmark(
        **bookmark_data.model_dump(),
        owner_id=user["sub"]     # Tie to current user's Auth0 ID
    )
    session.add(bookmark)
    session.commit()
    session.refresh(bookmark)    # Reload from DB to get the auto-assigned id and created_at

    # Return the updated full list so HTMX can replace the list in the DOM
    bookmarks = session.exec(
        select(Bookmark)
        .where(Bookmark.owner_id == user["sub"])
        .order_by(Bookmark.created_at.desc())
    ).all()

    return templates.TemplateResponse("partials/bookmark_list.html", {
        "request":   request,
        "bookmarks": bookmarks,
    })


@app.delete("/bookmarks/{bookmark_id}", response_class=HTMLResponse)
async def delete_bookmark(
    bookmark_id: int,
    request: Request,
    session: Session = Depends(get_session)
):
    """
    Deletes a bookmark. Returns an empty response — HTMX removes the element.
    Note: In HTMX 2.0, DELETE requests send params as query params, not form body.
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    bookmark = session.get(Bookmark, bookmark_id)

    if not bookmark:
        raise HTTPException(status_code=404, detail="Not found")

    # Critical security check: verify the bookmark belongs to this user.
    # Without this, any logged-in user could delete anyone else's bookmarks
    # by guessing the bookmark_id.
    if bookmark.owner_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Forbidden")

    session.delete(bookmark)
    session.commit()

    # Return empty — HTMX swaps this into the bookmark's div, making it disappear
    return HTMLResponse("")


@app.get("/bookmarks/search", response_class=HTMLResponse)
async def search_bookmarks(
    request: Request,
    q: str = "",                 # Query param: ?q=search+term
    session: Session = Depends(get_session)
):
    """
    Live search — called by HTMX on every keypress in the search box.
    Returns filtered bookmark list. Empty query returns all bookmarks.
    This is the killer HTMX feature — instant search with zero JavaScript.
    """
    user = get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")

    query = select(Bookmark).where(Bookmark.owner_id == user["sub"])

    if q.strip():
        # SQLite LIKE search — case-insensitive, searches title and tags
        # In production with PostgreSQL, use full-text search (tsvector) for better results
        search_term = f"%{q.strip()}%"
        query = query.where(
            (Bookmark.title.ilike(search_term)) |  # Match title OR
            (Bookmark.tags.ilike(search_term))     # Match tags
        )

    query = query.order_by(Bookmark.created_at.desc())
    bookmarks = session.exec(query).all()

    return templates.TemplateResponse("partials/bookmark_list.html", {
        "request":   request,
        "bookmarks": bookmarks,
        "query":     q,
    })