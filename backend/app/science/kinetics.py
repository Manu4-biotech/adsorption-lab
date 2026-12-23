import math

import numpy as np
from scipy import stats

from .fitting import Model, compare, fit

VERSION = "kinetics-1.0"
INF = np.inf


def _k_guess(t, q):
    half = np.interp(q.max() / 2, np.maximum.accumulate(q), t) or max(t[t > 0].min(), 1e-3) / 2
    return max(half, 1e-3)


def _t95_pfo(b, x, y, ctx):
    t = math.log(20) / b[1] if b[1] > 0 else None
    return _t95(t, x)


def _t95_pso(b, x, y, ctx):
    d = b[0] * b[1]
    return _t95(19 / d if d > 0 else None, x) | {"initial_rate_h (mg/g·min)": b[1] * b[0] ** 2}


def _t95(t, x):
    out = {"time_to_95pct_of_qe (min)": t}
    if t is not None and t > x.max():
        out["warnings"] = ["The model reaches 95% of qₑ only after your last time point, so qₑ is an extrapolation."]
    return out


MODELS = {m.id: m for m in [
    Model("pfo", "Pseudo-first-order", "qₜ = qₑ (1 − e^(−k₁t))", lambda t, qe, k: qe * -np.expm1(-k * t),
          [("q_e", "mg/g", "Capacity at equilibrium"), ("k_1", "1/min", "Rate constant")], [0, 0], [INF, INF],
          lambda t, q: [q.max(), math.log(2) / _k_guess(t, q)],
          ["Uptake rate is proportional to the distance from equilibrium."], extra=_t95_pfo),
    Model("pso", "Pseudo-second-order", "qₜ = k₂qₑ²t / (1 + k₂qₑt)", lambda t, qe, k: k * qe ** 2 * t / (1 + k * qe * t),
          [("q_e", "mg/g", "Capacity at equilibrium"), ("k_2", "g/(mg·min)", "Rate constant")], [0, 0], [INF, INF],
          lambda t, q: [q.max() * 1.1, 1 / (q.max() * 1.1 * _k_guess(t, q))],
          ["Uptake rate is proportional to the square of the distance from equilibrium.",
           "A good fit is not evidence of chemisorption: diffusion-controlled data often fit it too."], extra=_t95_pso),
    Model("elovich", "Elovich", "qₜ = (1/β) ln(1 + αβt)", lambda t, a, b: np.log1p(a * b * t) / b,
          [("α", "mg/(g·min)", "Initial rate"), ("β", "g/mg", "Surface-coverage constant")], [0, 1e-12], [INF, INF],
          lambda t, q: [q.max() / _k_guess(t, q), 4 / q.max()],
          ["Empirical; strongly heterogeneous surface.", "Has no equilibrium capacity."]),
    Model("ipd", "Intraparticle diffusion", "qₜ = k_id √t + C", lambda t, k, c: k * np.sqrt(t) + c,
          [("k_id", "mg/(g·min^0.5)", "Diffusion rate constant"), ("C", "mg/g", "Intercept; larger means more boundary-layer effect")],
          [0, -INF], [INF, INF], lambda t, q: [max((q.max() - q.min()) / max(np.sqrt(t.max()), 1e-9), 1e-9), max(q.min(), 1e-3)],
          ["Uptake is linear in √t while pore diffusion controls.", "Only a line through the origin points to pore diffusion as the sole limiting step.",
           "Data often show two or three linear stages; one line over all points can mislead."]),
]}


