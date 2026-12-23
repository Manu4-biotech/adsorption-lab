"""Turn stored measurements into analysis-ready tables. Derived columns are computed on read and never stored over raw data."""
import io

import pandas as pd
from sqlalchemy import select

from ..models import Adsorbent, Experiment, Measurement, Pollutant
from ..models import ExperimentCondition as EC
from ..util import digest

UNUSABLE = {"missing_ct", "missing_c0", "negative_ct", "nonpositive_c0", "nonpositive_mass", "nonpositive_volume", "excluded"}


def read_table(data: bytes, ext: str, sheet: str | None = None) -> tuple[pd.DataFrame, list[str]]:
    try:
        if ext == ".xlsx":
            book = pd.ExcelFile(io.BytesIO(data), engine="openpyxl")
            name = sheet or book.sheet_names[0]
            if name not in book.sheet_names:
                raise ValueError(f"No sheet called '{name}'.")
            df, sheets = book.parse(name), list(book.sheet_names)
        else:
            text = data.decode("utf-8-sig", errors="replace")
            df, sheets = pd.read_csv(io.StringIO(text), sep=None, engine="python"), []
    except ValueError:
        raise
    except Exception as e:
        raise ValueError(f"The table could not be read: {e}")
    df = df.dropna(how="all").dropna(axis=1, how="all")
    df.columns = [str(c).strip() for c in df.columns]
    if df.empty:
        raise ValueError("The table has no data rows.")
    if len(set(df.columns)) < len(df.columns):
        raise ValueError("Two columns have the same name. Rename one and upload again.")
    if len(df) > 100_000 or len(df.columns) > 300:
        raise ValueError("The table is too large (limit 100,000 rows and 300 columns).")
    return df, sheets


def measurements(db, pid, experiment_ids=None, labels=None, include_flagged=False) -> pd.DataFrame:
    q = (select(Measurement, Experiment, Adsorbent, Pollutant).join(Experiment, Experiment.id == Measurement.experiment_id)
         .outerjoin(EC, EC.experiment_id == Experiment.id).outerjoin(Adsorbent, Adsorbent.id == Experiment.adsorbent_id)
         .outerjoin(Pollutant, Pollutant.id == EC.pollutant_id)
         .where(Measurement.project_id == pid, Measurement.superseded_by.is_(None)).order_by(Measurement.created_at, Measurement.source_row))
    if experiment_ids:
        q = q.where(Measurement.experiment_id.in_(experiment_ids))
    if labels:
        q = q.where(Measurement.label.in_(labels))
    rows = []
    for m, e, a, p in db.execute(q).unique():
        c = e.conditions
        usable = not (set(m.flags) & UNUSABLE)
        if not usable and not include_flagged:
            continue
        ok = usable and m.c0_mg_l and m.ct_mg_l is not None
        qv = (m.c0_mg_l - m.ct_mg_l) * m.volume_l / m.mass_g if ok and m.volume_l and m.mass_g else None
        rows.append({"id": str(m.id), "experiment": e.code, "experiment_id": str(e.id), "experiment_title": e.title, "label": m.label, "replicate": m.replicate,
                     "adsorbent": a.name if a else None, "adsorbent_id": str(a.id) if a else None, "biomass": a.biomass if a else None,
                     "pyrolysis_temp_c": (c.pyrolysis_temp_c or (a.pyrolysis_temp_c if a else None)), "surface_area_m2_g": a.surface_area_m2_g if a else None,
                     "pore_volume_cm3_g": a.pore_volume_cm3_g if a else None, "pollutant": p.name if p else None,
                     "time_min": m.time_min, "c0_mg_l": m.c0_mg_l, "ct_mg_l": m.ct_mg_l, "volume_l": m.volume_l, "mass_g": m.mass_g,
                     "dosage_g_l": m.mass_g / m.volume_l if m.mass_g and m.volume_l else None, "ph": m.ph, "temperature_c": m.temperature_c, "cycle": c.cycle,
                     "is_equilibrium": m.is_equilibrium, "removal_pct": (m.c0_mg_l - m.ct_mg_l) / m.c0_mg_l * 100 if ok else None, "q_mg_g": qv,
                     "flags": m.flags, "source": f"row {m.source_row}" if m.source_row else "manual entry"})
    return pd.DataFrame(rows)


def dataset_version(df: pd.DataFrame) -> str:
    """Identifies exactly which raw rows an analysis used."""
    return digest(sorted(df["id"].tolist()))[:16] if len(df) else ""
