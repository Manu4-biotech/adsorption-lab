"""Factorial, central composite and Box–Behnken designs, and response-surface fitting."""
import itertools

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

VERSION = "doe-1.0"


def _coded(kind: str, k: int, centre: int, alpha: str) -> list[tuple]:
    pts = [(t, *p) for t in ["factorial"] for p in itertools.product((-1.0, 1.0), repeat=k)]
    c = [("centre", *([0.0] * k))] * centre
    if kind == "factorial":
        return pts + c
    if kind == "ccd":
        a = 1.0 if alpha == "face" else (2 ** k) ** 0.25
        ax = []
        for i in range(k):
            for s in (-a, a):
                p = [0.0] * k
                p[i] = s
                ax.append(("axial", *p))
        return pts + ax + c
    if kind == "bbd":
        if not 3 <= k <= 5:
            raise ValueError("Box–Behnken is available for three to five factors.")
        out = []
        for i, j in itertools.combinations(range(k), 2):
            for a, b in itertools.product((-1.0, 1.0), repeat=2):
                p = [0.0] * k
                p[i], p[j] = a, b
                out.append(("edge", *p))
        return out + c
    raise ValueError("Unknown design.")


def generate(kind: str, factors: list[dict], centre: int = 3, alpha: str = "rotatable", replicates: int = 1, seed: int = 1) -> dict:
    """factors: [{"name","unit","low","high","levels"?}]"""
    k = len(factors)
    if not 2 <= k <= 6:
        raise ValueError("Choose two to six factors.")
    if len({f["name"] for f in factors}) < k:
        raise ValueError("Each factor needs a different name.")
    for f in factors:
        if kind != "levels" and not f["low"] < f["high"]:
            raise ValueError(f"{f['name']}: the low level must be below the high level.")
    if kind == "levels":
        if any(len(f.get("levels") or []) < 2 for f in factors):
            raise ValueError("A general factorial needs at least two levels for every factor.")
        rows = [{"type": "factorial", "actual": list(p), "coded": None} for p in itertools.product(*[f["levels"] for f in factors])]
    else:
        rows = [{"type": r[0], "coded": list(r[1:]),
                 "actual": [(f["low"] + f["high"]) / 2 + c * (f["high"] - f["low"]) / 2 for f, c in zip(factors, r[1:])]}
                for r in _coded(kind, k, centre, alpha)]
    rows = [dict(r, replicate=i + 1) for i in range(replicates) for r in rows]
    if len(rows) > 500:
        raise ValueError(f"This design has {len(rows)} runs. Reduce factors, levels or replicates.")
    order = np.random.default_rng(seed).permutation(len(rows))
    for n, i in enumerate(order):
        rows[i]["run"] = n + 1
    rows.sort(key=lambda r: r["run"])
    w = []
    for i, f in enumerate(factors):
        v = [r["actual"][i] for r in rows]
        if min(v) < 0 <= (f.get("low") or 0):
            w.append(f"{f['name']} goes down to {min(v):.3g} at the axial points, which is not physically possible. Raise the low level or use a face-centred design.")
        if "ph" == f["name"].lower().strip() and (max(v) > 14):
            w.append("pH goes above 14 at the axial points.")
    if kind == "factorial" and centre == 0:
        w.append("Without centre points this design cannot reveal curvature.")
    return {"kind": kind, "factors": factors, "runs": rows, "seed": seed, "n_runs": len(rows), "warnings": w}


