"""Calculators, model fitting, thermodynamics, statistics, applied modules. Every result is stored with its provenance."""
import uuid
from typing import Any, Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field
from sqlalchemy import select

from ..models import Adsorbent, CalibrationCurve, Calculation, LiteratureValue
from ..science import applied, calculators, calibration, doe, isotherms, kinetics, statistics, thermodynamics, units
from ..security import Access, current_user, editor, viewer
from ..services import figures, frames
from ..services.crud import In, check_links
from ..util import audit, clean, digest, get_scoped, to_dict

meta = APIRouter(tags=["analysis"], dependencies=[Depends(current_user)])
router = APIRouter(prefix="/projects/{pid}", tags=["analysis"])
Label = Literal["experimental", "literature", "simulated"]


@meta.get("/science/calculators")
def calculator_specs():
    return calculators.specs()


@meta.get("/science/models")
def models():
    return {"isotherm": [m.describe() for m in isotherms.MODELS.values()], "kinetics": [m.describe() for m in kinetics.MODELS.values()]
            + [{"id": "boyd", "name": "Boyd", "equation": "Bt from F = qₜ/q∞ (Reichenberg)", "assumptions": ["Separates film from particle diffusion."], "params": []}]}


class ConvertIn(In):
    value: float
    source: str
    target: str
    molar_mass: float | None = Field(None, gt=0)
    matrix: Literal["aqueous", "solid"] = "aqueous"
    density_kg_l: float | None = Field(None, gt=0)


@meta.get("/science/units")
def unit_list():
    return {k: list(v) for k, v in units.FACTORS.items() if k != "number"}


@meta.post("/science/convert")
def convert(b: ConvertIn):
    v, notes = units.convert(**b.model_dump())
    return {"value": v, "assumptions": notes, "version": units.VERSION}


def store(a: Access, kind: str, version: str, inputs: dict, out: dict, title="", label="experimental", experiment_id=None, df=None) -> dict:
    out = clean(out)
    assumptions, warn = out.pop("assumptions", []), out.pop("warnings", [])
    c = Calculation(project_id=a.pid, created_by=a.user.id, kind=kind, algorithm_version=version, title=title[:300], label=label, experiment_id=experiment_id, inputs=clean(inputs), outputs=out,
                    assumptions=assumptions, warnings=warn, dataset_version=frames.dataset_version(df) if df is not None else "", measurement_ids=df["id"].tolist() if df is not None else [])
    a.db.add(c)
    a.db.flush()
    audit(a.db, a.user, a.pid, "calculate", kind, c.id, title=title)
    a.db.commit()
    return to_dict(c)


class CalcIn(In):
    values: dict[str, dict[str, Any]]
    title: str = Field("", max_length=300)
    experiment_id: uuid.UUID | None = None


@router.post("/calculate/{cid}", status_code=201)
def calculate(cid: str, b: CalcIn, a: Access = Depends(editor)):
    check_links(a, {"experiment_id": b.experiment_id})
    return store(a, "calculator:" + cid, calculators.VERSION, b.values, calculators.run(cid, b.values), b.title or calculators.CALCULATORS[cid].title, experiment_id=b.experiment_id)


@router.get("/calculations")
def history(kind: str = "", limit: int = 100, a: Access = Depends(viewer)):
    q = select(Calculation).where(Calculation.project_id == a.pid).order_by(Calculation.created_at.desc()).limit(min(max(limit, 1), 500))
    if kind:
        q = q.where(Calculation.kind.startswith(kind, autoescape=True))
    return [to_dict(c) for c in a.db.scalars(q)]


@router.get("/calculations/{id}")
def one(id: uuid.UUID, a: Access = Depends(viewer)):
    return to_dict(get_scoped(a.db, Calculation, a.pid, id, "Result"))


@router.get("/calculations/{id}/figure")
def figure(id: uuid.UUID, format: Literal["png", "svg", "pdf"] = "png", a: Access = Depends(viewer)):
    c = get_scoped(a.db, Calculation, a.pid, id, "Result")
    data = figures.calculation(c, format)
    if not data:
        raise HTTPException(422, "This result has no figure.")
    return Response(data, media_type={"png": "image/png", "svg": "image/svg+xml", "pdf": "application/pdf"}[format], headers={"Content-Disposition": f'attachment; filename="{c.kind}-{str(c.id)[:8]}.{format}"'})


