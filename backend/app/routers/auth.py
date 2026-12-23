import hmac
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Organization, User
from ..security import COOKIE, admin_user, current_user, hash_password, limiter, make_token, verify_password
from ..services.crud import In
from ..util import audit

router = APIRouter(tags=["auth"])


class Register(In):
    email: EmailStr
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=10, max_length=200)
    organization: str = Field("", max_length=200)
    signup_code: str = Field("", max_length=200)


class Login(In):
    email: EmailStr
    password: str = Field(max_length=200)


class Profile(In):
    name: str = Field(min_length=1, max_length=200)


class PasswordChange(In):
    current: str
    new: str = Field(min_length=10, max_length=200)


def out(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "name": u.name, "is_admin": u.is_admin, "is_active": u.is_active}


def _cookie(res: Response, u: User) -> None:
    s = get_settings()
    res.set_cookie(COOKIE, make_token(u), max_age=s.access_token_hours * 3600, httponly=True, samesite="lax", secure=s.environment == "production", path="/")


def _ip(r: Request) -> str:
    return r.client.host if r.client else "?"


@router.get("/auth/config")
def config():
    return {"signup_code_required": bool(get_settings().signup_code)}


@router.post("/auth/register", status_code=201)
def register(body: Register, request: Request, res: Response, db: Session = Depends(get_db)):
    limiter.check("reg:" + _ip(request), get_settings().login_attempts_per_minute)
    code = get_settings().signup_code
    if code and not hmac.compare_digest(body.signup_code.encode(), code.encode()):
        raise HTTPException(403, "The sign-up code is incorrect. Ask the person who runs this site.")
    email = body.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    # The first account administers the installation.
    db.execute(func.pg_advisory_xact_lock(7201).select())
    first = db.scalar(select(func.count()).select_from(User)) == 0
    org = None
    if body.organization:
        org = Organization(name=body.organization)  # never joined by name: a matching name proves nothing
        db.add(org)
        db.flush()
    u = User(email=email, name=body.name, password_hash=hash_password(body.password), is_admin=first, organization_id=org.id if org else None)
    db.add(u)
    db.flush()
    audit(db, u, None, "register", "user", u.id)
    db.commit()
    _cookie(res, u)
    return out(u)


@router.post("/auth/login")
def login(body: Login, request: Request, res: Response, db: Session = Depends(get_db)):
    n = get_settings().login_attempts_per_minute
    limiter.check("ip:" + _ip(request), n * 3)
    limiter.check("acct:" + body.email.lower(), n)
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not verify_password(body.password, u.password_hash if u else None) or not u.is_active:
        raise HTTPException(401, "Email or password is incorrect.")
    audit(db, u, None, "login", "user", u.id)
    db.commit()
    _cookie(res, u)
    return out(u)


@router.post("/auth/logout", status_code=204)
def logout(res: Response, u: User = Depends(current_user), db: Session = Depends(get_db)):
    u.token_version += 1  # ends every session, including copied cookies
    db.commit()
    res.delete_cookie(COOKIE, path="/")


@router.get("/auth/me")
def me(u: User = Depends(current_user)):
    return out(u)


@router.patch("/auth/me")
def update_me(body: Profile, u: User = Depends(current_user), db: Session = Depends(get_db)):
    u.name = body.name
    db.commit()
    return out(u)


@router.post("/auth/password", status_code=204)
def change_password(body: PasswordChange, res: Response, u: User = Depends(current_user), db: Session = Depends(get_db)):
    limiter.check("pw:" + str(u.id), get_settings().login_attempts_per_minute)
    if not verify_password(body.current, u.password_hash):
        raise HTTPException(422, "The current password is incorrect.")
    u.password_hash = hash_password(body.new)
    u.token_version += 1
    audit(db, u, None, "change_password", "user", u.id)
    db.commit()
    _cookie(res, u)


@router.get("/admin/users")
def users(_: User = Depends(admin_user), db: Session = Depends(get_db)):
    return [out(u) for u in db.scalars(select(User).order_by(User.created_at))]


class UserFlags(In):
    is_active: bool | None = None
    is_admin: bool | None = None


@router.patch("/admin/users/{id}")
def set_user(id: uuid.UUID, body: UserFlags, me_: User = Depends(admin_user), db: Session = Depends(get_db)):
    u = db.get(User, id)
    if not u:
        raise HTTPException(404, "User not found.")
    if u.id == me_.id:
        raise HTTPException(422, "You cannot change your own administrator or active status.")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(u, k, v)
    if body.is_active is False:
        u.token_version += 1
    audit(db, me_, None, "update", "user", u.id, **body.model_dump(exclude_none=True))
    db.commit()
    return out(u)
