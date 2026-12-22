from pydantic import BaseModel


class Comment(BaseModel):
    body: str
    author: str | None = None
    created_at: str | None = None


class Issue(BaseModel):
    title: str
    description: str
    status: str
    priority: str = "Medium"
    labels: list[str] = []
    due_date: str | None = None
    assignee: str | None = None
    is_protected: bool = False
    # These are set by the server, not the client.
    owner_id: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class IssueUpdate(BaseModel):
    # Only what the edit form can change; anything else in the request is
    # ignored. Leaving out is_protected means a regular user can't unprotect
    # their own issue to get around the admin-only delete rule, and leaving
    # out owner_id means they can't move it into someone else's list.
    title: str | None = None
    description: str | None = None
    status: str | None = None
    priority: str | None = None
    labels: list[str] | None = None
    due_date: str | None = None
    assignee: str | None = None


class CommentCreate(BaseModel):
    body: str