# ---- calibration -----------------------------------------------------------
class CalPoint(In):
    conc: float = Field(ge=0)
    abs: float = Field(ge=-1, le=10)


class CalibrationIn(In):
    name: str = Field(min_length=1, max_length=200)
    analyte: str = Field("", max_length=200)
    wavelength_nm: float | None = Field(None, gt=0)
    points: list[CalPoint] = Field(min_length=3, max_length=200)
    blanks: list[float] = Field([], max_length=100)


@router.get("/calibrations")
def calibrations(a: Access = Depends(viewer)):
    return [to_dict(c) for c in a.db.scalars(select(CalibrationCurve).where(CalibrationCurve.project_id == a.pid).order_by(CalibrationCurve.created_at.desc()))]


@router.post("/calibrations", status_code=201)
def add_calibration(b: CalibrationIn, a: Access = Depends(editor)):
    d = b.model_dump()
    c = CalibrationCurve(project_id=a.pid, created_by=a.user.id, fit=clean(calibration.fit(d["points"], d["blanks"]) | {"version": calibration.VERSION}), **d)
    a.db.add(c)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "calibration", c.id, title=c.name)
    a.db.commit()
    return to_dict(c)


class ReadingIn(In):
    absorbances: list[float] = Field(min_length=1, max_length=50)
    dilution: float = Field(1, ge=1)
    title: str = Field("", max_length=300)


@router.post("/calibrations/{id}/read", status_code=201)
def read_absorbance(id: uuid.UUID, b: ReadingIn, a: Access = Depends(editor)):
    c = get_scoped(a.db, CalibrationCurve, a.pid, id, "Calibration curve")
    return store(a, "calculator:uvvis", calibration.VERSION, {"calibration_id": str(id), **b.model_dump()}, calibration.back_calculate(c.fit, b.absorbances, b.dilution), b.title or f"Concentration from {c.name}")


# ---- isotherms and kinetics ------------------------------------------------
class FitIn(In):
    title: str = Field("", max_length=300)
    label: Label = "experimental"
    experiment_ids: list[uuid.UUID] = Field([], max_length=50)
    models: list[str] = Field(min_length=1, max_length=10)
    x: list[float] | None = Field(None, max_length=2000)  # typed Cₑ or time
    y: list[float] | None = Field(None, max_length=2000)  # typed qₑ or qₜ
    temperature_c: float | None = None
    q_inf: float | None = Field(None, gt=0)


def _frame(a, b: FitIn, cols, equilibrium: bool):
    if b.x is not None or b.y is not None:
        if not b.x or not b.y or len(b.x) != len(b.y):
            raise HTTPException(422, "Typed data need the same number of x and y values.")
        return None, b.x, b.y, None
    if not b.experiment_ids:
        raise HTTPException(422, "Choose at least one experiment, or type the data.")
    df = frames.measurements(a.db, a.pid, b.experiment_ids, [b.label])
    if len(df) and equilibrium:
        df = df[df["is_equilibrium"]]
    if len(df):
        df = df.dropna(subset=cols)
    if not len(df):
        raise HTTPException(422, f"No usable {b.label} measurements. " + ("Points must be marked as equilibrium and have C₀, Cₑ, volume and mass." if equilibrium else "Points need a time, C₀, Cₜ, volume and mass."))
    df = df.assign(**{c: df[c].astype(float) for c in ["c0_mg_l", "ph", "temperature_c", "dosage_g_l", *cols]})
    return df, df[cols[0]].tolist(), df[cols[1]].tolist(), df


def _mixed(df, cols: dict) -> list[str]:
    w = [f"{n} is not constant in these data ({df[c].min():.4g} to {df[c].max():.4g}). The fit assumes it is." for c, (n, tol) in cols.items() if df[c].notna().any() and df[c].max() - df[c].min() > tol]
    if df["adsorbent"].nunique() > 1 or df["pollutant"].nunique() > 1:
        w.append("The chosen experiments mix adsorbents or pollutants. Fit each system separately.")
    return w


def _gather(out):
    for f in out["fits"]:
        out["warnings"] += [f"{f['name']}: {x}" for x in f.get("warnings", [])]


