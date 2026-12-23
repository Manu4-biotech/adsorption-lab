"""Nonlinear least squares shared by isotherm and kinetic models."""
import itertools
import math
from dataclasses import dataclass
from typing import Callable

import numpy as np
from scipy import stats
from scipy.optimize import least_squares

VERSION = "nls-1.0"


@dataclass
class Model:
    id: str
    name: str
    equation: str
    func: Callable
    params: list[tuple]            # (symbol, unit, meaning)
    lower: list[float]
    upper: list[float]
    guess: Callable                # (x, y) -> list
    assumptions: list[str]
    needs_positive_x: bool = False
    extra: Callable | None = None  # (params, x, y, ctx) -> dict of derived values

    def describe(self) -> dict:
        return {"id": self.id, "name": self.name, "equation": self.equation, "assumptions": self.assumptions,
                "params": [{"symbol": s, "unit": u, "meaning": m} for s, u, m in self.params]}


def goodness(y, yhat, p: int) -> dict:
    n = len(y)
    r = y - yhat
    sse, sst = float(r @ r), float(((y - y.mean()) ** 2).sum())
    k = p + 1  # the error variance is also estimated
    out = {"n": n, "p": p, "sse": sse, "r2": 1 - sse / sst if sst > 0 else None,
           "rmse": math.sqrt(sse / n), "mae": float(np.abs(r).mean()), "aic": None, "aicc": None, "bic": None, "adj_r2": None}
    if out["r2"] is not None and n > p:
        out["adj_r2"] = 1 - (1 - out["r2"]) * (n - 1) / (n - p)
    floor = max(sse, 1e-20 * max(sst, 1e-300))  # keeps AIC finite on noise-free data
    out["aic"] = n * math.log(floor / n) + 2 * k
    out["bic"] = n * math.log(floor / n) + k * math.log(n)
    if n - k - 1 > 0:
        out["aicc"] = out["aic"] + 2 * k * (k + 1) / (n - k - 1)
    return out


