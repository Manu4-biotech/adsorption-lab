"""Project-scoped create, read, update and delete with audit and cross-project checks."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import String, cast, or_, select
from sqlalchemy.exc import IntegrityError

from .. import models as M
from ..security import Access, editor, viewer
from ..util import audit, to_dict

LINKS = {"adsorbent_id": M.Adsorbent, "batch_id": M.AdsorbentBatch, "sample_id": M.Sample, "experiment_id": M.Experiment, "file_id": M.UploadedFile,
         "pollutant_id": M.Pollutant, "paper_id": M.Paper, "prediction_id": M.Prediction}


class In(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


def check_links(a: Access, data: dict) -> None:
    """A foreign key may only point inside the same project."""
    for k, v in data.items():
        if k in LINKS and v is not None:
            o = a.db.get(LINKS[k], v)
            if not o or o.project_id != a.pid:
                raise HTTPException(422, f"The linked {k[:-3].replace('_', ' ')} is not in this project.")


def commit(db, msg="This record is used by other records, so it cannot be deleted."):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, msg)


def crud(path: str, model, schema: type[BaseModel], search: list[str], name: str, order=None, delete=True) -> APIRouter:
    r = APIRouter(prefix=f"/projects/{{pid}}/{path}", tags=[path])

    @r.get("")
    def list_(q: str = "", limit: int = 500, offset: int = 0, a: Access = Depends(viewer)):
        s = select(model).where(model.project_id == a.pid)
        if q:
            s = s.where(or_(*[cast(getattr(model, c), String).ilike("%" + q.replace("%", r"\%").replace("_", r"\_") + "%") for c in search]))
        s = s.order_by(order if order is not None else model.created_at.desc()).limit(min(max(limit, 1), 1000)).offset(max(offset, 0))
        return [to_dict(o) for o in a.db.scalars(s)]

    @r.get("/{id}")
    def get(id: uuid.UUID, a: Access = Depends(viewer)):
        return to_dict(_find(a, id))

    @r.post("", status_code=201)
    def create(body: schema, a: Access = Depends(editor)):
        d = body.model_dump()
        check_links(a, d)
        o = model(project_id=a.pid, created_by=a.user.id, **d)
        a.db.add(o)
        a.db.flush()
        audit(a.db, a.user, a.pid, "create", path, o.id)
        a.db.commit()
        return to_dict(o)

    @r.patch("/{id}")
    def update(id: uuid.UUID, body: dict, a: Access = Depends(editor)):
        o = _find(a, id)
        from pydantic import ValidationError
        try:
            # Validate the merged record so cross-field and required rules still apply.
            fields = schema.model_fields
            if set(body) - set(fields):
                raise HTTPException(422, f"Unknown field: {', '.join(sorted(set(body) - set(fields)))}.")
            d = schema(**{**{k: getattr(o, k) for k in fields}, **body}).model_dump()
        except ValidationError as e:
            raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))
        d = {k: v for k, v in d.items() if k in body}
        check_links(a, d)
        before = to_dict(o)
        for k, v in d.items():
            setattr(o, k, v)
        a.db.flush()
        audit(a.db, a.user, a.pid, "update", path, id, before={k: before[k] for k in d}, after={k: to_dict(o)[k] for k in d})
        a.db.commit()
        return to_dict(o)

    if delete:
        @r.delete("/{id}", status_code=204)
        def remove(id: uuid.UUID, a: Access = Depends(editor)):
            o = _find(a, id)
            audit(a.db, a.user, a.pid, "delete", path, id, before=to_dict(o))
            a.db.delete(o)
            commit(a.db)

    def _find(a, id):
        o = a.db.get(model, id)
        if not o or o.project_id != a.pid:
            raise HTTPException(404, f"{name} not found.")
        return o
    return r
