import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import func, select

from ..models import CalendarItem, Experiment, ExperimentCondition, ExperimentRevision, Measurement, Project, User, now
from ..science import doe
from ..security import Access, editor, viewer
from ..services.crud import In, check_links, commit
from ..util import audit, get_scoped, to_dict

router = APIRouter(prefix="/projects/{pid}/experiments", tags=["experiments"])
KINDS = ("batch", "ph_optimization", "dosage_optimization", "contact_time", "initial_concentration", "temperature", "pyrolysis_temperature", "single_pollutant",
         "multi_pollutant", "adsorbent_comparison", "regeneration", "designed", "validation")


class Conditions(In):
    pollutant_id: uuid.UUID | None = None
    c0_mg_l: float | None = Field(None, gt=0)
    dosage_g_l: float | None = Field(None, gt=0)
    volume_ml: float | None = Field(None, gt=0)
    ph: float | None = Field(None, ge=0, le=14)
    contact_time_min: float | None = Field(None, gt=0)
    temperature_c: float | None = Field(None, ge=0, le=100)
    agitation_rpm: float | None = Field(None, ge=0)
    particle_size_um: str = Field("", max_length=60)
    pyrolysis_temp_c: float | None = Field(None, ge=0, le=1500)
    electrolyte: str = Field("", max_length=200)
    competing_ions: str = Field("", max_length=300)
    cycle: int | None = Field(None, ge=1)


class ExperimentIn(In):
    title: str = Field(min_length=1, max_length=300)
    kind: Literal[KINDS] = "batch"
    objective: str = ""
    method: str = ""
    analytical_technique: str = Field("", max_length=200)
    status: Literal["planned", "running", "complete", "failed", "archived"] = "planned"
    planned_date: date | None = None
    replicates: int = Field(3, ge=1, le=50)
    controls: str = ""
    is_template: bool = False
    adsorbent_id: uuid.UUID | None = None
    prediction_id: uuid.UUID | None = None
    design: dict | None = None
    conditions: Conditions = Conditions()


def out(e: Experiment) -> dict:
    return to_dict(e) | {"conditions": to_dict(e.conditions, exclude=("experiment_id",)) if e.conditions else {}}


def next_code(a: Access, template=False) -> str:
    """Row lock on the project, so two people cannot receive the same ID."""
    p = a.db.scalar(select(Project).where(Project.id == a.pid).with_for_update().execution_options(populate_existing=True))
    p.experiment_seq += 1
    return f"{p.code}-{'T' if template else now().year}-{p.experiment_seq:04d}"


def make(a: Access, d: dict) -> Experiment:
    d = dict(d)
    c = d.pop("conditions")
    check_links(a, d), check_links(a, c)
    e = Experiment(project_id=a.pid, created_by=a.user.id, code=next_code(a, d["is_template"]), **d, conditions=ExperimentCondition(**c))
    a.db.add(e)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "experiment", e.id, code=e.code)
    return e


@router.get("")
def list_(template: bool = False, a: Access = Depends(viewer)):
    n = dict(a.db.execute(select(Measurement.experiment_id, func.count()).where(Measurement.project_id == a.pid, Measurement.superseded_by.is_(None)).group_by(Measurement.experiment_id)).all())
    return [out(e) | {"n_measurements": n.get(e.id, 0)} for e in a.db.scalars(select(Experiment).where(Experiment.project_id == a.pid, Experiment.is_template == template).order_by(Experiment.created_at.desc()))]


@router.post("", status_code=201)
def create(body: ExperimentIn, a: Access = Depends(editor)):
    e = make(a, body.model_dump())
    a.db.commit()
    return out(e)


@router.get("/{id}")
def get(id: uuid.UUID, a: Access = Depends(viewer)):
    return out(get_scoped(a.db, Experiment, a.pid, id, "Experiment"))


