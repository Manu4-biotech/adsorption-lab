import re
import uuid
from typing import Literal

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile
from pydantic import Field
from sqlalchemy import select

from ..models import DataImport, Experiment, Measurement, Sample, UploadedFile
from ..science.units import UnitError, canonical, convert
from ..security import Access, editor, viewer
from ..services import frames
from ..services import storage as st
from ..services.crud import In, check_links
from ..services.reports import xlsx
from ..util import audit, clean, get_scoped, to_dict

router = APIRouter(prefix="/projects/{pid}/measurements", tags=["measurements"])
imports = APIRouter(prefix="/projects/{pid}/imports", tags=["imports"])
Label = Literal["experimental", "literature", "simulated"]
# field: (stored unit, accepted units)
CONC = ["mg/L", "µg/L", "g/L", "ppm", "ppb", "mmol/L", "mol/L", "µmol/L"]
FIELDS = {"c0_mg_l": ("mg/L", CONC), "ct_mg_l": ("mg/L", CONC), "volume_l": ("L", ["mL", "L", "µL"]), "mass_g": ("g", ["g", "mg", "µg", "kg"]), "time_min": ("min", ["min", "h", "s", "day"]),
          "ph": ("", [""]), "temperature_c": ("°C", ["°C", "K"]), "replicate": ("", [""])}
SHORT = {"c0_mg_l": "c0", "ct_mg_l": "ct", "volume_l": "volume", "mass_g": "mass", "time_min": "time", "ph": "ph", "temperature_c": "temperature", "replicate": "replicate"}
GUESS = {"c0_mg_l": r"^(c0|c_?o|ci|initial)", "ct_mg_l": r"^(ct|ce|cf|final|equil|residual)", "volume_l": r"^(v$|vol)", "mass_g": r"^(m$|mass|dose|weight|adsorbent.?(mass|w))",
         "time_min": r"^(t$|time|contact)", "ph": r"^p_?h", "temperature_c": r"^temp", "replicate": r"^(rep|run|trial)"}


class Entry(In):
    """Values with the units they were entered in."""
    c0: float | None = None
    c0_unit: str = "mg/L"
    ct: float | None = None
    ct_unit: str = "mg/L"
    volume: float | None = None
    volume_unit: str = "mL"
    mass: float | None = None
    mass_unit: str = "g"
    time: float | None = None
    time_unit: str = "min"
    temperature: float | None = None
    temperature_unit: str = "°C"
    ph: float | None = None
    replicate: int | None = Field(None, ge=1)
    is_equilibrium: bool = False
    sample_id: uuid.UUID | None = None
    notes: str = ""


class Batch(In):
    experiment_id: uuid.UUID
    label: Label = "experimental"
    fill_from_plan: bool = True
    rows: list[Entry] = Field(min_length=1, max_length=2000)


def normalise(entry: dict, exp: Experiment, molar: float | None, fill: bool) -> tuple[dict, dict, list[str]]:
    """Convert to stored units, keep what was typed, and flag problems. Raises UnitError for impossible units."""
    vals, orig, flags = {}, {}, []
    for f, (base, units) in FIELDS.items():
        k = SHORT[f]
        v = entry.get(k)
        if v is None:
            vals[f] = None
            continue
        u = canonical(entry.get(k + "_unit") or units[0]) if units != [""] else ""
        if u not in units:
            raise UnitError(f"'{u}' is not a valid unit for {k}.")
        orig[k] = {"value": v, "unit": u}
        if base:
            vals[f], notes = convert(float(v), u, base, molar_mass=molar)
            if notes:
                orig[k]["assumptions"] = notes
        else:
            vals[f] = v
    c = exp.conditions
    if fill:
        vol = vals["volume_l"] or (c.volume_ml / 1000 if c.volume_ml else None)
        plan = {"c0_mg_l": c.c0_mg_l, "volume_l": vol, "mass_g": c.dosage_g_l * vol if c.dosage_g_l and vol else None, "ph": c.ph, "temperature_c": c.temperature_c}
        for f, v in plan.items():
            if vals[f] is None and v is not None:
                vals[f] = v
                flags.append(f"{SHORT[f]}_from_plan")
    c0, ct = vals["c0_mg_l"], vals["ct_mg_l"]
    if ct is None:
        flags.append("missing_ct")
    elif ct < 0:
        flags.append("negative_ct")
    if c0 is None:
        flags.append("missing_c0")
    elif c0 <= 0:
        flags.append("nonpositive_c0")
    elif ct is not None and ct > c0:
        flags.append("ct_above_c0")
    for f, n in (("mass_g", "mass"), ("volume_l", "volume")):
        if vals[f] is None:
            flags.append(f"missing_{n}")
        elif vals[f] <= 0:
            flags.append(f"nonpositive_{n}")
    if vals["ph"] is not None and not 0 <= vals["ph"] <= 14:
        flags.append("ph_out_of_range")
    if vals["time_min"] is not None and vals["time_min"] < 0:
        flags.append("negative_time")
    return vals, orig, flags