@router.post("/analysis/isotherm", status_code=201)
def isotherm(b: FitIn, a: Access = Depends(editor)):
    df, x, y, _ = _frame(a, b, ["ct_mg_l", "q_mg_g"], True)
    t = b.temperature_c if b.temperature_c is not None or df is None or df["temperature_c"].isna().all() else float(df["temperature_c"].mean())
    out = isotherms.analyse(x, y, b.models, df["c0_mg_l"].tolist() if df is not None else None, t)
    if df is not None:
        out["warnings"] = _mixed(df, {"temperature_c": ("Temperature", 1), "ph": ("pH", .3)}) + out["warnings"]
    _gather(out)
    return store(a, "isotherm", isotherms.VERSION, b.model_dump(mode="json") | {"units": {"x": "mg/L", "y": "mg/g"}, "temperature_c": t}, out, b.title or "Isotherm", b.label, b.experiment_ids[0] if len(b.experiment_ids) == 1 and df is not None else None, df)


@router.post("/analysis/kinetics", status_code=201)
def kinetic(b: FitIn, a: Access = Depends(editor)):
    df, x, y, _ = _frame(a, b, ["time_min", "q_mg_g"], False)
    out = kinetics.analyse(x, y, b.models, b.q_inf)
    if df is not None:
        out["warnings"] = _mixed(df, {"temperature_c": ("Temperature", 1), "ph": ("pH", .3), "c0_mg_l": ("C₀", max(1.0, .05 * df["c0_mg_l"].mean())), "dosage_g_l": ("Dose", .05 * df["dosage_g_l"].mean())}) + out["warnings"]
    _gather(out)
    if out.get("boyd"):
        out["warnings"] += [f"Boyd: {x}" for x in out["boyd"]["warnings"]]
    return store(a, "kinetics", kinetics.VERSION, b.model_dump(mode="json") | {"units": {"x": "min", "y": "mg/g"}}, out, b.title or "Kinetics", b.label, b.experiment_ids[0] if len(b.experiment_ids) == 1 and df is not None else None, df)


class ThermoPoint(In):
    temperature_c: float
    k: float


class ThermoIn(In):
    title: str = Field("", max_length=300)
    route: Literal["langmuir", "kd", "dimensionless"]
    molar_mass: float | None = Field(None, gt=0)
    points: list[ThermoPoint] = Field(min_length=1, max_length=50)
    source: str = Field("", max_length=300)


@router.post("/analysis/thermodynamics", status_code=201)
def thermo(b: ThermoIn, a: Access = Depends(editor)):
    d = b.model_dump()
    return store(a, "thermodynamics", thermodynamics.VERSION, d, thermodynamics.analyse(d["points"], b.route, b.molar_mass), b.title or "Van't Hoff analysis")


@router.get("/analysis/kd-by-temperature")
def kd_table(a: Access = Depends(viewer)):
    """Kd from stored equilibrium measurements, for starting a van't Hoff analysis."""
    df = frames.measurements(a.db, a.pid, labels=["experimental"])
    if not len(df):
        return []
    df = df[df["is_equilibrium"]].dropna(subset=["temperature_c", "q_mg_g", "ct_mg_l"])
    df = df[df["ct_mg_l"].astype(float) > 0]
    if not len(df):
        return []
    df = df.assign(kd=df["q_mg_g"].astype(float) / df["ct_mg_l"].astype(float), c0r=df["c0_mg_l"].astype(float).round(2), t=df["temperature_c"].astype(float).round(1))
    return clean([{"adsorbent": k[0], "pollutant": k[1], "c0_mg_l": k[2], "temperature_c": k[3], "kd_l_g": g["kd"].mean(), "n": len(g)} for k, g in df.groupby(["adsorbent", "pollutant", "c0r", "t"], dropna=False)])


# ---- statistics ------------------------------------------------------------
class StatsIn(In):
    title: str = Field("", max_length=300)
    test: Literal["describe", "ttest", "paired", "anova", "regression", "correlation", "outliers", "consistency"]
    label: Label = "experimental"
    experiment_ids: list[uuid.UUID] = Field([], max_length=100)
    response: str = "removal_pct"
    factor: str = "experiment"
    predictors: list[str] = Field([], max_length=12)
    method: Literal["pearson", "spearman"] = "pearson"
    groups: dict[str, list[float | None]] | None = None  # typed data
    limit_rsd: float = Field(10, gt=0, le=100)


NUMERIC = ["removal_pct", "q_mg_g", "ct_mg_l", "c0_mg_l", "dosage_g_l", "ph", "time_min", "temperature_c", "pyrolysis_temp_c", "surface_area_m2_g", "cycle"]
FACTORS = ["experiment", "adsorbent", "pollutant", "ph", "dosage_g_l", "c0_mg_l", "time_min", "temperature_c", "pyrolysis_temp_c", "cycle"]