def boyd(t, q, q_inf: float) -> dict:
    """Reichenberg's approximations for film versus particle diffusion."""
    base = {"id": "boyd", "name": "Boyd", "equation": "Bt = −0.4977 − ln(1 − F) for F > 0.85; Bt = (√π − √(π − π²F/3))² otherwise",
            "assumptions": ["F = qₜ / q∞.", "Spherical particles, constant surface concentration.",
                            "A line through the origin suggests particle diffusion controls; otherwise film diffusion contributes."], "warnings": []}
    if not q_inf or q_inf <= 0:
        return base | {"ok": False, "error": "Boyd analysis needs an equilibrium capacity greater than zero."}
    t, q = np.asarray(t, float), np.asarray(q, float)
    f = q / q_inf
    keep = (t > 0) & (f > 0) & (f < 0.999)
    if (~keep & (t > 0)).any():
        base["warnings"].append(f"{int((~keep & (t > 0)).sum())} point(s) at or above q∞ were left out: Bt is infinite there.")
    t, f = t[keep], f[keep]
    if len(set(t)) < 3:
        return base | {"ok": False, "error": "Fewer than three usable time points below equilibrium."}
    low = np.maximum(math.pi - math.pi ** 2 * f / 3, 0)
    bt = np.where(f > 0.85, -0.4977 - np.log(1 - f), (math.sqrt(math.pi) - np.sqrt(low)) ** 2)
    r = stats.linregress(t, bt)
    h = stats.t.ppf(0.975, len(t) - 2) * r.intercept_stderr
    ci = [r.intercept - h, r.intercept + h]
    return base | {"ok": True, "x": t.tolist(), "y": bt.tolist(), "slope": r.slope, "intercept": r.intercept, "intercept_ci": ci,
                   "r2": r.rvalue ** 2, "through_origin": bool(ci[0] <= 0 <= ci[1]),
                   "curve": {"x": [0, float(t.max())], "y": [r.intercept, r.intercept + r.slope * float(t.max())]}}


def plateau_time(t, q, tolerance=0.05):
    """First sampled time after which every mean stays within 5% of the final mean."""
    times = np.unique(t)
    means = np.array([q[t == u].mean() for u in times])
    if len(times) < 3 or means[-1] <= 0:
        return None
    ok = np.abs(means - means[-1]) <= tolerance * means[-1]
    i = len(times) - 1
    while i > 0 and ok[i - 1]:
        i -= 1
    return None if i == len(times) - 1 else float(times[i])


def analyse(t, qt, models: list[str], q_inf: float | None = None) -> dict:
    t, q = np.asarray(t, float), np.asarray(qt, float)
    if len(t) != len(q) or not len(t):
        raise ValueError("Time and qₜ must be lists of the same length.")
    if (t < 0).any():
        raise ValueError("Time cannot be negative.")
    unknown = [m for m in models if m not in MODELS and m != "boyd"]
    if unknown:
        raise ValueError(f"Unknown model: {', '.join(unknown)}.")
    order = np.argsort(t)
    t, q = t[order], q[order]
    if not (t > 0).any() or q.max() <= 0:
        raise ValueError("Kinetics needs positive times and at least one positive uptake.")
    fits = [fit(MODELS[m], t, q) for m in models if m in MODELS]
    warnings, pt = [], plateau_time(t, q)
    if len(set(t)) < 6:
        warnings.append(f"{len(set(t))} time points. Eight or more, with several before half-uptake, are advisable.")
    if pt is None:
        warnings.append("Uptake is still changing at the last time point, so equilibrium was not shown.")
    out = {"fits": fits, "comparison": compare(fits) if fits else None, "warnings": warnings,
           "equilibrium": {"plateau_from_min": pt, "rule": "first sampled time after which all means stay within 5% of the last"},
           "assumptions": ["Unweighted nonlinear least squares on qₜ.", "C₀, dose, pH and temperature are the same at every time point.",
                           "Good fit does not identify the mechanism. Support it with particle-size, temperature or spectroscopic evidence."]}
    if "boyd" in models:
        out["boyd"] = boyd(t, q, q_inf or float(q[t == t.max()].mean()))
        out["boyd"]["q_inf"] = q_inf or float(q[t == t.max()].mean())
        if not q_inf:
            out["boyd"]["warnings"].append("q∞ was taken from the last time point. If that is not equilibrium, enter q∞ yourself.")
    return out
