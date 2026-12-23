"""Van't Hoff analysis from a dimensionless equilibrium constant."""
import math

import numpy as np
from scipy import stats

VERSION = "thermodynamics-1.0"
R = 8.314462618

ROUTES = {
    "langmuir": "K° = K_L (L/mg) × 1000 × M (g/mol) × C° (1 mol/L) / γ, with γ = 1",
    "kd": "K° = K_d (L/g) × 1000 g/L (solution density)",
    "dimensionless": "K° entered directly",
}


def analyse(points: list[dict], route: str, molar_mass: float | None = None) -> dict:
    """points: [{"temperature_c": T, "k": K}] with K in the unit the route expects."""
    if route not in ROUTES:
        raise ValueError("Unknown equilibrium-constant route.")
    t = np.array([p["temperature_c"] for p in points], float) + 273.15
    k = np.array([p["k"] for p in points], float)
    if len(set(t.round(2))) < 3:
        raise ValueError("Enthalpy and entropy need equilibrium constants at three or more different temperatures.")
    if (k <= 0).any():
        raise ValueError("Every equilibrium constant must be greater than zero.")
    if (t <= 0).any():
        raise ValueError("Temperature is below absolute zero.")
    warnings = []
    if route == "langmuir":
        if not molar_mass or molar_mass <= 0:
            raise ValueError("The Langmuir route needs the molar mass of the adsorbate to make K_L dimensionless.")
        k0 = k * 1000 * molar_mass
        warnings.append("Assumes the Langmuir model describes the isotherm at every temperature.")
    elif route == "kd":
        k0 = k * 1000
        warnings.append("K_d depends on concentration unless uptake is linear. A K_d from one concentration is not a true equilibrium "
                        "constant; extrapolate K_d to zero coverage, or use the Langmuir route.")
    else:
        k0 = k
        warnings.append("Confirm that the constant is dimensionless. A constant with units gives meaningless ΔG° and ΔS°.")
    r = stats.linregress(1 / t, np.log(k0))
    n = len(t)
    tc = stats.t.ppf(0.975, n - 2)
    dh, ds = -r.slope * R / 1000, r.intercept * R
    seh, ses = r.stderr * R / 1000, r.intercept_stderr * R
    if n - 2 < 2:
        warnings.append("One residual degree of freedom: the intervals are very wide. Add temperatures.")
    if t.max() - t.min() < 15:
        warnings.append("Temperatures span less than 15 K, so ΔH° and ΔS° are poorly constrained.")
    if r.rvalue ** 2 < 0.9:
        warnings.append(f"The van't Hoff plot is not clearly linear (R² = {r.rvalue ** 2:.3f}). ΔH° may change with temperature.")
    ci = [dh - tc * seh, dh + tc * seh]
    if ci[0] <= 0 <= ci[1]:
        warnings.append("The interval for ΔH° includes zero, so the data do not show whether adsorption is endothermic or exothermic.")
    return {"dH_kJ_mol": dh, "dH_ci": ci, "dS_J_mol_K": ds, "dS_ci": [ds - tc * ses, ds + tc * ses], "r2": r.rvalue ** 2,
            "rows": [{"temperature_k": a, "K0": b, "lnK0": math.log(b), "dG_kJ_mol": -R * a * math.log(b) / 1000,
                      "dG_from_fit_kJ_mol": dh - a * ds / 1000} for a, b in zip(t, k0)],
            "plot": {"x": (1000 / t).tolist(), "y": np.log(k0).tolist(),
                     "fit_x": [float(1000 / t.max()), float(1000 / t.min())],
                     "fit_y": [float(r.intercept + r.slope / t.max()), float(r.intercept + r.slope / t.min())]},
            "warnings": warnings,
            "assumptions": [ROUTES[route] + ".", "ΔG° = −RT ln K°; ln K° = −ΔH°/RT + ΔS°/R.", "ΔH° and ΔS° are constant over the range.",
                            "ΔH° alone does not separate physisorption from chemisorption."]}
