import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import Field
from sqlalchemy import func, or_, select

from ..models import AssistantMessage, LiteratureValue, Paper, PaperPage, Report
from ..security import Access, editor, limiter, viewer
from ..services import assistant, literature, reports, storage as st
from ..services.crud import In, commit, crud
from ..util import audit, get_scoped, to_dict

router = APIRouter(prefix="/projects/{pid}", tags=["literature"])


class Author(In):
    family: str = Field(min_length=1, max_length=100)
    given: str = Field("", max_length=100)


class PaperIn(In):
    title: str = Field(min_length=1, max_length=600)
    authors: list[Author] = Field([], max_length=200)
    journal: str = Field("", max_length=300)
    year: int | None = Field(None, ge=1800, le=2100)
    volume: str = Field("", max_length=30)
    issue: str = Field("", max_length=30)
    pages: str = Field("", max_length=40)
    doi: str = Field("", max_length=200, pattern=r"^$|^10\.\d{4,9}/\S+$")
    abstract: str = ""
    category: str = Field("", max_length=100)
    notes: str = ""
    metadata_checked: bool = False


class ValueIn(In):
    paper_id: uuid.UUID
    page: int | None = Field(None, ge=1)
    pollutant: str = Field("", max_length=200)
    adsorbent: str = Field("", max_length=200)
    capacity_mg_g: float | None = Field(None, ge=0)
    removal_pct: float | None = Field(None, ge=0, le=100)
    ph: float | None = Field(None, ge=0, le=14)
    dosage_g_l: float | None = Field(None, gt=0)
    c0_mg_l: float | None = Field(None, gt=0)
    contact_time_min: float | None = Field(None, gt=0)
    temperature_c: float | None = Field(None, ge=0, le=100)
    isotherm_model: str = Field("", max_length=60)
    snippet: str = Field("", max_length=1000)
    status: Literal["candidate", "confirmed"] = "confirmed"


@router.post("/papers/upload", status_code=201)
async def upload(file: UploadFile, a: Access = Depends(editor)):
    name, data, ext = await st.receive(file, {".pdf"})
    pages, meta = literature.read_pdf(data)
    dup = a.db.scalar(select(Paper).where(Paper.project_id == a.pid, Paper.doi == meta["doi"])) if meta["doi"] else None
    f = st.save(a.db, a, name, data, ext, "paper")
    p = Paper(project_id=a.pid, created_by=a.user.id, file_id=f.id, **{**meta, "title": meta["title"][:600]})
    a.db.add(p)
    a.db.flush()
    a.db.add_all([PaperPage(paper_id=p.id, page=i, text=t) for i, t in enumerate(pages, 1) if t.strip()])
    found = literature.candidates(pages)
    a.db.add_all([LiteratureValue(project_id=a.pid, created_by=a.user.id, paper_id=p.id, status="candidate", **c) for c in found])
    audit(a.db, a.user, a.pid, "upload", "paper", p.id, title=p.title)
    a.db.commit()
    w = ["Check the title, authors, year and journal before citing: PDF metadata is often wrong."]
    if sum(len(t) for t in pages) < 200:
        w.append("Almost no text was found. This looks like a scan; run OCR on it first to make it searchable.")
    if dup:
        w.append(f"A paper with the same DOI is already in the library: {dup.title}")
    return to_dict(p) | {"n_pages": len(pages), "candidates": len(found), "warnings": w}


@router.get("/papers/search")
def search(q: str, a: Access = Depends(viewer)):
    like = "%" + q.replace("%", r"\%").replace("_", r"\_") + "%"
    meta = [to_dict(p) for p in a.db.scalars(select(Paper).where(Paper.project_id == a.pid, or_(Paper.title.ilike(like), Paper.journal.ilike(like), Paper.category.ilike(like), Paper.abstract.ilike(like), Paper.notes.ilike(like), Paper.doi.ilike(like),
                                                                                             Paper.id.in_(select(LiteratureValue.paper_id).where(LiteratureValue.project_id == a.pid, or_(LiteratureValue.adsorbent.ilike(like), LiteratureValue.pollutant.ilike(like), LiteratureValue.isotherm_model.ilike(like)))))).limit(50))]
    return {"papers": meta, "passages": [{k: v for k, v in x.items() if k != "text"} for x in literature.search(a.db, a.pid, q, 12)]}


