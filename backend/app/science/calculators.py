"""Adsorption calculators. Each works in base units; the API converts entered units first."""
import math
from dataclasses import dataclass, field
from typing import Callable

import numpy as np
from scipy import stats

VERSION = "calculators-1.0"
CONC = ["mg/L", "µg/L", "g/L", "ppm", "mmol/L", "mol/L", "µmol/L"]
MASS, VOL = ["g", "mg", "µg", "kg"], ["L", "mL", "µL"]


class CalcError(ValueError):
    pass


@dataclass
class F:
    key: str
    label: str
    units: list[str] = field(default_factory=lambda: [""])
    required: bool = True
    kind: str = "number"  # number | list
    help: str = ""
    default_unit: str = ""


@dataclass
class Calculator:
    id: str
    title: str
    formula: str
    group: str
    fields: list[F]
    fn: Callable
    outputs: dict  # key -> [label, unit]


def positive(v, name):
    if v is None or not math.isfinite(v) or v <= 0:
        raise CalcError(f"{name} must be greater than zero.")
    return v


def nonneg(v, name):
    if v is None or not math.isfinite(v) or v < 0:
        raise CalcError(f"{name} cannot be negative.")
    return v


def _loss(c0, ct):
    positive(c0, "Initial concentration"), nonneg(ct, "Final concentration")
    if ct > c0:
        return ["Final concentration is higher than initial, so the result is negative. "
                "Check for desorption, evaporation, contamination or a dilution-factor error."]
    return []


def removal(c0, ct):
    w = _loss(c0, ct)
    return {"removal": (c0 - ct) / c0 * 100}, [], w


def capacity(c0, ct, volume, mass):
    w = _loss(c0, ct)
    positive(volume, "Solution volume"), positive(mass, "Adsorbent mass")
    if 0 <= (c0 - ct) / c0 < 0.05:
        w.append("Less than 5% of the pollutant was removed; capacity is a small difference between two large "
                 "numbers and is sensitive to analytical error.")
    return ({"q": (c0 - ct) * volume / mass, "removal": (c0 - ct) / c0 * 100},
            ["Solution volume is constant.", "All loss from solution is adsorption (confirm with an adsorbent-free control)."], w)


def distribution(c0, ce, volume, mass):
    out, a, w = capacity(c0, ce, volume, mass)
    if ce == 0:
        raise CalcError("Kd is undefined when the equilibrium concentration is zero. "
                        "If the reading was below the detection limit, report Kd as greater than the value at that limit.")
    return {"kd": out["q"] / ce, "kd_ml_g": out["q"] / ce * 1000, "q": out["q"]}, a + ["The system is at equilibrium."], w


def mass_balance(c0, cf, volume, mass, q_solid):
    positive(c0, "Initial concentration"), nonneg(cf, "Final concentration")
    positive(volume, "Solution volume"), positive(mass, "Adsorbent mass"), nonneg(q_solid, "Measured solid loading")
    m0, ml, ms = c0 * volume, cf * volume, q_solid * mass
    closure = (ml + ms) / m0 * 100
    w = [] if 90 <= closure <= 110 else [f"Closure is {closure:.1f}%, outside 90–110%. Look for wall losses, "
                                          "precipitation, incomplete digestion or volatilisation."]
    return ({"initial_mg": m0, "solution_mg": ml, "solid_mg": ms, "unaccounted_mg": m0 - ml - ms, "closure": closure},
            ["Solid loading was measured independently, for example by acid digestion."], w)


def dilution(c1, c2, v2):
    positive(c1, "Stock concentration"), positive(c2, "Target concentration"), positive(v2, "Final volume")
    if c2 > c1:
        raise CalcError("The target concentration is higher than the stock. Dilution cannot increase concentration.")
    v1 = c1 and c2 * v2 / c1
    w = ["Transfer volume is below 100 µL; use an intermediate dilution to limit pipetting error."] if v1 < 1e-4 else []
    return {"v1_ml": v1 * 1000, "diluent_ml": (v2 - v1) * 1000, "factor": c1 / c2}, ["Volumes are additive."], w


def stock(conc, volume, analyte_mass, salt_mass, atoms, purity):
    positive(conc, "Concentration"), positive(volume, "Volume"), positive(analyte_mass, "Analyte molar mass")
    positive(salt_mass, "Salt molar mass"), positive(atoms, "Analyte atoms per formula unit")
    if not 0 < purity <= 100:
        raise CalcError("Purity must be above 0 and at most 100%.")
    if atoms * analyte_mass > salt_mass * 1.0001:
        raise CalcError("The analyte would weigh more than the whole salt. Check the molar masses and atom count.")
    frac = atoms * analyte_mass / salt_mass
    g = conc * volume / 1000 / frac / (purity / 100)
    w = ["Mass is below 10 mg; weigh a larger amount and dilute."] if g < 0.01 else []
    return {"mass_g": g, "analyte_fraction": frac * 100}, ["Use the molar mass of the salt as weighed, including water of hydration."], w