@router.post("/analysis/statistics", status_code=201)
def stats(b: StatsIn, a: Access = Depends(editor)):
    typed, df = b.groups is not None, None
    if not typed:
        df = frames.measurements(a.db, a.pid, b.experiment_ids or None, [b.label])
        if not len(df):
            raise HTTPException(422, f"No usable {b.label} measurements were found.")
        for c in [b.response, *b.predictors]:
            if c not in NUMERIC:
                raise HTTPException(422, f"'{c}' cannot be analysed as a number.")
        if b.factor not in FACTORS:
            raise HTTPException(422, f"'{b.factor}' cannot be used for grouping.")
    if b.test in ("regression", "correlation"):
        t = pd.DataFrame({k: pd.Series(v, dtype=float) for k, v in b.groups.items()}) if typed else df
        cols = list(b.groups) if typed else [b.response, *[p for p in b.predictors if p != b.response]]
        if len(cols) < 2:
            raise HTTPException(422, "Choose at least two variables.")
        out = statistics.regression(t, cols[0], cols[1:]) if b.test == "regression" else statistics.correlation(t, cols, b.method)
    else:
        if typed:
            groups = {k: v for k, v in b.groups.items() if v}
        else:
            d = df.dropna(subset=[b.response, b.factor]).copy()
            d["_g"] = d[b.factor].map(lambda v: f"{v:g}" if isinstance(v, (int, float)) else str(v))
            groups = {k: g[b.response].astype(float).tolist() for k, g in d.groupby("_g", sort=False)}
        if not groups:
            raise HTTPException(422, "No groups with data.")
        if b.test in ("ttest", "paired"):
            if len(groups) != 2:
                raise HTTPException(422, f"A t-test compares exactly two groups; this selection has {len(groups)}. Use ANOVA for more.")
            (n1, g1), (n2, g2) = groups.items()
            out = statistics.ttest(g1, g2, b.test == "paired", (n1, n2))
        elif b.test == "anova":
            out = statistics.anova(groups)
        elif b.test == "outliers":
            res = {k: statistics.outliers(v) for k, v in groups.items() if len(v) >= 3 and max(v) > min(v)}
            if not res:
                raise HTTPException(422, "No group has three or more differing values.")
            out = {"by_group": res, "warnings": next(iter(res.values()))["warnings"], "assumptions": next(iter(res.values()))["assumptions"]}
        elif b.test == "consistency":
            out = statistics.consistency(groups, b.limit_rsd)
        else:
            rows = [statistics.describe(v, k) for k, v in groups.items() if len(v) >= 2]
            if not rows:
                raise HTTPException(422, "Every group has a single value, so spread cannot be described.")
            skipped = [k for k, v in groups.items() if len(v) < 2]
            out = {"groups": rows, "warnings": [f"Left out, single value: {', '.join(skipped)}."] if skipped else [], "assumptions": ["Sample SD (n − 1); 95% Student-t intervals."]}
        if b.test != "describe":
            out["raw_groups"] = groups
    if not typed and b.test != "correlation":
        out["warnings"] = ["Rows are treated as independent. Repeat readings of one flask are not independent replicates.", *out["warnings"]]
    return store(a, "statistics", statistics.VERSION, b.model_dump(mode="json"), out, b.title or b.test.capitalize(), b.label, None, df)


class RSMFactor(In):
    name: str
    low: float
    high: float


class RSMIn(In):
    title: str = Field("", max_length=300)
    factors: list[RSMFactor] = Field(min_length=2, max_length=5)
    runs: list[list[float]] = Field(min_length=4, max_length=500)
    response: list[float] = Field(min_length=4, max_length=500)
    response_name: str = "Response"


@router.post("/analysis/rsm", status_code=201)
def rsm(b: RSMIn, a: Access = Depends(editor)):
    if len(b.runs) != len(b.response):
        raise HTTPException(422, "Every run needs a response.")
    if any(f.low >= f.high for f in b.factors):
        raise HTTPException(422, "Each factor's low level must be below its high level.")
    d = b.model_dump()
    return store(a, "rsm", doe.VERSION, d, doe.response_surface(d["factors"], b.runs, b.response), b.title or f"Response surface: {b.response_name}")


