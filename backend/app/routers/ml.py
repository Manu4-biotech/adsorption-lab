import csv
import io
import re
import uuid
from typing import Any, Literal

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from pydantic import Field
from sqlalchemy import func, select

from ..ml import engine
from ..models import Experiment, MLDataset, MLModel, Prediction, TrainingRun, UploadedFile, Validation
from ..security import Access, current_user, editor, owner, viewer
from ..services import figures, frames, training
from ..services import storage as st
from ..services.crud import In
from ..services.reports import _cell
from ..util import audit, clean, get_scoped, to_dict
from .experiments import Conditions, ExperimentIn, make, out as exp_out

router = APIRouter(prefix="/projects/{pid}/ml", tags=["machine learning"])
meta = APIRouter(tags=["machine learning"], dependencies=[Depends(current_user)])


@meta.get("/science/algorithms")
def algorithms():
    return engine.algorithms()


def register(a: Access, name: str, df: pd.DataFrame, origin: str, label: str, parent=None, raw: tuple | None = None) -> MLDataset:
    name = name.strip()[:200]
    if not name:
        raise HTTPException(422, "Give the dataset a name.")
    v = a.db.scalar(select(func.coalesce(func.max(MLDataset.version), 0)).where(MLDataset.project_id == a.pid, MLDataset.name == name))
    fn, data, ext = raw or (f"{re.sub(r'[^A-Za-z0-9_-]', '_', name)}-v{v + 1}.csv", df.to_csv(index=False).encode(), ".csv")
    f = st.save(a.db, a, fn, data, ext, "ml dataset")
    d = MLDataset(project_id=a.pid, created_by=a.user.id, name=name, version=v + 1, parent_id=parent, label=label, origin=origin, file_id=f.id, n_rows=len(df), profile=clean(engine.profile(df)))
    a.db.add(d)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "dataset", d.id, title=f"{name} v{v + 1}")
    return d


@router.get("/datasets")
def datasets(a: Access = Depends(viewer)):
    return [to_dict(d) for d in a.db.scalars(select(MLDataset).where(MLDataset.project_id == a.pid).order_by(MLDataset.created_at.desc()))]


@router.post("/datasets/upload", status_code=201)
async def upload(file: UploadFile, name: str = Form(""), label: Literal["experimental", "literature", "simulated"] = Form("literature"), a: Access = Depends(editor)):
    fn, data, ext = await st.receive(file, {".csv", ".xlsx"})
    df, _ = frames.read_table(data, ext)
    d = register(a, name or fn.rsplit(".", 1)[0], df, f"Uploaded file {fn}", label, raw=(fn, data, ext))
    a.db.commit()
    return to_dict(d)


class SnapshotIn(In):
    name: str = Field(min_length=1, max_length=200)
    label: Literal["experimental", "literature", "simulated"] = "experimental"


KEEP = ["experiment", "adsorbent", "biomass", "pollutant", "pyrolysis_temp_c", "surface_area_m2_g", "pore_volume_cm3_g", "ph", "c0_mg_l", "dosage_g_l", "time_min", "temperature_c", "removal_pct", "q_mg_g"]


@router.post("/datasets/snapshot", status_code=201)
def snapshot(b: SnapshotIn, a: Access = Depends(editor)):
    df = frames.measurements(a.db, a.pid, labels=[b.label])
    if not len(df):
        raise HTTPException(422, f"No usable {b.label} measurements.")
    v = frames.dataset_version(df)
    df = df[KEEP].dropna(axis=1, how="all")
    d = register(a, b.name, df, f"Snapshot of {b.label} measurements, dataset version {v}", b.label)
    a.db.commit()
    return to_dict(d)


@router.get("/datasets/{id}/rows")
def rows(id: uuid.UUID, a: Access = Depends(viewer)):
    df = training.load_dataset(a.db, get_scoped(a.db, MLDataset, a.pid, id, "Dataset")).head(100)
    return {"columns": list(df.columns), "rows": clean(df.astype(object).where(df.notna(), None).values.tolist())}


