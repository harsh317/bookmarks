# models.py

from sqlmodel import SQLModel, Field
from datetime import datetime, timezone


class BookmarkBase(SQLModel):
    """
    Shared fields between the database model and input validation model.
    Defining them here once prevents copy-paste between classes.
    """
    url:       str = Field(min_length=1)          # Must be non-empty
    title:     str = Field(min_length=1, max_length=200)
    tags:      str = Field(default="")            # Comma-separated, e.g. "python,tools,dev"


class Bookmark(BookmarkBase, table=True):
    """
    The actual database table. Inherits url, title, tags from BookmarkBase
    and adds the fields that only make sense at the database level.
    """
    id:         int | None = Field(default=None, primary_key=True)  # Auto-assigned by DB
    owner_id:   str        = Field(index=True)    # Auth0 user sub — indexed for fast filtering
    created_at: datetime   = Field(
        default_factory=lambda: datetime.now(timezone.utc)  # Set automatically on insert
    )


class BookmarkCreate(BookmarkBase):
    """
    Used to validate incoming form data.
    Doesn't inherit table=True — it's never written to the DB directly.
    FastAPI uses this to validate and parse the form POST body.
    """
    pass  # All fields come from BookmarkBase