@router.get("/papers/bibliography")
def bibliography(style: Literal["apa", "vancouver", "ieee", "bibtex"] = "apa", download: bool = False, a: Access = Depends(viewer)):
    ps = list(a.db.scalars(select(Paper).where(Paper.project_id == a.pid)))
    if style == "apa":
        ps.sort(key=lambda p: (p.authors[0]["family"].lower() if p.authors else p.title.lower(), p.year or 0))
    else:
        ps.sort(key=lambda p: p.created_at)
    refs = [literature.reference(p, style, i) for i, p in enumerate(ps, 1)]
    if download:
        ext = "bib" if style == "bibtex" else "txt"
        return Response("\n\n".join(refs), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="bibliography-{style}.{ext}"'})
    return [{"id": str(p.id), "text": r, "missing": literature.incomplete(p), "checked": p.metadata_checked} for p, r in zip(ps, refs)]


@router.get("/papers/{id}/pages/{page}")
def page(id: uuid.UUID, page: int, a: Access = Depends(viewer)):
    get_scoped(a.db, Paper, a.pid, id, "Paper")
    t = a.db.scalar(select(PaperPage.text).where(PaperPage.paper_id == id, PaperPage.page == page))
    return {"page": page, "text": t or "", "of": a.db.scalar(select(func.max(PaperPage.page)).where(PaperPage.paper_id == id))}


records = [crud("papers", Paper, PaperIn, ["title", "journal", "doi", "category"], "Paper"), crud("literature-values", LiteratureValue, ValueIn, ["adsorbent", "pollutant", "snippet"], "Literature value")]


# ---- assistant -------------------------------------------------------------
class AskIn(In):
    question: str = Field(min_length=3, max_length=2000)


@router.post("/assistant", status_code=201, tags=["assistant"])
def ask(b: AskIn, a: Access = Depends(editor)):
    limiter.check("ai:" + str(a.user.id), 15)
    r = assistant.ask(a.db, a.pid, b.question)
    m = AssistantMessage(project_id=a.pid, created_by=a.user.id, question=b.question, **r)
    a.db.add(m)
    a.db.commit()
    return to_dict(m)


@router.get("/assistant", tags=["assistant"])
def messages(a: Access = Depends(viewer)):
    from ..config import get_settings
    return {"configured": bool(get_settings().anthropic_api_key), "messages": [to_dict(m) for m in a.db.scalars(select(AssistantMessage).where(AssistantMessage.project_id == a.pid).order_by(AssistantMessage.created_at.desc()).limit(50))]}


# ---- reports ---------------------------------------------------------------
class ReportIn(In):
    kind: Literal[tuple(reports.KINDS)]
    title: str = Field(min_length=1, max_length=300)
    experiment_ids: list[uuid.UUID] = Field([], max_length=200)


class Table(In):
    title: str = ""
    columns: list[str]
    rows: list[list]


class Section(In):
    id: str
    heading: str = Field(max_length=300)
    body: str = ""
    tables: list[Table] = []
    figures: list[dict] = []


class ReportEdit(In):
    title: str = Field(min_length=1, max_length=300)
    sections: list[Section] = Field(max_length=60)


@router.get("/reports", tags=["reports"])
def list_reports(a: Access = Depends(viewer)):
    return {"kinds": reports.KINDS, "reports": [to_dict(r) for r in a.db.scalars(select(Report).where(Report.project_id == a.pid).order_by(Report.updated_at.desc()))]}


@router.post("/reports", status_code=201, tags=["reports"])
def build(b: ReportIn, a: Access = Depends(editor)):
    x = reports.Builder(a.db, a.project, b.experiment_ids)
    if b.experiment_ids and len(x.exps) != len(set(b.experiment_ids)):
        raise HTTPException(422, "One of the chosen experiments is not in this project.")
    r = Report(project_id=a.pid, created_by=a.user.id, kind=b.kind, title=b.title, sections=x.build(b.kind), sources=x.sources)
    a.db.add(r)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "report", r.id, title=b.title)
    a.db.commit()
    return to_dict(r)


@router.put("/reports/{id}", tags=["reports"])
def edit(id: uuid.UUID, b: ReportEdit, a: Access = Depends(editor)):
    r = get_scoped(a.db, Report, a.pid, id, "Report")
    r.title, r.sections, r.edited = b.title, [s.model_dump() for s in b.sections], True
    audit(a.db, a.user, a.pid, "edit", "report", r.id, title=r.title)
    a.db.commit()
    return to_dict(r)


@router.delete("/reports/{id}", status_code=204, tags=["reports"])
def drop(id: uuid.UUID, a: Access = Depends(editor)):
    r = get_scoped(a.db, Report, a.pid, id, "Report")
    audit(a.db, a.user, a.pid, "delete", "report", id, title=r.title)
    a.db.delete(r)
    commit(a.db)


TYPES = {"docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "pdf": "application/pdf", "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation", "xlsx": st.TYPES[".xlsx"]}


@router.get("/reports/{id}/export", tags=["reports"])
def export(id: uuid.UUID, format: Literal["docx", "pdf", "pptx", "xlsx"], a: Access = Depends(viewer)):
    r = get_scoped(a.db, Report, a.pid, id, "Report")
    if format == "xlsx":
        data = reports.xlsx({t["title"] or s["heading"]: (t["columns"], t["rows"]) for s in r.sections for t in s["tables"]})
    elif format == "pptx":
        data = reports.pptx(a.db, r, a.project, r.kind == "poster")
    else:
        data = getattr(reports, format)(a.db, r, a.project)
    name = "".join(c if c.isascii() and (c.isalnum() or c in " -_") else "_" for c in r.title)[:80].strip() or "report"
    return Response(data, media_type=TYPES[format], headers={"Content-Disposition": f'attachment; filename="{name}.{format}"'})