def fit(model: Model, x, y, ctx: dict | None = None) -> dict:
    ctx = ctx or {}
    x, y = np.asarray(x, float), np.asarray(y, float)
    keep = np.isfinite(x) & np.isfinite(y) & ((x > 0) if model.needs_positive_x else (x >= 0))
    warnings = [f"{int((~keep).sum())} point(s) could not be used by this model."] if (~keep).any() else []
    x, y = x[keep], y[keep]
    p = len(model.params)
    base = model.describe() | {"warnings": warnings}
    if len(x) <= p or len(set(x)) <= p:
        return base | {"ok": False, "error": f"{model.name} has {p} parameters and needs at least {p + 1} "
                       f"different x values; this dataset has {len(set(x))}."}
    lo, hi = np.array(model.lower, float), np.array(model.upper, float)
    g = np.clip(np.array(model.guess(x, y), float), np.where(lo > 0, lo * 1.001, lo + 1e-12), np.where(np.isfinite(hi), hi * 0.999, hi))
    best = None
    for mult in itertools.product((0.1, 1.0, 10.0), repeat=p):
        start = np.clip(g * mult, np.where(lo > 0, lo * 1.001, lo + 1e-12), np.where(np.isfinite(hi), hi * 0.999, hi))
        try:
            with np.errstate(all="ignore"):
                s = least_squares(lambda b: np.nan_to_num(model.func(x, *b) - y, nan=1e12, posinf=1e12, neginf=-1e12),
                                  start, bounds=(lo, hi), x_scale=np.maximum(np.abs(start), 1e-9), ftol=1e-13, xtol=1e-13, gtol=1e-13, max_nfev=2000)
        except ValueError:
            continue
        if best is None or s.cost < best.cost:
            best = s
    if best is None or not np.isfinite(best.cost) or best.cost > 1e20:
        return base | {"ok": False, "error": f"{model.name} did not converge on this dataset."}
    b = best.x
    yhat = model.func(x, *b)
    gof = goodness(y, yhat, p)
    n = len(x)
    if gof["r2"] is not None and gof["r2"] < 0:
        warnings.append("The model fits worse than a horizontal line at the mean.")

    # Linearised covariance from the Jacobian, scaled to avoid ill-conditioning from units.
    scale = np.maximum(np.abs(b), 1e-12)
    J = best.jac * scale
    se = np.full(p, np.nan)
    corr = None
    if np.linalg.matrix_rank(J, tol=1e-8 * np.linalg.norm(J, 2)) == p:
        cov = np.linalg.inv(J.T @ J) * gof["sse"] / (n - p)
        d = np.sqrt(np.diag(cov))
        se = d * scale
        if (d > 0).all():
            corr = cov / np.outer(d, d)
            hi_c = [(i, j) for i in range(p) for j in range(i) if abs(corr[i, j]) > 0.99]
            if hi_c:
                pairs = ", ".join(f"{model.params[j][0]} and {model.params[i][0]}" for i, j in hi_c)
                warnings.append(f"{pairs} are almost perfectly correlated, so their separate values are poorly identified.")
    else:
        warnings.append("The data do not determine all parameters; standard errors are not available.")
    tcrit = stats.t.ppf(0.975, n - p)
    params = []
    for i, (sym, unit, meaning) in enumerate(model.params):
        at = (np.isfinite(hi[i]) and b[i] >= hi[i] * 0.9999) or (np.isfinite(lo[i]) and b[i] <= lo[i] + 1e-9 * max(1, abs(lo[i])))
        params.append({"symbol": sym, "unit": unit, "meaning": meaning, "value": float(b[i]), "se": float(se[i]),
                       "ci": [float(b[i] - tcrit * se[i]), float(b[i] + tcrit * se[i])], "at_bound": bool(at)})
        if at:
            warnings.append(f"{sym} stopped at its allowed limit ({b[i]:.4g}); the estimate and its interval are unreliable.")
        elif np.isfinite(se[i]) and b[i] and se[i] / abs(b[i]) > 0.5:
            warnings.append(f"{sym} is poorly determined: its standard error is {se[i] / abs(b[i]) * 100:.0f}% of the estimate.")
    if n - p < 3:
        warnings.append(f"Only {n - p} residual degree(s) of freedom; intervals and model ranking are weak.")
    grid = np.linspace(0 if not model.needs_positive_x else x.min(), x.max(), 160)
    with np.errstate(all="ignore"):
        curve = model.func(grid, *b)
    derived = model.extra(b, x, y, ctx) if model.extra else {}
    warnings += derived.pop("warnings", [])
    return base | {"ok": True, "estimates": params, "gof": gof, "derived": derived, "warnings": warnings,
                   "x": x.tolist(), "y": y.tolist(), "fitted": yhat.tolist(), "residuals": (y - yhat).tolist(),
                   "curve": {"x": grid.tolist(), "y": curve.tolist()}}


def compare(fits: list[dict]) -> dict:
    """Rank by AICc when every model has it, else AIC. R² is reported but never used for ranking."""
    good = [f for f in fits if f["ok"]]
    if not good:
        return {"criterion": None, "rows": [], "notes": ["No model could be fitted."]}
    notes = []
    if len({f["gof"]["n"] for f in good}) > 1:
        return {"criterion": None, "notes": ["Models used different numbers of points, so information criteria are not comparable."],
                "rows": [{"id": f["id"], "name": f["name"], **f["gof"], "delta": None, "weight": None} for f in good]}
    crit = "aicc" if all(f["gof"]["aicc"] is not None for f in good) else "aic"
    if crit == "aic":
        notes.append("Too few points for the small-sample correction (AICc) on every model; AIC favours complex models here.")
    lowest = min(f["gof"][crit] for f in good)
    raw = [math.exp(-min((f["gof"][crit] - lowest) / 2, 700)) for f in good]
    rows = [{"id": f["id"], "name": f["name"], **f["gof"], "delta": f["gof"][crit] - lowest, "weight": w / sum(raw)}
            for f, w in zip(good, raw)]
    rows.sort(key=lambda r: r["delta"])
    close = [r["name"] for r in rows if r["delta"] < 2]
    if len(close) > 1:
        notes.append(f"{', '.join(close)} are within 2 units and cannot be separated by these data.")
    notes.append("Ranking is relative: the best-ranked model can still be a poor one. Check residuals and parameter intervals.")
    return {"criterion": crit.upper().replace("AICC", "AICc"), "rows": rows, "notes": notes}
