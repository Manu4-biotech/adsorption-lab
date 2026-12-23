"""Straightforward project records built on the shared CRUD router."""
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field
from sqlalchemy import select

from .. import models as M
from ..security import Access, editor, viewer
from ..services.crud import In, check_links, crud
from ..util import audit, get_scoped, to_dict

S = lambda n=200: Field("", max_length=n)  # noqa: E731
P = Field(None, gt=0)
N = Field(None, ge=0)


class PollutantIn(In):
    name: str = Field(min_length=1, max_length=200)
    chemical_form: str = S()
    molar_mass_g_mol: float | None = P
    notes: str = ""


class AdsorbentIn(In):
    name: str = Field(min_length=1, max_length=200)
    category: str = S(100)
    biomass: str = S()
    pyrolysis_temp_c: float | None = Field(None, ge=0, le=1500)
    activation: str = S()
    surface_area_m2_g: float | None = N
    pore_volume_cm3_g: float | None = N
    material_cost_per_kg: float | None = N
    preparation_cost_per_kg: float | None = N
    regeneration_efficiency_pct: float | None = Field(None, ge=0, le=100)
    sustainability_score: float | None = Field(None, ge=0, le=10)
    property_source: str = S(300)
    notes: str = ""


class BatchIn(In):
    adsorbent_id: uuid.UUID
    label: str = Field(min_length=1, max_length=100)
    prepared_on: date | None = None
    raw_mass_g: float | None = P
    product_mass_g: float | None = N
    notes: str = ""


class SampleIn(In):
    label: str = Field(min_length=1, max_length=100)
    batch_id: uuid.UUID | None = None
    description: str = ""


class CharacterizationIn(In):
    adsorbent_id: uuid.UUID
    sample_id: uuid.UUID | None = None
    technique: Literal["SEM", "EDX", "FTIR", "BET surface area", "Pore volume", "Pore size distribution", "CHNS", "XRD", "Zeta potential", "Point of zero charge", "TGA", "DSC"]
    stage: Literal["before", "after"] = "before"
    instrument: str = S()
    magnification: str = S(40)
    measurement_conditions: str = ""
    measured_on: date | None = None
    quantity: str = S(100)
    value: float | None = None
    unit: str = S(40)
    file_id: uuid.UUID | None = None
    interpretation: str = ""
    interpretation_basis: str = S(300)


class CalendarIn(In):
    title: str = Field(min_length=1, max_length=300)
    kind: Literal["task", "milestone", "meeting", "booking"] = "task"
    due_date: date
    done: bool = False
    experiment_id: uuid.UUID | None = None
    notes: str = ""


class InventoryIn(In):
    name: str = Field(min_length=1, max_length=200)
    cas_number: str = Field("", max_length=20, pattern=r"^$|^\d{2,7}-\d{2}-\d$")
    supplier: str = S()
    grade: str = S(100)
    lot: str = S(100)
    quantity: float = Field(ge=0)
    unit: Literal["g", "kg", "mg", "mL", "L", "bottle", "piece"]
    reorder_level: float | None = N
    location: str = S()
    hazards: str = S(300)
    opened_on: date | None = None
    expires_on: date | None = None


class NotebookIn(In):
    entry_date: date
    category: Literal["activity", "method change", "observation", "unexpected finding", "failure", "instrument issue", "supervisor feedback", "progress"] = "activity"
    title: str = Field(min_length=1, max_length=300)
    body: str = ""
    experiment_id: uuid.UUID | None = None
    file_id: uuid.UUID | None = None


class NotebookEdit(NotebookIn):
    reason: str = Field(min_length=3, max_length=500)


routers = [
    crud("pollutants", M.Pollutant, PollutantIn, ["name", "chemical_form"], "Pollutant", M.Pollutant.name),
    crud("adsorbents", M.Adsorbent, AdsorbentIn, ["name", "biomass", "category"], "Adsorbent", M.Adsorbent.name),
    crud("batches", M.AdsorbentBatch, BatchIn, ["label"], "Batch"),
    crud("samples", M.Sample, SampleIn, ["label", "description"], "Sample"),
    crud("characterizations", M.Characterization, CharacterizationIn, ["technique", "quantity", "instrument", "interpretation"], "Characterization record"),
    crud("calendar", M.CalendarItem, CalendarIn, ["title", "notes"], "Calendar item", M.CalendarItem.due_date),
    crud("inventory", M.InventoryItem, InventoryIn, ["name", "cas_number", "supplier", "location"], "Chemical", M.InventoryItem.name),
]

notebook = APIRouter(prefix="/projects/{pid}/notebook", tags=["notebook"])


@notebook.get("")
def entries(a: Access = Depends(viewer)):
    q = select(M.NotebookEntry, M.User.name).outerjoin(M.User, M.User.id == M.NotebookEntry.created_by).where(M.NotebookEntry.project_id == a.pid).order_by(M.NotebookEntry.entry_date.desc(), M.NotebookEntry.created_at.desc()).limit(1000)
    return [to_dict(e) | {"author": n} for e, n in a.db.execute(q)]


@notebook.post("", status_code=201)
def add(body: NotebookIn, a: Access = Depends(editor)):
    d = body.model_dump()
    check_links(a, d)
    e = M.NotebookEntry(project_id=a.pid, created_by=a.user.id, **d)
    a.db.add(e)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "notebook", e.id, title=e.title)
    a.db.commit()
    return to_dict(e)


@notebook.put("/{id}")
def revise(id: uuid.UUID, body: NotebookEdit, a: Access = Depends(editor)):
    """Keeps the previous text. Notebook entries cannot be deleted."""
    e = get_scoped(a.db, M.NotebookEntry, a.pid, id, "Notebook entry")
    d = body.model_dump()
    reason = d.pop("reason")
    check_links(a, d)
    a.db.add(M.NotebookRevision(entry_id=e.id, version=e.version, snapshot=to_dict(e), reason=reason, changed_by=a.user.id))
    for k, v in d.items():
        setattr(e, k, v)
    e.version += 1
    audit(a.db, a.user, a.pid, "revise", "notebook", e.id, title=e.title, reason=reason)
    a.db.commit()
    return to_dict(e)


@notebook.get("/{id}/history")
def history(id: uuid.UUID, a: Access = Depends(viewer)):
    get_scoped(a.db, M.NotebookEntry, a.pid, id, "Notebook entry")
    q = select(M.NotebookRevision, M.User.name).outerjoin(M.User, M.User.id == M.NotebookRevision.changed_by).where(M.NotebookRevision.entry_id == id).order_by(M.NotebookRevision.version.desc())
    return [to_dict(r) | {"changed_by_name": n} for r, n in a.db.execute(q)]


routers.append(notebook)