def series(c1, targets, v2):
    positive(c1, "Stock concentration"), positive(v2, "Volume of each standard")
    rows = []
    for c in targets:
        nonneg(c, "Target concentration")
        if c > c1:
            raise CalcError(f"Target {c:g} mg/L is above the stock concentration.")
        rows.append({"target_mg_l": c, "stock_ml": c * v2 / c1 * 1000, "diluent_ml": (v2 - c * v2 / c1) * 1000})
    return {"table": rows}, ["Each standard is made directly from the stock."], []


def yield_(raw, product):
    positive(raw, "Raw mass"), nonneg(product, "Product mass")
    w = ["Yield is above 100%. Check for residual moisture or activating agent."] if product > raw else []
    return {"yield": product / raw * 100}, ["Both masses are on the same moisture basis."], w


def spike(unspiked, spiked, added):
    nonneg(unspiked, "Unspiked result"), nonneg(spiked, "Spiked result"), positive(added, "Added concentration")
    r = (spiked - unspiked) / added * 100
    w = [] if 80 <= r <= 120 else ["Recovery is outside 80–120%, a common screening range. Your method's own limits take precedence."]
    return {"recovery": r}, ["Spike volume is negligible or already corrected for."], w


def replicates(values, confidence=95):
    v = np.asarray(values, float)
    if len(v) < 2:
        raise CalcError("Enter at least two replicate values.")
    if not 50 <= confidence < 100:
        raise CalcError("Confidence level must be from 50 to below 100%.")
    mean, sd = v.mean(), v.std(ddof=1)
    se = sd / math.sqrt(len(v))
    half = stats.t.ppf(0.5 + confidence / 200, len(v) - 1) * se
    out = {"n": len(v), "mean": mean, "sd": sd, "se": se, "ci_low": mean - half, "ci_high": mean + half,
           "rsd": sd / abs(mean) * 100 if mean else None}
    w = []
    if len(v) == 2:
        w.append("With two replicates the confidence interval is very wide (1 degree of freedom).")
    if not mean:
        w.append("RSD is undefined because the mean is zero.")
    return out, ["Sample standard deviation (n − 1).", "Replicates are independent and roughly normal; the interval uses Student's t."], w


C0 = F("c0", "Initial concentration, C₀", CONC)
MM = F("molar_mass", "Molar mass (molar units only)", ["g/mol"], required=False)
V, M = F("volume", "Solution volume, V", VOL, default_unit="mL"), F("mass", "Adsorbent mass, m", MASS)
Q_OUT = {"q": ["Capacity", "mg/g"], "removal": ["Removal", "%"]}