def key(exp_id, v) -> tuple:
    r = lambda x: None if x is None else round(float(x), 9)  # noqa: E731
    return (str(exp_id), *[r(v[f]) for f in FIELDS])


def existing(a: Access, exp_id) -> set:
    return {key(m.experiment_id, {f: getattr(m, f) for f in FIELDS}) for m in a.db.scalars(select(Measurement).where(Measurement.project_id == a.pid, Measurement.experiment_id == exp_id, Measurement.superseded_by.is_(None)))}


def molar_mass(a: Access, e: Experiment) -> float | None:
    from ..models import Pollutant
    p = a.db.get(Pollutant, e.conditions.pollutant_id) if e.conditions.pollutant_id else None
    return p.molar_mass_g_mol if p else None


@router.get("")
def list_(experiment_id: uuid.UUID | None = None, label: str | None = None, a: Access = Depends(viewer)):
    df = frames.measurements(a.db, a.pid, [experiment_id] if experiment_id else None, [label] if label else None, include_flagged=True)
    return {"rows": [clean(r) for r in df.astype(object).where(df.notna(), None).to_dict("records")] if len(df) else [], "dataset_version": frames.dataset_version(df)}


@router.post("", status_code=201)
def create(body: Batch, a: Access = Depends(editor)):
    e = get_scoped(a.db, Experiment, a.pid, body.experiment_id, "Experiment")
    if e.is_template:
        raise HTTPException(422, "A template cannot hold measurements. Create an experiment from it first.")
    mm, seen, out, dup = molar_mass(a, e), existing(a, e.id), [], 0
    for i, r in enumerate(body.rows, 1):
        d = r.model_dump()
        check_links(a, {"sample_id": d["sample_id"]})
        try:
            v, orig, flags = normalise(d, e, mm, body.fill_from_plan)
        except UnitError as x:
            raise HTTPException(422, f"Row {i}: {x}")
        if key(e.id, v) in seen:
            flags.append("possible_duplicate")
            dup += 1
        seen.add(key(e.id, v))
        m = Measurement(project_id=a.pid, created_by=a.user.id, experiment_id=e.id, label=body.label, original=orig, flags=flags, is_equilibrium=r.is_equilibrium, sample_id=r.sample_id, notes=r.notes, **v)
        a.db.add(m)
        out.append(m)
    a.db.flush()
    audit(a.db, a.user, a.pid, "create", "measurements", e.id, code=e.code, rows=len(out))
    a.db.commit()
    return {"created": len(out), "possible_duplicates": dup, "rows": [to_dict(m) for m in out]}


class Correction(Entry):
    reason: str = Field(min_length=3, max_length=1000)
    exclude: bool = False