@router.post("/datasets/{id}/approve")
def approve(id: uuid.UUID, a: Access = Depends(owner)):
    d = get_scoped(a.db, MLDataset, a.pid, id, "Dataset")
    d.approved, d.approved_by = True, a.user.id
    audit(a.db, a.user, a.pid, "approve", "dataset", d.id, title=f"{d.name} v{d.version}")
    a.db.commit()
    return to_dict(d)


class Algo(In):
    id: str
    params: dict[str, float] = {}


class TrainIn(In):
    dataset_id: uuid.UUID
    target: str
    features: list[str] = Field(min_length=1, max_length=60)
    group_column: str | None = None
    test_size: float = Field(0.2, ge=0.1, le=0.5)
    missing: Literal["impute", "drop"] = "impute"
    impute: Literal["median", "mean"] = "median"
    scaling: Literal["standard", "minmax", "none"] = "standard"
    algorithms: list[Algo] = Field(min_length=1, max_length=7)


@router.post("/train", status_code=202)
def train(b: TrainIn, a: Access = Depends(editor)):
    d = get_scoped(a.db, MLDataset, a.pid, b.dataset_id, "Dataset")
    if not d.approved:
        raise HTTPException(409, "A project owner must approve this dataset before it is used for training.")
    if a.db.scalar(select(func.count()).select_from(TrainingRun).where(TrainingRun.project_id == a.pid, TrainingRun.status.in_(("queued", "running")))) >= 5:
        raise HTTPException(429, "Five training runs are already waiting. Let one finish first.")
    cfg = b.model_dump(mode="json", exclude={"dataset_id"})
    ids = [x["id"] for x in cfg["algorithms"]]
    if set(ids) - set(engine.ALGORITHMS) or len(set(ids)) < len(ids):
        raise HTTPException(422, "Choose each known algorithm once.")
    df = training.load_dataset(a.db, d)
    _, _, warn, _ = engine.validate_config(df, cfg)
    for x in cfg["algorithms"]:
        engine.build(x["id"], x["params"], [], [], "none", "median")
    r = TrainingRun(project_id=a.pid, created_by=a.user.id, dataset_id=d.id, config=cfg, warnings=warn)
    a.db.add(r)
    a.db.flush()
    audit(a.db, a.user, a.pid, "train", "training run", r.id, title=f"{b.target} from {d.name} v{d.version}")
    a.db.commit()
    return to_dict(r)


@router.get("/runs")
def runs(a: Access = Depends(viewer)):
    return [to_dict(r) for r in a.db.scalars(select(TrainingRun).where(TrainingRun.project_id == a.pid).order_by(TrainingRun.created_at.desc()).limit(50))]


def mout(m: MLModel, d: MLDataset | None = None) -> dict:
    x = to_dict(m, exclude=("storage_key", "sha256")) | {"name": engine.ALGORITHMS[m.algorithm][0]}
    return x | ({"dataset": f"{d.name} v{d.version}", "dataset_label": d.label} if d else {})


@router.get("/models")
def models(a: Access = Depends(viewer)):
    return [mout(m, d) for m, d in a.db.execute(select(MLModel, MLDataset).join(MLDataset, MLDataset.id == MLModel.dataset_id).where(MLModel.project_id == a.pid).order_by(MLModel.created_at.desc()))]


@router.get("/models/{id}/export")
def export_model(id: uuid.UUID, format: Literal["csv", "png", "svg", "pdf"] = "csv", a: Access = Depends(viewer)):
    m = get_scoped(a.db, MLModel, a.pid, id, "Model")
    name = f"{m.algorithm}-v{m.version}-{re.sub(r'[^A-Za-z0-9_-]', '_', m.target)}"
    if format != "csv":
        return Response(figures.model(m, format), media_type={"png": "image/png", "svg": "image/svg+xml", "pdf": "application/pdf"}[format], headers={"Content-Disposition": f'attachment; filename="{name}.{format}"'})
    s = io.StringIO()
    w = csv.writer(s)
    w.writerow(["split", f"measured {m.target}", f"predicted {m.target}", "residual"])
    for k in ("train", "test"):
        for x, y in zip(m.diagnostics[k + "_actual"], m.diagnostics[k + "_predicted"]):
            w.writerow([k, x, y, x - y])
    return Response(s.getvalue(), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})


