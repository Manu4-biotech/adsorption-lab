"""Passwords, session tokens, rate limiting and the project access check."""
import time
import uuid
from collections import defaultdict, deque
from datetime import timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Project, ProjectMember, User, now

COOKIE = "adslab_session"
RANK = {"viewer": 1, "editor": 2, "owner": 3}
_hasher = PasswordHasher()
_DUMMY = _hasher.hash("not-a-real-password")


def hash_password(p: str) -> str:
    return _hasher.hash(p)


def verify_password(p: str, hashed: str | None) -> bool:
    """Runs a hash even when the account is unknown, so timing does not reveal it."""
    try:
        ok = _hasher.verify(hashed or _DUMMY, p)
        return ok and hashed is not None
    except VerificationError:
        return False


def make_token(user: User) -> str:
    s = get_settings()
    return jwt.encode(
        {"sub": str(user.id), "v": user.token_version, "exp": now() + timedelta(hours=s.access_token_hours)},
        s.secret_key, algorithm="HS256")


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(COOKIE)
    if not token:
        raise HTTPException(401, "Sign in to continue.")
    try:
        data = jwt.decode(token, get_settings().secret_key, algorithms=["HS256"])
        user = db.get(User, uuid.UUID(data["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Your session has expired. Sign in again.")
    if not user or not user.is_active or user.token_version != data.get("v"):
        raise HTTPException(401, "Your session has expired. Sign in again.")
    return user


def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Only an administrator can do this.")
    return user


class Access:
    """The signed-in user, the project, and the user's role in it."""
    def __init__(self, user: User, project: Project, role: str, db: Session):
        self.user, self.project, self.role, self.db = user, project, role, db
        self.pid = project.id


def require(role: str):
    def dep(pid: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)) -> Access:
        row = db.execute(
            select(Project, ProjectMember.role).join(ProjectMember, ProjectMember.project_id == Project.id)
            .where(Project.id == pid, ProjectMember.user_id == user.id)).first()
        # 404, not 403: do not confirm that someone else's project exists.
        if not row:
            raise HTTPException(404, "Project not found.")
        if RANK[row[1]] < RANK[role]:
            raise HTTPException(403, f"Your role in this project is {row[1]}; this needs {role} access.")
        return Access(user, row[0], row[1], db)
    return dep


viewer, editor, owner = require("viewer"), require("editor"), require("owner")


class RateLimiter:
    """Sliding window held in memory. With several API processes, use a shared store instead."""
    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)

    def check(self, key: str, limit: int, seconds: int = 60) -> None:
        q, t = self.hits[key], time.monotonic()
        while q and q[0] < t - seconds:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Too many attempts. Wait a minute and try again.")
        q.append(t)


limiter = RateLimiter()