@router.post("/{id}/correct", status_code=201)
def correct(id: uuid.UUID, body: Correction, a: Access = Depends(editor)):
    """Adds a corrected copy and points the original at it. The original stays readable."""
    old = a.db.scalar(select(Measurement).where(Measurement.id == id, Measurement.project_id == a.pid).with_for_update())
    if not old:
        raise HTTPException(404, "Measurement not found.")
    if old.superseded_by:
        raise HTTPException(409, "This measurement was already corrected. Correct its latest version.")
    e = a.db.get(Experiment, old.experiment_id)
    d = body.model_dump()
    check_links(a, {"sample_id": d["sample_id"]})
    if body.exclude:
        v, orig, flags = {f: getattr(old, f) for f in FIELDS}, old.original, [*old.flags, "excluded"]
    else:
        v, orig, flags = normalise(d, e, molar_mass(a, e), False)
    new = Measurement(project_id=a.pid, created_by=a.user.id, experiment_id=old.experiment_id, label=old.label, import_id=old.import_id, source_row=old.source_row, original=orig, flags=flags,
                      is_equilibrium=old.is_equilibrium if body.exclude else body.is_equilibrium, sample_id=d["sample_id"] or old.sample_id, notes=body.notes or old.notes, correction_reason=body.reason, **v)
    a.db.add(new)
    a.db.flush()
    old.superseded_by = new.id
    audit(a.db, a.user, a.pid, "exclude" if body.exclude else "correct", "measurement", old.id, replaced_by=new.id, reason=body.reason)
    a.db.commit()
    return to_dict(new)


@router.get("/{id}/history")
def history(id: uuid.UUID, a: Access = Depends(viewer)):
    m = get_scoped(a.db, Measurement, a.pid, id, "Measurement")
    chain = [m]
    while p := a.db.scalar(select(Measurement).where(Measurement.superseded_by == chain[-1].id)):
        chain.append(p)
    f = a.db.get(UploadedFile, a.db.get(DataImport, m.import_id).file_id) if m.import_id else None
    return {"versions": [to_dict(x) for x in chain], "file": {"id": str(f.id), "filename": f.filename, "row": m.source_row} if f else None}