# ---- prediction ------------------------------------------------------------
class PredictIn(In):
    model_id: uuid.UUID
    scenarios: list[dict[str, Any]] = Field(min_length=1, max_length=50)
    names: list[str] = []
    save: bool = False


def derive(kind: str | None, inputs: dict, p: dict) -> dict:
    """Mass balance links removal, capacity and final concentration when C₀ and dose are inputs."""
    def pick(pattern):
        v = next((v for k, v in inputs.items() if re.search(pattern, k, re.I)), None)
        try:
            return float(v) if v not in (None, "") else None
        except (TypeError, ValueError):
            return None
    c0, dose = pick(r"^c_?0|^initial.*conc|^ci\b"), pick(r"dos(e|age)")
    if not c0 or c0 <= 0:
        return {}
    v = p["value"]
    rem = v if kind == "removal" else v * dose / c0 * 100 if kind == "capacity" and dose else (c0 - v) / c0 * 100 if kind == "final concentration" else None
    if rem is None or not 0 <= rem <= 100:
        return {}
    d = {"removal_pct": float(f"{rem:.3g}"), "ce_mg_l": float(f"{c0 * (1 - rem / 100):.3g}"), "basis": "Mass balance from C₀ and dose in the inputs, taken as mg/L and g/L"}
    if dose:
        d["capacity_mg_g"] = float(f"{c0 * rem / 100 / dose:.3g}")
    return d


@router.post("/predict", status_code=201)
def predict(b: PredictIn, a: Access = Depends(editor)):
    m = get_scoped(a.db, MLModel, a.pid, b.model_id, "Model")
    known = set(m.features)
    for s in b.scenarios:
        if set(s) - known:
            raise HTTPException(422, f"The model does not use: {', '.join(sorted(set(s) - known))}.")
        if not any(v not in (None, "") for v in s.values()):
            raise HTTPException(422, "Enter at least one condition.")
        for f in m.domain["numeric"]:
            if s.get(f) not in (None, ""):
                try:
                    if not np.isfinite(float(s[f])):
                        raise ValueError
                except (TypeError, ValueError):
                    raise HTTPException(422, f"{f} must be a number.")
    res = engine.predict(training.load_bundle(m), m.domain, m.metrics["interval_half_width"], b.scenarios)
    out = []
    for i, (s, r) in enumerate(zip(b.scenarios, res)):
        r = clean(r) | {"inputs": s, "derived": derive(m.domain.get("outcome"), s, r), "target": m.target, "name": b.names[i] if i < len(b.names) and b.names[i] else f"Scenario {i + 1}", "label": "prediction"}
        if b.save:
            p = Prediction(project_id=a.pid, created_by=a.user.id, model_id=m.id, name=r["name"][:200], inputs=s, target=m.target, value=r["value"], lower=r["lower"], upper=r["upper"], derived=r["derived"], contributions=r["contributions"], warnings=r["warnings"])
            a.db.add(p)
            a.db.flush()
            r["id"] = str(p.id)
            audit(a.db, a.user, a.pid, "save", "prediction", p.id, title=p.name)
        out.append(r)
    a.db.commit()
    return {"predictions": out, "interval_level": m.metrics["interval_level"], "interval_note": "Interval from cross-validated errors on the training data. It holds on average for similar conditions, not for each case.", "model": f"{engine.ALGORITHMS[m.algorithm][0]} v{m.version}", "model_warnings": m.warnings}


@router.get("/predictions")
def predictions(a: Access = Depends(viewer)):
    ex = {e.prediction_id: e for e in a.db.scalars(select(Experiment).where(Experiment.project_id == a.pid, Experiment.prediction_id.is_not(None)))}
    return [to_dict(p) | {"model": f"{engine.ALGORITHMS[m.algorithm][0]} v{m.version}", "experiment": {"id": str(ex[p.id].id), "code": ex[p.id].code} if p.id in ex else None}
            for p, m in a.db.execute(select(Prediction, MLModel).join(MLModel, MLModel.id == Prediction.model_id).where(Prediction.project_id == a.pid).order_by(Prediction.created_at.desc()))]


