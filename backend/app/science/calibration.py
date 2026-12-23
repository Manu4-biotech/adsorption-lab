"""UV-Vis calibration by ordinary least squares, and back-calculation with its uncertainty."""
import math

import numpy as np
from scipy import stats

VERSION = "calibration-1.0"


def fit(points: list[dict], blanks: list[float] | None = None) -> dict:
    """points: [{"conc": mg/L, "abs": A}]. Absorbances are blank-corrected with the mean blank when blanks are given."""
    x = np.array([p["conc"] for p in points], float)
    raw = np.array([p["abs"] for p in points], float)
    if len(x) < 3 or len(set(x)) < 3:
        raise ValueError("A calibration needs at least three different concentrations.")
    if (x < 0).any():
        raise ValueError("Calibration concentrations cannot be negative.")
    blanks = [float(b) for b in (blanks or [])]
    blank = float(np.mean(blanks)) if blanks else 0.0
    y = raw - blank
    r = stats.linregress(x, y)
    if r.slope <= 0:
        raise ValueError("The calibration slope is not positive, so absorbance does not rise with concentration.")
    n = len(x)
    res = y - (r.slope * x + r.intercept)
    syx = math.sqrt(float(res @ res) / (n - 2))
    r2 = r.rvalue ** 2
    t = stats.t.ppf(0.975, n - 2)
    warnings = []
    if len(set(x)) < 5:
        warnings.append("Fewer than five concentration levels; linearity is only weakly tested.")
    if r2 < 0.995:
        warnings.append(f"R² is {r2:.4f}. Inspect the residuals for curvature or an outlying standard.")
    if raw.max() > 1.5:
        warnings.append("Some absorbances exceed 1.5, where stray light often breaks linearity.")
    out = {"slope": r.slope, "intercept": r.intercept, "slope_se": r.stderr, "intercept_se": r.intercept_stderr,
           "slope_ci": [r.slope - t * r.stderr, r.slope + t * r.stderr],
           "intercept_ci": [r.intercept - t * r.intercept_stderr, r.intercept + t * r.intercept_stderr],
           "r2": r2, "n": n, "syx": syx, "blank": blank, "range": [float(x.min()), float(x.max())],
           "mean_x": float(x.mean()), "mean_y": float(y.mean()), "sxx": float(((x - x.mean()) ** 2).sum()),
           "residuals": res.tolist(), "warnings": warnings}
    if len(blanks) >= 3:
        s, basis = float(np.std(blanks, ddof=1)), f"standard deviation of {len(blanks)} blanks"
    else:
        s, basis = syx, "residual standard deviation of the calibration line"
    if s > 0:
        out |= {"lod": 3.3 * s / r.slope, "loq": 10 * s / r.slope, "lod_basis": f"3.3 s/slope and 10 s/slope, s = {basis}"}
    else:
        out |= {"lod": None, "loq": None, "lod_basis": "Not available: the noise estimate is zero."}
    return out


def back_calculate(cal: dict, absorbances: list[float], dilution: float = 1.0) -> dict:
    if not absorbances:
        raise ValueError("Enter at least one absorbance.")
    if dilution < 1:
        raise ValueError("The dilution factor must be 1 or more.")
    a = np.asarray(absorbances, float) - cal["blank"]
    m, y = len(a), float(a.mean())
    c = (y - cal["intercept"]) / cal["slope"]
    warnings = []
    if c < 0:
        warnings.append("The back-calculated concentration is negative, so it is not reported. The reading is indistinguishable from the blank.")
    lo, hi = cal["range"]
    if c > hi:
        warnings.append(f"The reading is above the calibration range ({lo:g}–{hi:g} mg/L). Dilute and re-measure rather than extrapolating.")
    elif 0 <= c < lo:
        warnings.append(f"The reading is below the lowest standard ({lo:g} mg/L).")
    if cal.get("loq") and 0 <= c < cal["loq"]:
        warnings.append("Below the quantification limit." if c >= cal["lod"] else "Below the detection limit: report as < LOD, not as a number.")
    s = cal["syx"] / cal["slope"] * math.sqrt(1 / m + 1 / cal["n"] + (y - cal["mean_y"]) ** 2 / (cal["slope"] ** 2 * cal["sxx"]))
    half = stats.t.ppf(0.975, cal["n"] - 2) * s
    ok = c >= 0
    return {"measured_mg_l": c if ok else None, "concentration_mg_l": c * dilution if ok else None,
            "ci": [max(0, c - half) * dilution, (c + half) * dilution] if ok else None,
            "corrected_absorbance": y, "in_range": lo <= c <= hi, "warnings": warnings,
            "assumptions": [f"Mean blank absorbance {cal['blank']:.4g} subtracted from every reading.",
                            f"Dilution factor {dilution:g}.", "95% interval from the calibration line only; dilution error is not included."]}