def response_surface(factors: list[dict], actual: list[list[float]], y: list[float]) -> dict:
    """Full quadratic model in coded units."""
    A, y = np.asarray(actual, float), np.asarray(y, float)
    k, names = len(factors), [f["name"] for f in factors]
    mid = np.array([(f["low"] + f["high"]) / 2 for f in factors])
    half = np.array([(f["high"] - f["low"]) / 2 for f in factors])
    if A.ndim != 2 or A.shape != (len(y), k):
        raise ValueError("Every run needs a value for each factor and a response.")
    X = (A - mid) / half
    terms = {n: X[:, i] for i, n in enumerate(names)}
    terms |= {f"{names[i]} × {names[j]}": X[:, i] * X[:, j] for i, j in itertools.combinations(range(k), 2)}
    terms |= {f"{names[i]}²": X[:, i] ** 2 for i in range(k)}
    D = sm.add_constant(pd.DataFrame(terms), has_constant="add")
    p = D.shape[1]
    if len(y) <= p:
        raise ValueError(f"A full quadratic model in {k} factors has {p} terms and needs more than {p} runs; you have {len(y)}.")
    if np.linalg.matrix_rank(D.to_numpy()) < p:
        raise ValueError("These runs cannot separate all quadratic terms. Use a CCD or Box–Behnken design.")
    m = sm.OLS(y, D).fit()
    press = float(((m.resid / (1 - m.get_influence().hat_matrix_diag)) ** 2).sum())
    sst = float(((y - y.mean()) ** 2).sum())
    pred_r2 = 1 - press / sst if sst else None
    w, lof = [], None
    g = pd.DataFrame(X.round(6)).assign(y=y).groupby(list(range(k)))["y"]
    sspe, dfpe = float(g.apply(lambda s: ((s - s.mean()) ** 2).sum()).sum()), int(len(y) - g.ngroups)
    dflof = g.ngroups - p
    if dfpe > 0 and dflof > 0 and sspe > 0:
        F = ((m.ssr - sspe) / dflof) / (sspe / dfpe)
        lof = {"f": F, "p": float(stats.f.sf(F, dflof, dfpe)), "df": [dflof, dfpe]}
        if lof["p"] < 0.05:
            w.append(f"Lack of fit is significant (p = {lof['p']:.3g}); the quadratic model misses real structure.")
    else:
        w.append("Lack of fit cannot be tested without replicated points.")
    if pred_r2 is not None and m.rsquared_adj - pred_r2 > 0.2:
        w.append("Predicted R² is well below adjusted R²; the model may be over-fitted.")
    b = m.params.to_numpy()
    lin = b[1:k + 1]
    B = np.diag(b[-k:])
    for t, (i, j) in enumerate(itertools.combinations(range(k), 2)):
        B[i, j] = B[j, i] = b[k + 1 + t] / 2
    station = None
    if abs(np.linalg.det(B)) > 1e-12:
        xs = -0.5 * np.linalg.solve(B, lin)
        e = np.linalg.eigvalsh(B)
        inside = bool((np.abs(xs) <= np.abs(X).max(axis=0) + 1e-9).all())
        station = {"actual": dict(zip(names, (mid + xs * half).tolist())), "predicted": float(b[0] + 0.5 * lin @ xs),
                   "nature": "maximum" if (e < 0).all() else "minimum" if (e > 0).all() else "saddle point", "inside_region": inside}
        if not inside:
            w.append("The stationary point lies outside the tested region, so it is an extrapolation and not an optimum.")
    ci = m.conf_int()
    surface = None
    if k >= 2:
        gx = np.linspace(X[:, 0].min(), X[:, 0].max(), 30)
        gy = np.linspace(X[:, 1].min(), X[:, 1].max(), 30)
        Z = [[float(b[0] + lin @ v + v @ B @ v) for a in gx for v in [np.array([a, c] + [0.0] * (k - 2))]] for c in gy]
        surface = {"x": (mid[0] + gx * half[0]).tolist(), "y": (mid[1] + gy * half[1]).tolist(), "z": Z,
                   "x_name": names[0], "y_name": names[1], "held": {names[i]: mid[i] for i in range(2, k)}}
    return {"terms": [{"term": "Intercept" if t == "const" else t, "estimate": m.params[t], "se": m.bse[t], "p": m.pvalues[t], "ci": list(ci.loc[t])} for t in D],
            "r2": m.rsquared, "adj_r2": m.rsquared_adj, "pred_r2": pred_r2, "model_p": m.f_pvalue, "lack_of_fit": lof,
            "stationary_point": station, "surface": surface, "fitted": m.fittedvalues.tolist(), "observed": y.tolist(), "warnings": w,
            "assumptions": ["Coefficients are in coded units (−1 at the low level, +1 at the high level).", "Confirm any optimum with a new experiment."]}