# ---- experimental validation ----------------------------------------------
class ProposeIn(In):
    volume_ml: float = Field(gt=0)
    replicates: int = Field(3, ge=1, le=20)


@router.post("/predictions/{id}/experiment", status_code=201)
def propose(id: uuid.UUID, b: ProposeIn, a: Access = Depends(editor)):
    p = get_scoped(a.db, Prediction, a.pid, id, "Prediction")
    if a.db.scalar(select(Experiment.id).where(Experiment.prediction_id == p.id)):
        raise HTTPException(409, "This prediction already has an experiment.")
    pats = {"c0_mg_l": r"^c_?0|^initial.*conc", "dosage_g_l": r"dos(e|age)", "ph": r"^p_?h\b", "contact_time_min": r"time", "temperature_c": r"^temp", "pyrolysis_temp_c": r"pyroly"}
    c, used = {"volume_ml": b.volume_ml}, set()
    for k, pt in pats.items():
        f = next((f for f in p.inputs if re.search(pt, f, re.I)), None)
        if f and isinstance(p.inputs[f], (int, float)):
            c[k] = p.inputs[f]
            used.add(f)
    rest = {k: v for k, v in p.inputs.items() if k not in used and v not in (None, "")}
    body = ExperimentIn(title=f"Validation of {p.name}", kind="validation", prediction_id=p.id, replicates=b.replicates, conditions=Conditions(**c),
                        objective=f"Test the model prediction {p.target} = {p.value:g}." + (f" Set also: {', '.join(f'{k} = {v}' for k, v in rest.items())}." if rest else ""), controls="Adsorbent-free control; adsorbent blank in pollutant-free water")
    e = make(a, body.model_dump())
    a.db.commit()
    return exp_out(e)


COL = {"removal": "removal_pct", "capacity": "q_mg_g", "final concentration": "ct_mg_l"}


@router.post("/predictions/{id}/validate", status_code=201)
def validate(id: uuid.UUID, a: Access = Depends(editor)):
    p = get_scoped(a.db, Prediction, a.pid, id, "Prediction")
    m = a.db.get(MLModel, p.model_id)
    e = a.db.scalar(select(Experiment).where(Experiment.prediction_id == p.id, Experiment.project_id == a.pid))
    if not e:
        raise HTTPException(422, "Create an experiment from this prediction first.")
    col = COL.get(m.domain.get("outcome"))
    if not col:
        raise HTTPException(422, "The app cannot calculate this target from measurements, so it cannot be compared automatically.")
    df = frames.measurements(a.db, a.pid, [e.id], ["experimental"])
    df = df.dropna(subset=[col]) if len(df) else df
    if not len(df):
        raise HTTPException(422, f"{e.code} has no usable experimental measurements yet.")
    v = df[col].astype(float)
    obs, err = float(v.mean()), abs(float(v.mean()) - p.value)
    if a.db.scalar(select(Validation.id).where(Validation.prediction_id == p.id, Validation.status != "superseded")):
        for o in a.db.scalars(select(Validation).where(Validation.prediction_id == p.id, Validation.status != "superseded")):
            if o.added_to_dataset_id:
                raise HTTPException(409, "This validation is already in a dataset. It cannot be recalculated.")
            o.status = "superseded"
    x = Validation(project_id=a.pid, created_by=a.user.id, prediction_id=p.id, experiment_id=e.id, observed=obs, observed_sd=float(v.std(ddof=1)) if len(v) > 1 else None, n=len(v), absolute_error=err,
                   percentage_error=err / abs(obs) * 100 if abs(obs) > 1e-9 else None, measurement_ids=df["id"].tolist())
    a.db.add(x)
    a.db.flush()
    audit(a.db, a.user, a.pid, "compare", "validation", x.id, code=e.code)
    a.db.commit()
    return to_dict(x)


