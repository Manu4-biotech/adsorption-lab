"""Unit conversion with explicit rules. Incompatible or ambiguous conversions raise UnitError."""
VERSION = "units-1.0"


class UnitError(ValueError):
    pass


FACTORS = {
    "mass": {"g": 1, "kg": 1e3, "mg": 1e-3, "µg": 1e-6, "ng": 1e-9},
    "volume": {"L": 1, "mL": 1e-3, "µL": 1e-6, "m³": 1e3},
    "time": {"min": 1, "s": 1 / 60, "h": 60, "day": 1440},
    "mass concentration": {"mg/L": 1, "g/L": 1e3, "µg/L": 1e-3, "ng/L": 1e-6, "mg/mL": 1e3, "µg/mL": 1},
    "molar concentration": {"mmol/L": 1, "mol/L": 1e3, "µmol/L": 1e-3},
    "mass fraction": {"ppm": 1, "ppb": 1e-3, "mg/kg": 1, "µg/g": 1, "µg/kg": 1e-3, "% w/w": 1e4},
    "capacity": {"mg/g": 1, "g/kg": 1, "g/g": 1e3, "mmol/g": None},
    "distribution coefficient": {"L/g": 1, "mL/g": 1e-3, "L/kg": 1e-3},
    "affinity": {"L/mg": 1, "L/g": 1e-3},
    "molar mass": {"g/mol": 1},
    "length": {"µm": 1, "mm": 1e3, "nm": 1e-3},
    "energy": {"kWh": 1, "MJ": 1 / 3.6, "kJ": 1 / 3600},
    "temperature": {"°C": None, "K": None},
    "percentage": {"%": 1, "fraction": 100},
    "number": {"": 1},
}
ALIASES = {"ug/L": "µg/L", "μg/L": "µg/L", "ug": "µg", "ml": "mL", "l": "L", "uL": "µL", "mg/l": "mg/L", "M": "mol/L",
           "mM": "mmol/L", "µM": "µmol/L", "uM": "µmol/L", "hr": "h", "hours": "h", "minutes": "min", "C": "°C",
           "ug/mL": "µg/mL", "mg/ml": "mg/mL", "μg": "µg"}


def canonical(unit: str) -> str:
    unit = (unit or "").strip()
    return ALIASES.get(unit, unit)


def dimension(unit: str) -> str:
    unit = canonical(unit)
    for dim, table in FACTORS.items():
        if unit in table:
            return dim
    raise UnitError(f"Unknown unit '{unit}'.")


def convert(value: float, source: str, target: str, molar_mass: float | None = None,
            matrix: str = "aqueous", density_kg_l: float | None = None) -> tuple[float, list[str]]:
    """Return (converted value, assumptions used)."""
    s, t = canonical(source), canonical(target)
    ds, dt = dimension(s), dimension(t)
    if ds == "temperature" or dt == "temperature":
        if ds != dt:
            raise UnitError(f"Cannot convert {s} to {t}.")
        kelvin = value + 273.15 if s == "°C" else value
        if kelvin < 0:
            raise UnitError("Temperature is below absolute zero.")
        return (kelvin if t == "K" else kelvin - 273.15), []
    if ds == dt == "capacity" and "mmol/g" in (s, t) and s != t:
        if not molar_mass or molar_mass <= 0:
            raise UnitError("Converting between mg/g and mmol/g needs the molar mass.")
        mg_g = value * molar_mass if s == "mmol/g" else value * FACTORS[ds][s]
        return (mg_g / molar_mass if t == "mmol/g" else mg_g / FACTORS[dt][t]), [f"Molar mass {molar_mass:g} g/mol."]
    if ds == dt:
        return (value if s == t else value * FACTORS[ds][s] / FACTORS[dt][t]), []

    conc = {"mass concentration", "molar concentration", "mass fraction"}
    if ds not in conc or dt not in conc:
        raise UnitError(f"Cannot convert {s} ({ds}) to {t} ({dt}).")
    notes: list[str] = []
    if "mass fraction" in (ds, dt):
        if matrix != "aqueous":
            raise UnitError(f"{s} to {t} is not defined for a solid sample. For solids, ppm means mg/kg, "
                            "which is not a solution concentration.")
        rho = density_kg_l if density_kg_l else 1.0
        if rho <= 0:
            raise UnitError("Density must be greater than zero.")
        notes.append(f"ppm is taken as mg per kg of solution; solution density {rho:g} kg/L"
                     + ("." if density_kg_l else " assumed (dilute aqueous solution)."))
    if "molar concentration" in (ds, dt):
        if not molar_mass or molar_mass <= 0:
            raise UnitError("Converting between molar and mass concentration needs the molar mass.")
        notes.append(f"Molar mass {molar_mass:g} g/mol.")
    base = value * FACTORS[ds][s]
    mg_l = base * molar_mass if ds == "molar concentration" else base * rho if ds == "mass fraction" else base
    out = mg_l / molar_mass if dt == "molar concentration" else mg_l / rho if dt == "mass fraction" else mg_l
    return out / FACTORS[dt][t], notes