# ---- material comparison ---------------------------------------------------
@router.get("/materials/comparison")
def comparison(a: Access = Depends(viewer)):
    """One row per adsorbent and data type; experimental, literature and prediction are never merged."""
    ads = {str(x.id): x for x in a.db.scalars(select(Adsorbent).where(Adsorbent.project_id == a.pid))}
    df, rows, warn = frames.measurements(a.db, a.pid), [], []
    if len(df):
        for (aid, pol, label), g in df.dropna(subset=["adsorbent_id"]).groupby(["adsorbent_id", "pollutant", "label"], dropna=False):
            x = ads[aid]
            num = lambda c: g[c].astype(float).dropna()  # noqa: E731
            r, q, eq = num("removal_pct"), num("q_mg_g"), None
            k = g.dropna(subset=["time_min", "q_mg_g"])
            for _, e in k.groupby("experiment_id"):
                if e["time_min"].nunique() >= 3:
                    p = kinetics.plateau_time(e["time_min"].astype(float).to_numpy(), e["q_mg_g"].astype(float).to_numpy())
                    eq = p if eq is None else min(eq, p) if p else eq
            cy = g.dropna(subset=["cycle", "removal_pct"])
            last = cy[cy["cycle"] == cy["cycle"].max()] if len(cy) and cy["cycle"].max() > 1 else None
            rows.append({"name": x.name, "adsorbent_id": aid, "pollutant": pol, "label": label, "n": len(g), "removal_pct": r.max() if len(r) else None, "capacity_mg_g": q.max() if len(q) else None,
                         "equilibrium_min": eq, "surface_area_m2_g": x.surface_area_m2_g, "pore_volume_cm3_g": x.pore_volume_cm3_g, "material_cost_per_kg": x.material_cost_per_kg,
                         "preparation_cost_per_kg": x.preparation_cost_per_kg, "regeneration_efficiency_pct": x.regeneration_efficiency_pct, "sustainability_score": x.sustainability_score,
                         "last_cycle_removal_pct": last["removal_pct"].astype(float).mean() if last is not None else None, "last_cycle": last["cycle"].max() if last is not None else None,
                         "conditions": {c: [num(c).min(), num(c).max()] if len(num(c)) else None for c in ("c0_mg_l", "ph", "dosage_g_l", "temperature_c")}})
    for v in a.db.scalars(select(LiteratureValue).where(LiteratureValue.project_id == a.pid, LiteratureValue.status == "confirmed")):
        rows.append({"name": v.adsorbent or "Unnamed (paper)", "pollutant": v.pollutant or None, "label": "literature", "n": 1, "removal_pct": v.removal_pct, "capacity_mg_g": v.capacity_mg_g, "equilibrium_min": v.contact_time_min, "paper_id": str(v.paper_id), "page": v.page,
                     "conditions": {"c0_mg_l": [v.c0_mg_l] * 2 if v.c0_mg_l else None, "ph": [v.ph] * 2 if v.ph else None, "dosage_g_l": [v.dosage_g_l] * 2 if v.dosage_g_l else None, "temperature_c": [v.temperature_c] * 2 if v.temperature_c else None}})
    if len(rows) > 1:
        for c, (n, tol) in {"c0_mg_l": ("Initial concentration", 1.25), "dosage_g_l": ("Dose", 1.25)}.items():
            m = [sum(r["conditions"][c]) / 2 for r in rows if r["conditions"].get(c)]
            if m and min(m) > 0 and max(m) / min(m) > tol:
                warn.append(f"{n} differs between materials ({min(m):.3g} to {max(m):.3g}). Removal and capacity depend on it, so the values are not directly comparable.")
        for c, (n, tol) in {"ph": ("pH", .5), "temperature_c": ("Temperature", 3)}.items():
            m = [sum(r["conditions"][c]) / 2 for r in rows if r["conditions"].get(c)]
            if m and max(m) - min(m) > tol:
                warn.append(f"{n} differs between materials ({min(m):.3g} to {max(m):.3g}). Compare at matched conditions.")
        if len({r["pollutant"] for r in rows}) > 1:
            warn.append("The table covers more than one pollutant.")
    return clean({"rows": rows, "warnings": warn, "note": "Removal and capacity are the highest value recorded for each material, at whatever condition gave it."})


class Criterion(In):
    key: str
    weight: float = Field(ge=0, le=100)
    higher_is_better: bool = True


class RankIn(In):
    items: list[dict] = Field(min_length=2, max_length=100)
    criteria: list[Criterion] = Field(min_length=1, max_length=15)