@router.get("/validations")
def validations(a: Access = Depends(viewer)):
    rows = []
    for v, p, e, m in a.db.execute(select(Validation, Prediction, Experiment, MLModel).join(Prediction, Prediction.id == Validation.prediction_id).join(Experiment, Experiment.id == Validation.experiment_id).join(MLModel, MLModel.id == Prediction.model_id)
                                   .where(Validation.project_id == a.pid, Validation.status != "superseded").order_by(Validation.created_at.desc())).unique():
        rows.append(to_dict(v) | {"prediction": p.name, "target": p.target, "predicted": p.value, "lower": p.lower, "upper": p.upper, "experiment": e.code, "model": f"{engine.ALGORITHMS[m.algorithm][0]} v{m.version}", "model_id": str(m.id),
                                  "in_interval": p.lower <= v.observed <= p.upper if p.lower is not None else None})
    summary = {}
    for t in {r["target"] for r in rows}:
        e = np.array([r["predicted"] - r["observed"] for r in rows if r["target"] == t])
        summary[t] = {"n": len(e), "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean())), "bias": float(e.mean())}
    return {"rows": rows, "summary": summary}


class ReviewIn(In):
    status: Literal["validated", "partially_validated", "not_validated"]
    note: str = Field(min_length=3, max_length=2000)


@router.post("/validations/{id}/review")
def review(id: uuid.UUID, b: ReviewIn, a: Access = Depends(editor)):
    v = get_scoped(a.db, Validation, a.pid, id, "Validation")
    if v.status == "superseded":
        raise HTTPException(409, "A newer comparison replaced this one.")
    v.status, v.review_note, v.reviewed_by = b.status, b.note, a.user.id
    audit(a.db, a.user, a.pid, "review", "validation", v.id, status=b.status)
    a.db.commit()
    return to_dict(v)


@router.post("/validations/{id}/add-to-dataset", status_code=201)
def add_to_dataset(id: uuid.UUID, a: Access = Depends(editor)):
    """Appends the observed result (never the prediction) as a new, unapproved dataset version."""
    v = get_scoped(a.db, Validation, a.pid, id, "Validation")
    if v.status in ("unreviewed", "superseded"):
        raise HTTPException(409, "Review the validation before adding it to a dataset.")
    if v.added_to_dataset_id:
        raise HTTPException(409, "This result is already in a dataset.")
    p, e = a.db.get(Prediction, v.prediction_id), a.db.get(Experiment, v.experiment_id)
    m = a.db.get(MLModel, p.model_id)
    base = a.db.get(MLDataset, m.dataset_id)
    d = a.db.scalar(select(MLDataset).where(MLDataset.project_id == a.pid, MLDataset.name == base.name).order_by(MLDataset.version.desc()).limit(1))
    df = training.load_dataset(a.db, d)
    if m.target not in df.columns:
        raise HTTPException(409, "The latest dataset version no longer has the target column.")
    # Use what was actually measured where a matching measured column exists, not the planned input.
    ms = frames.measurements(a.db, a.pid, [e.id], ["experimental"])
    ms = ms[ms["id"].isin(v.measurement_ids)]
    row = {c: p.inputs.get(c) for c in m.features}
    for c in m.features:
        if c in ("ph", "c0_mg_l", "dosage_g_l", "time_min", "temperature_c") and ms[c].notna().any():
            row[c] = float(ms[c].astype(float).mean())
    row[m.target] = v.observed
    g = a.db.get(TrainingRun, m.run_id).config.get("group_column")
    if g and g in df.columns:
        row[g] = e.code
    new = pd.concat([df, pd.DataFrame([row])], ignore_index=True)
    label = d.label if d.label == "experimental" else "literature" if d.label == "literature" else "simulated"
    n = register(a, d.name, new, f"v{d.version} plus observed result of {e.code}" + ("" if label == "experimental" else f"; base rows are {label} data"), label, d.id)
    v.added_to_dataset_id = n.id
    a.db.commit()
    return to_dict(n)