CALCULATORS = {c.id: c for c in [
    Calculator("removal", "Removal efficiency", "Removal (%) = (C₀ − Cₜ) / C₀ × 100", "Adsorption",
               [C0, F("ct", "Final concentration, Cₜ", CONC), MM], removal, {"removal": ["Removal", "%"]}),
    Calculator("capacity_t", "Capacity at time t", "qₜ = (C₀ − Cₜ) V / m", "Adsorption",
               [C0, F("ct", "Concentration at time t, Cₜ", CONC), V, M, MM], capacity, Q_OUT),
    Calculator("capacity_e", "Equilibrium capacity", "qₑ = (C₀ − Cₑ) V / m", "Adsorption",
               [C0, F("ct", "Equilibrium concentration, Cₑ", CONC), V, M, MM], capacity, Q_OUT),
    Calculator("kd", "Distribution coefficient", "K_d = qₑ / Cₑ", "Adsorption",
               [C0, F("ce", "Equilibrium concentration, Cₑ", CONC), V, M, MM], distribution,
               {"kd": ["K_d", "L/g"], "kd_ml_g": ["K_d", "mL/g"], "q": ["qₑ", "mg/g"]}),
    Calculator("mass_balance", "Mass balance", "C₀V = C_f V + q_solid m", "Adsorption",
               [C0, F("cf", "Final concentration", CONC), V, M, F("q_solid", "Measured loading on solid", ["mg/g"]), MM], mass_balance,
               {"initial_mg": ["Initial", "mg"], "solution_mg": ["Left in solution", "mg"], "solid_mg": ["On solid", "mg"],
                "unaccounted_mg": ["Unaccounted", "mg"], "closure": ["Closure", "%"]}),
    Calculator("dilution", "Dilution", "C₁V₁ = C₂V₂", "Solutions",
               [F("c1", "Stock concentration, C₁", CONC), F("c2", "Target concentration, C₂", CONC),
                F("v2", "Final volume, V₂", VOL, default_unit="mL"), MM], dilution,
               {"v1_ml": ["Stock to take", "mL"], "diluent_ml": ["Diluent to add", "mL"], "factor": ["Dilution factor", "×"]}),
    Calculator("stock", "Stock solution from a salt", "m = C V M_salt / (n M_analyte × purity)", "Solutions",
               [F("conc", "Analyte concentration wanted", ["mg/L", "g/L"]), F("volume", "Volume to prepare", VOL),
                F("analyte_mass", "Molar mass of analyte", ["g/mol"], help="Cr 51.996"),
                F("salt_mass", "Molar mass of salt", ["g/mol"], help="K₂Cr₂O₇ 294.185"),
                F("atoms", "Analyte atoms per formula unit", help="2 for K₂Cr₂O₇"), F("purity", "Purity", ["%"])], stock,
               {"mass_g": ["Salt to weigh", "g"], "analyte_fraction": ["Analyte in salt", "% w/w"]}),
    Calculator("series", "Working standards", "V_stock = C_target V / C_stock", "Solutions",
               [F("c1", "Stock concentration", ["mg/L", "g/L"]), F("targets", "Target concentrations", ["mg/L", "µg/L"], kind="list"),
                F("v2", "Volume of each standard", VOL, default_unit="mL")], series, {"table": ["Preparation table", ""]}),
    Calculator("yield", "Adsorbent yield", "Yield (%) = m_product / m_raw × 100", "Quality",
               [F("raw", "Dry raw mass", MASS), F("product", "Product mass", MASS)], yield_, {"yield": ["Yield", "%"]}),
    Calculator("spike", "Spike recovery", "Recovery (%) = (C_spiked − C_unspiked) / C_added × 100", "Quality",
               [F("unspiked", "Unspiked result", ["mg/L", "µg/L"]), F("spiked", "Spiked result", ["mg/L", "µg/L"]),
                F("added", "Concentration added", ["mg/L", "µg/L"])], spike, {"recovery": ["Recovery", "%"]}),
    Calculator("replicates", "Replicate statistics", "x̄ ± t(1−α/2, n−1) · s / √n", "Quality",
               [F("values", "Replicate values", [""], kind="list"), F("confidence", "Confidence level", ["%"], required=False)], replicates,
               {"n": ["n", ""], "mean": ["Mean", ""], "sd": ["Standard deviation", ""], "se": ["Standard error", ""],
                "rsd": ["RSD", "%"], "ci_low": ["CI lower", ""], "ci_high": ["CI upper", ""]}),
]}


def specs() -> list[dict]:
    return [{"id": c.id, "title": c.title, "formula": c.formula, "group": c.group, "outputs": c.outputs,
             "fields": [vars(f) | {"default_unit": f.default_unit or f.units[0]} for f in c.fields]}
            for c in CALCULATORS.values()]


def run(cid: str, values: dict) -> dict:
    """values: {key: {"value": number or list, "unit": str}}"""
    from .units import UnitError, canonical, convert
    calc = CALCULATORS.get(cid)
    if not calc:
        raise CalcError("Unknown calculator.")
    mm = (values.get("molar_mass") or {}).get("value")
    args, notes = {}, []
    for f in calc.fields:
        item = values.get(f.key) or {}
        v = item.get("value")
        if v is None or v == "" or v == []:
            if f.required:
                raise CalcError(f"{f.label} is required.")
            continue
        if f.key == "molar_mass":
            continue
        unit = canonical(item.get("unit") or f.units[0])
        if unit not in f.units:
            raise CalcError(f"{f.label} cannot be entered in '{unit}'. Use {', '.join(f.units)}.")
        try:
            many = v if f.kind == "list" else [v]
            got = [convert(float(x), unit, f.units[0], molar_mass=mm) for x in many]
        except (UnitError, TypeError, ValueError) as e:
            raise CalcError(f"{f.label}: {e}")
        notes += [n for g in got for n in g[1]]
        args[f.key] = [g[0] for g in got] if f.kind == "list" else got[0][0]
    out, assumptions, warnings = calc.fn(**args)
    return {"outputs": out, "assumptions": list(dict.fromkeys(assumptions + notes)), "warnings": warnings,
            "labels": calc.outputs, "formula": calc.formula}