@router.post("/materials/rank", status_code=201)
def rank(b: RankIn, a: Access = Depends(editor)):
    if len({i.get("label") for i in b.items}) > 1:
        raise HTTPException(422, "Rank one data type at a time. Experimental, literature and predicted values are not mixed.")
    d = b.model_dump()
    return store(a, "comparison", applied.VERSION, d, applied.rank(d["items"], d["criteria"]), "Material ranking", b.items[0].get("label") or "experimental")


# ---- treatment and cost ----------------------------------------------------
class Species(In):
    name: str = Field(min_length=1, max_length=100)
    c0_mg_l: float = Field(gt=0)
    target_mg_l: float = Field(ge=0)
    q_m: float | None = Field(None, gt=0)
    k_l: float | None = Field(None, gt=0)
    q_mg_g: float | None = Field(None, gt=0)


class TreatmentIn(In):
    title: str = Field("", max_length=300)
    wastewater: str = Field("", max_length=100)
    matrix: Literal["real", "synthetic"]
    competing_ions: str = Field("", max_length=300)
    volume_l: float = Field(gt=0)
    species: list[Species] = Field(min_length=1, max_length=10)
    unit_cost_per_kg: float | None = Field(None, ge=0)
    reuse_cycles: int = Field(1, ge=1, le=50)
    capacity_retained_pct: float = Field(100, gt=0, le=100)
    currency: str = Field("INR", max_length=5)


@router.post("/analysis/treatment", status_code=201)
def treatment(b: TreatmentIn, a: Access = Depends(editor)):
    out = applied.treatment(b.volume_l, [s.model_dump() for s in b.species], b.unit_cost_per_kg, b.reuse_cycles, b.capacity_retained_pct)
    if b.matrix == "synthetic":
        out["warnings"].insert(0, "Capacity came from synthetic water. Organic matter and competing ions in real wastewater usually lower it.")
    if b.competing_ions:
        out["warnings"].insert(0, f"Competing ions ({b.competing_ions}) are recorded but not modelled. The dose is a lower limit unless capacity was measured with them present.")
    return store(a, "treatment", applied.VERSION, b.model_dump(), out, b.title or "Treatment estimate")


class CostIn(In):
    title: str = Field("", max_length=300)
    adsorbent: str = Field("", max_length=200)
    currency: str = Field("INR", max_length=5)
    price_source: str = Field(min_length=3, max_length=500)
    batch_costs: dict[Literal[tuple(applied.COST_ITEMS)], float | None]
    energy_kwh: float = Field(ge=0)
    energy_price: float = Field(ge=0)
    product_kg: float = Field(gt=0)
    dose_g_l: float = Field(gt=0)
    removed_mg_l: float = Field(gt=0)
    regeneration_per_kg_cycle: float = Field(0, ge=0)
    disposal_per_kg: float = Field(0, ge=0)
    cycles: int = Field(1, ge=1, le=100)
    retained_pct: float = Field(100, gt=0, le=100)
    swing_pct: float = Field(20, gt=0, le=90)
    waste_used_kg: float | None = Field(None, ge=0)
    waste_disposal_avoided_per_kg: float | None = Field(None, ge=0)
    grid_emission_kg_per_kwh: float | None = Field(None, ge=0)


@router.post("/analysis/cost", status_code=201)
def cost(b: CostIn, a: Access = Depends(editor)):
    d = b.model_dump()
    skip = ("title", "adsorbent", "currency", "price_source", "waste_used_kg", "waste_disposal_avoided_per_kg", "grid_emission_kg_per_kwh")
    out = applied.cost(**{k: v for k, v in d.items() if k not in skip})
    s = {}
    if b.grid_emission_kg_per_kwh is not None:
        s["co2_kg_per_kg_adsorbent"] = b.energy_kwh * b.grid_emission_kg_per_kwh / b.product_kg
    if b.waste_used_kg is not None:
        s["waste_diverted_kg_per_kg_adsorbent"] = b.waste_used_kg / b.product_kg
        if b.waste_disposal_avoided_per_kg is not None:
            s["disposal_saving_per_kg_adsorbent"] = b.waste_used_kg * b.waste_disposal_avoided_per_kg / b.product_kg
    out["sustainability"] = s
    if b.grid_emission_kg_per_kwh is not None:
        out["assumptions"].append("CO₂ covers preparation electricity only; it is not a life-cycle assessment.")
    return store(a, "cost", applied.VERSION, d, out, b.title or f"Cost of {b.adsorbent or 'adsorbent'}")