@router.get("/export")
def export(format: Literal["csv", "xlsx"] = "csv", a: Access = Depends(viewer)):
    df = frames.measurements(a.db, a.pid, include_flagged=True).drop(columns=["id", "experiment_id", "adsorbent_id"], errors="ignore")
    if "flags" in df:
        df["flags"] = df["flags"].map("; ".join)
    name = f"{a.project.code}-measurements"
    if format == "csv":
        from ..services.reports import _cell
        for c in df.select_dtypes(exclude="number"):
            df[c] = df[c].map(_cell)
        return Response("\ufeff" + df.to_csv(index=False), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{name}.csv"'})
    rows = df.astype(object).where(df.notna(), None).values.tolist()
    return Response(xlsx({"Measurements": (list(df.columns), rows)}), media_type=st.TYPES[".xlsx"], headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


# ---- file import -----------------------------------------------------------
@imports.post("/preview", status_code=201)
async def preview(file: UploadFile, a: Access = Depends(editor)):
    name, data, ext = await st.receive(file, {".csv", ".xlsx", ".txt"})
    df, sheets = frames.read_table(data, ext)
    f = st.save(a.db, a, name, data, ext, "data import")
    audit(a.db, a.user, a.pid, "upload", "file", f.id, title=name, sha256=f.sha256)
    a.db.commit()
    return {"file_id": str(f.id), "filename": name, "sheets": sheets} | _peek(df)


def _peek(df: pd.DataFrame) -> dict:
    guess = {}
    for f, p in GUESS.items():
        c = next((c for c in df.columns if re.search(p, c.strip(), re.I) and c not in [g["column"] for g in guess.values()]), None)
        if c:
            u = re.search(r"[(\[]\s*([^)\]]+?)\s*[)\]]", c)
            u = canonical(u.group(1)) if u else ""
            guess[f] = {"column": c, "unit": u if u in FIELDS[f][1] else FIELDS[f][1][0]}
    h = df.head(20)
    return {"columns": list(df.columns), "n_rows": len(df), "rows": [clean(r) for r in h.astype(object).where(h.notna(), None).values.tolist()], "guess": guess,
            "missing": {c: int(df[c].isna().sum()) for c in df.columns}, "fields": {k: v[1] for k, v in FIELDS.items()}}


@imports.get("/{file_id}/sheet")
def sheet(file_id: uuid.UUID, name: str, a: Access = Depends(viewer)):
    f = get_scoped(a.db, UploadedFile, a.pid, file_id, "File")
    return _peek(frames.read_table(st.storage().get(f.storage_key), "." + f.storage_key.rsplit(".", 1)[-1], name)[0])


class Col(In):
    column: str
    unit: str = ""


class ImportIn(In):
    file_id: uuid.UUID
    sheet: str | None = None
    experiment_id: uuid.UUID
    label: Label = "experimental"
    mapping: dict[str, Col]
    is_equilibrium: bool = False
    fill_from_plan: bool = True
    skip_duplicates: bool = True
    dry_run: bool = True


@imports.post("")
def run_import(body: ImportIn, a: Access = Depends(editor)):
    f = get_scoped(a.db, UploadedFile, a.pid, body.file_id, "File")
    e = get_scoped(a.db, Experiment, a.pid, body.experiment_id, "Experiment")
    bad = set(body.mapping) - set(FIELDS)
    if bad or "ct_mg_l" not in body.mapping:
        raise HTTPException(422, f"Unknown field: {', '.join(bad)}." if bad else "Choose the column that holds the measured concentration.")
    df, _ = frames.read_table(st.storage().get(f.storage_key), "." + f.storage_key.rsplit(".", 1)[-1], body.sheet)
    lost = [c.column for c in body.mapping.values() if c.column not in df.columns]
    if lost:
        raise HTTPException(422, f"Column not in the file: {', '.join(lost)}.")
    mm, seen, good, rejected, dups, flagged = molar_mass(a, e), existing(a, e.id), [], [], [], []
    for idx, r in df.iterrows():
        n, entry, err = int(idx) + 2, {}, None  # row number as seen in the spreadsheet
        for fld, c in body.mapping.items():
            v = r[c.column]
            if pd.isna(v) or (isinstance(v, str) and not v.strip()):
                continue
            try:
                entry[SHORT[fld]] = float(v) if fld != "replicate" else int(float(v))
            except (TypeError, ValueError):
                err = f"'{str(v)[:40]}' in column {c.column} is not a number"
            entry[SHORT[fld] + "_unit"] = c.unit
        if not err:
            try:
                v, orig, flags = normalise(entry, e, mm, body.fill_from_plan)
            except UnitError as x:
                raise HTTPException(422, str(x))  # a unit problem affects every row
        if err:
            rejected.append({"row": n, "reason": err})
            continue
        if key(e.id, v) in seen:
            dups.append(n)
            if body.skip_duplicates:
                continue
            flags.append("possible_duplicate")
        seen.add(key(e.id, v))
        real = [x for x in flags if not x.endswith("_from_plan")]
        if real:
            flagged.append({"row": n, "flags": real})
        good.append((n, v, orig, flags))
    summary = {"rows_in_file": len(df), "accepted": len(good), "rejected": rejected, "duplicate_rows": dups, "flagged": flagged, "filled_from_plan": sorted({x for g in good for x in g[3] if x.endswith("_from_plan")})}
    if body.dry_run or not good:
        return {"committed": False, **summary}
    imp = DataImport(project_id=a.pid, created_by=a.user.id, file_id=f.id, experiment_id=e.id, mapping=body.model_dump(mode="json"), summary=summary)
    a.db.add(imp)
    a.db.flush()
    a.db.add_all([Measurement(project_id=a.pid, created_by=a.user.id, experiment_id=e.id, import_id=imp.id, source_row=n, label=body.label, original=o, flags=fl, is_equilibrium=body.is_equilibrium, **v) for n, v, o, fl in good])
    audit(a.db, a.user, a.pid, "import", "measurements", imp.id, code=e.code, rows=len(good), file=f.filename)
    a.db.commit()
    return {"committed": True, "import_id": str(imp.id), **summary}