@router.put("/{id}")
def update(id: uuid.UUID, body: ExperimentIn, a: Access = Depends(editor)):
    e = get_scoped(a.db, Experiment, a.pid, id, "Experiment")
    d = body.model_dump(exclude_unset=True)
    c = d.pop("conditions", None)
    check_links(a, d), check_links(a, c or {})
    a.db.add(ExperimentRevision(experiment_id=e.id, version=e.version, snapshot=out(e), changed_by=a.user.id))
    for k, v in d.items():
        setattr(e, k, v)
    for k, v in (c or {}).items():
        setattr(e.conditions, k, v)
    e.version += 1
    audit(a.db, a.user, a.pid, "update", "experiment", e.id, code=e.code, fields=sorted([*d, *(c or {})]))
    a.db.commit()
    return out(e)


@router.delete("/{id}", status_code=204)
def remove(id: uuid.UUID, a: Access = Depends(editor)):
    e = get_scoped(a.db, Experiment, a.pid, id, "Experiment")
    audit(a.db, a.user, a.pid, "delete", "experiment", id, code=e.code)
    a.db.delete(e)
    commit(a.db, "This experiment has measurements or results. Archive it instead, so the record is kept.")


@router.get("/{id}/history")
def history(id: uuid.UUID, a: Access = Depends(viewer)):
    get_scoped(a.db, Experiment, a.pid, id, "Experiment")
    return [to_dict(r) | {"changed_by_name": n} for r, n in a.db.execute(select(ExperimentRevision, User.name).outerjoin(User, User.id == ExperimentRevision.changed_by).where(ExperimentRevision.experiment_id == id).order_by(ExperimentRevision.version.desc()))]


class CopyIn(In):
    as_template: bool = False
    title: str = Field("", max_length=300)


@router.post("/{id}/copy", status_code=201)
def copy(id: uuid.UUID, body: CopyIn, a: Access = Depends(editor)):
    e = get_scoped(a.db, Experiment, a.pid, id, "Experiment")
    d = {k: getattr(e, k) for k in ("title", "kind", "objective", "method", "analytical_technique", "replicates", "controls", "adsorbent_id", "design")}
    d |= {"title": body.title or e.title, "is_template": body.as_template, "status": "planned", "conditions": {k: getattr(e.conditions, k) for k in Conditions.model_fields}}
    n = make(a, d)
    a.db.commit()
    return out(n)


# ---- designed experiments --------------------------------------------------
class Factor(In):
    name: str = Field(min_length=1, max_length=60)
    unit: str = Field("", max_length=20)
    low: float = 0
    high: float = 0
    levels: list[float] | None = Field(None, max_length=10)


class DesignIn(In):
    kind: Literal["factorial", "levels", "ccd", "bbd"]
    factors: list[Factor] = Field(min_length=2, max_length=6)
    centre: int = Field(3, ge=0, le=12)
    alpha: Literal["rotatable", "face"] = "rotatable"
    replicates: int = Field(1, ge=1, le=5)
    seed: int = Field(1, ge=0, le=10 ** 6)


@router.post("/design/preview")
def design(body: DesignIn, a: Access = Depends(viewer)):
    d = body.model_dump()
    return doe.generate(**d)


class ScheduleIn(In):
    due_date: date


@router.post("/{id}/schedule", status_code=201)
def schedule(id: uuid.UUID, body: ScheduleIn, a: Access = Depends(editor)):
    e = get_scoped(a.db, Experiment, a.pid, id, "Experiment")
    e.planned_date = body.due_date
    c = a.db.scalar(select(CalendarItem).where(CalendarItem.experiment_id == e.id, CalendarItem.kind == "booking")) or CalendarItem(project_id=a.pid, created_by=a.user.id, experiment_id=e.id, kind="booking", title=f"{e.code}: {e.title}"[:300])
    c.due_date = body.due_date
    a.db.add(c)
    a.db.commit()
    return to_dict(c)
