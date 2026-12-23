import re
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import EmailStr, Field, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (Adsorbent, AuditLog, CalendarItem, Calculation, Experiment, InventoryItem, LiteratureValue, Measurement, MLModel, NotebookEntry, Notification, Paper,
                      Prediction, Project, ProjectMember, TrainingRun, User, Validation)
from ..security import Access, current_user, editor, owner, viewer
from ..services.crud import In
from ..util import audit, to_dict

router = APIRouter(tags=["projects"])


class ProjectIn(In):
    title: str = Field(min_length=1, max_length=300)
    code: str = Field("", max_length=12)
    objective: str = ""
    hypothesis: str = ""
    background: str = ""
    domain: str = Field("", max_length=200)
    methodology: str = ""
    conclusions: str = ""
    principal_investigator: str = Field("", max_length=200)
    start_date: date | None = None
    target_date: date | None = None
    status: Literal["planning", "active", "paused", "complete", "archived"] = "active"

    @model_validator(mode="after")
    def dates(self):
        if self.start_date and self.target_date and self.target_date < self.start_date:
            raise ValueError("The target date is before the start date.")
        return self


@router.get("/projects")
def list_projects(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [to_dict(p) | {"role": r} for p, r in db.execute(select(Project, ProjectMember.role).join(ProjectMember, ProjectMember.project_id == Project.id)
                                                            .where(ProjectMember.user_id == u.id).order_by(Project.updated_at.desc()))]


@router.post("/projects", status_code=201)
def create(body: ProjectIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    d = body.model_dump()
    code = re.sub(r"[^A-Z0-9]", "", d["code"].upper()) or "".join(w[0] for w in re.findall(r"[A-Za-z0-9]+", d["title"]))[:4].upper() or "PRJ"
    p = Project(**{**d, "code": code[:12]}, owner_id=u.id)
    db.add(p)
    db.flush()
    db.add(ProjectMember(project_id=p.id, user_id=u.id, role="owner"))
    audit(db, u, p.id, "create", "project", p.id)
    db.commit()
    return to_dict(p) | {"role": "owner"}


@router.get("/projects/{pid}")
def get(a: Access = Depends(viewer)):
    return to_dict(a.project) | {"role": a.role}


@router.patch("/projects/{pid}")
def update(body: ProjectIn, a: Access = Depends(editor)):
    before = to_dict(a.project)
    d = body.model_dump(exclude_unset=True)
    d.pop("code", None)  # experiment IDs already use it
    for k, v in d.items():
        setattr(a.project, k, v)
    audit(a.db, a.user, a.pid, "update", "project", a.pid, before={k: before[k] for k in d})
    a.db.commit()
    return to_dict(a.project) | {"role": a.role}


class Confirm(In):
    title: str


@router.post("/projects/{pid}/delete", status_code=204)
def delete(body: Confirm, a: Access = Depends(owner)):
    if body.title != a.project.title:
        raise HTTPException(422, "Type the exact project title to delete it.")
    if a.db.scalar(select(func.count()).select_from(Measurement).where(Measurement.project_id == a.pid)):
        raise HTTPException(409, "This project holds raw measurements, so it can only be archived.")
    audit(a.db, a.user, None, "delete", "project", a.pid, title=a.project.title)
    from sqlalchemy import text
    from ..db import Base
    # Remove dependants first; every scoped table carries project_id.
    for t in reversed(Base.metadata.sorted_tables):
        if "project_id" in t.c and t.name not in ("audit_logs",):
            if t.name == "experiments":
                a.db.execute(text("update experiments set prediction_id = null where project_id = :p"), {"p": a.pid})
            a.db.execute(t.delete().where(t.c.project_id == a.pid))
    a.db.execute(Project.__table__.delete().where(Project.id == a.pid))
    a.db.commit()


# ---- members ---------------------------------------------------------------
class MemberIn(In):
    email: EmailStr
    role: Literal["owner", "editor", "viewer"] = "viewer"


@router.get("/projects/{pid}/members")
def members(a: Access = Depends(viewer)):
    return [{"id": str(m.id), "user_id": str(u.id), "name": u.name, "email": u.email, "role": m.role}
            for m, u in a.db.execute(select(ProjectMember, User).join(User, User.id == ProjectMember.user_id).where(ProjectMember.project_id == a.pid).order_by(ProjectMember.created_at))]


@router.post("/projects/{pid}/members", status_code=201)
def add_member(body: MemberIn, a: Access = Depends(owner)):
    u = a.db.scalar(select(User).where(User.email == body.email.lower(), User.is_active))
    if not u:
        raise HTTPException(404, "No active account uses this email. Ask them to register first.")
    m = a.db.scalar(select(ProjectMember).where(ProjectMember.project_id == a.pid, ProjectMember.user_id == u.id))
    if m:
        if m.role == "owner" and body.role != "owner":
            _last_owner(a)
        m.role = body.role
    else:
        a.db.add(ProjectMember(project_id=a.pid, user_id=u.id, role=body.role))
        a.db.add(Notification(user_id=u.id, project_id=a.pid, message=f"{a.user.name} added you to {a.project.title} as {body.role}.", href="/projects"))
    audit(a.db, a.user, a.pid, "set_role", "member", u.id, role=body.role)
    a.db.commit()
    return {"ok": True}


def _last_owner(a):
    if a.db.scalar(select(func.count()).select_from(ProjectMember).where(ProjectMember.project_id == a.pid, ProjectMember.role == "owner")) < 2:
        raise HTTPException(422, "A project needs at least one owner.")


@router.delete("/projects/{pid}/members/{mid}", status_code=204)
def remove_member(mid: uuid.UUID, a: Access = Depends(owner)):
    m = a.db.get(ProjectMember, mid)
    if not m or m.project_id != a.pid:
        raise HTTPException(404, "Member not found.")
    if m.role == "owner":
        _last_owner(a)
    audit(a.db, a.user, a.pid, "remove", "member", m.user_id)
    a.db.delete(m)
    a.db.commit()


# ---- dashboard, search, audit, notifications ------------------------------
def _count(a, model, *where):
    return a.db.scalar(select(func.count()).select_from(model).where(model.project_id == a.pid, *where))


@router.get("/projects/{pid}/dashboard")
def dashboard(a: Access = Depends(viewer)):
    db, today = a.db, date.today()
    st = dict(db.execute(select(Experiment.status, func.count()).where(Experiment.project_id == a.pid, Experiment.is_template.is_(False)).group_by(Experiment.status)).all())
    labels = dict(db.execute(select(Measurement.label, func.count()).where(Measurement.project_id == a.pid, Measurement.superseded_by.is_(None)).group_by(Measurement.label)).all())
    labels["prediction"] = _count(a, Prediction)
    has = select(Measurement.experiment_id).where(Measurement.project_id == a.pid)
    att = []
    for e in db.scalars(select(Experiment).where(Experiment.project_id == a.pid, Experiment.is_template.is_(False), Experiment.status.in_(("running", "complete")), Experiment.id.not_in(has)).limit(5)):
        att.append({"text": f"{e.code} is {e.status} but has no measurements", "href": "/data"})
    for e in db.scalars(select(Experiment).where(Experiment.project_id == a.pid, Experiment.is_template.is_(False), Experiment.status == "planned", Experiment.planned_date < today).limit(5)):
        att.append({"text": f"{e.code} was planned for {e.planned_date:%d %b} and has not started", "href": "/experiments"})
    n = _count(a, Measurement, func.jsonb_array_length(Measurement.flags) > 0, Measurement.superseded_by.is_(None))
    if n:
        att.append({"text": f"{n} measurement(s) carry a data-quality flag", "href": "/data"})
    n = _count(a, LiteratureValue, LiteratureValue.status == "candidate")
    if n:
        att.append({"text": f"{n} extracted literature value(s) need checking", "href": "/literature"})
    n = _count(a, Validation, Validation.status == "unreviewed")
    if n:
        att.append({"text": f"{n} validation result(s) need review", "href": "/validation"})
    for i in db.scalars(select(InventoryItem).where(InventoryItem.project_id == a.pid, or_(InventoryItem.quantity <= InventoryItem.reorder_level, InventoryItem.expires_on <= today)).limit(5)):
        att.append({"text": f"{i.name} is {'past its expiry date' if i.expires_on and i.expires_on <= today else 'at or below its reorder level'}", "href": "/inventory"})
    cal = list(db.scalars(select(CalendarItem).where(CalendarItem.project_id == a.pid, CalendarItem.done.is_(False)).order_by(CalendarItem.due_date).limit(6)))
    names = {u.id: u.name for u in db.scalars(select(User).join(ProjectMember, ProjectMember.user_id == User.id).where(ProjectMember.project_id == a.pid))}
    acts = [{"at": l.at.isoformat(), "user": names.get(l.user_id, "Former member"), "action": l.action, "entity": l.entity, "detail": l.detail.get("code") or l.detail.get("title") or ""} for l in db.scalars(select(AuditLog).where(AuditLog.project_id == a.pid).order_by(AuditLog.at.desc()).limit(10))]
    total, done = _count(a, CalendarItem), _count(a, CalendarItem, CalendarItem.done.is_(True))
    latest = [{"id": str(c.id), "kind": c.kind, "title": c.title, "label": c.label, "at": c.created_at.isoformat(),
               "best": ((c.outputs.get("comparison") or {}).get("rows") or [{}])[0].get("name")} for c in db.scalars(select(Calculation).where(Calculation.project_id == a.pid, Calculation.kind.in_(("isotherm", "kinetics", "thermodynamics", "statistics", "rsm"))).order_by(Calculation.created_at.desc()).limit(5))]
    return {"experiments": st, "measurements": labels, "attention": att, "upcoming": [to_dict(c) for c in cal], "activity": acts, "analyses": latest, "tasks": {"total": total, "done": done},
            "counts": {"papers": _count(a, Paper), "adsorbents": _count(a, Adsorbent), "models": _count(a, MLModel), "training": _count(a, TrainingRun, TrainingRun.status.in_(("queued", "running"))), "notebook": _count(a, NotebookEntry)}}


@router.get("/projects/{pid}/search")
def search(q: str, a: Access = Depends(viewer)):
    q = q.strip()
    if len(q) < 2:
        return []
    like, out = "%" + q.replace("%", r"\%").replace("_", r"\_") + "%", []
    for model, cols, href, kind, label in [
        (Experiment, ("code", "title", "objective"), "/experiments", "Experiment", lambda o: f"{o.code} {o.title}"), (Paper, ("title", "doi", "journal", "abstract"), "/literature", "Paper", lambda o: o.title),
        (Adsorbent, ("name", "biomass"), "/materials", "Adsorbent", lambda o: o.name), (NotebookEntry, ("title", "body"), "/notebook", "Notebook", lambda o: o.title),
        (InventoryItem, ("name", "cas_number"), "/inventory", "Chemical", lambda o: o.name), (CalendarItem, ("title",), "/calendar", "Calendar", lambda o: o.title)]:
        for o in a.db.scalars(select(model).where(model.project_id == a.pid, or_(*[getattr(model, c).ilike(like) for c in cols])).limit(6)):
            out.append({"kind": kind, "label": label(o), "href": href, "id": str(o.id)})
    return out


@router.get("/projects/{pid}/audit")
def audit_log(limit: int = 200, a: Access = Depends(viewer)):
    return [to_dict(l) | {"user": n or "Unknown"} for l, n in a.db.execute(select(AuditLog, User.name).outerjoin(User, User.id == AuditLog.user_id).where(AuditLog.project_id == a.pid).order_by(AuditLog.at.desc()).limit(min(max(limit, 1), 1000)))]


@router.get("/notifications")
def notifications(u: User = Depends(current_user), db: Session = Depends(get_db)):
    return [to_dict(n) for n in db.scalars(select(Notification).where(Notification.user_id == u.id).order_by(Notification.created_at.desc()).limit(30))]


@router.post("/notifications/read", status_code=204)
def read_all(u: User = Depends(current_user), db: Session = Depends(get_db)):
    for n in db.scalars(select(Notification).where(Notification.user_id == u.id, Notification.read.is_(False))):
        n.read = True
    db.commit()
