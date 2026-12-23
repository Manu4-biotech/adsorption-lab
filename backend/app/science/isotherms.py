"""Isotherm models. To add one, append a Model to MODELS; the API and interface pick it up."""
import numpy as np

from .fitting import Model, compare, fit

VERSION = "isotherms-1.0"
R = 8.314462618
INF = np.inf


def _lang_guess(c, q):
    qm = q.max() * 1.2
    half = np.interp(qm / 2, np.sort(q), c[np.argsort(q)])
    return [qm, 1 / max(half, 1e-6)]


def _coverage(b, x, y, ctx):
    qm, k = b[0], b[1]
    frac = float(y.max() / qm)
    out = {"highest_coverage": frac, "warnings": []}
    if frac < 0.7:
        out["warnings"].append(f"The data reach only {frac * 100:.0f}% of the fitted q_m, so q_m is an extrapolation. Add higher concentrations.")
    if ctx.get("c0"):
        rl = [1 / (1 + k * c) for c in ctx["c0"]]
        out["separation_factor_RL"] = [min(rl), max(rl)]
    return out


def _temkin_extra(b, x, y, ctx):
    t = ctx.get("temperature_c")
    out = {"b_T (J/mol)": R * (t + 273.15) / b[0]} if t is not None and b[0] > 0 else {}
    if (b[1] * x.min()) < 1:
        out["warnings"] = ["Temkin predicts negative uptake at the lowest concentrations; it is meant for intermediate coverage."]
    return out


def _sips(c, qm, k, n):
    z = (k * c) ** n
    return qm * z / (1 + z)


MODELS = {m.id: m for m in [
    Model("langmuir", "Langmuir", "qₑ = q_m K_L Cₑ / (1 + K_L Cₑ)", lambda c, qm, k: qm * k * c / (1 + k * c),
          [("q_m", "mg/g", "Monolayer capacity"), ("K_L", "L/mg", "Affinity constant")], [0, 0], [INF, INF], _lang_guess,
          ["All sites are equivalent.", "One molecule per site; coverage stops at a monolayer.", "No interaction between adsorbed molecules."],
          extra=_coverage),
    Model("freundlich", "Freundlich", "qₑ = K_F Cₑ^(1/n)", lambda c, k, inv: k * np.power(c, inv),
          [("K_F", "(mg/g)(L/mg)^(1/n)", "Capacity at Cₑ = 1 mg/L"), ("1/n", "", "Heterogeneity exponent")], [0, 0.01], [INF, 5],
          lambda c, q: [max(np.interp(1, np.sort(c), q[np.argsort(c)]), 1e-6), 0.5],
          ["Empirical; heterogeneous surface.", "No saturation limit, so do not quote a maximum capacity from it."]),
    Model("temkin", "Temkin", "qₑ = B ln(K_T Cₑ)", lambda c, B, k: B * np.log(np.maximum(k * c, 1e-300)),
          [("B", "mg/g", "Heat-related constant, RT/b_T"), ("K_T", "L/mg", "Equilibrium binding constant")], [0, 0], [INF, INF],
          lambda c, q: [max((q.max() - q.min()) / max(np.log(c.max() / c.min()), 1e-6), 1e-6), 1 / c.min()],
          ["Heat of adsorption falls linearly with coverage.", "Valid at intermediate coverage only."],
          needs_positive_x=True, extra=_temkin_extra),
    Model("sips", "Sips", "qₑ = q_m (K_S Cₑ)^n / (1 + (K_S Cₑ)^n)", _sips,
          [("q_m", "mg/g", "Saturation capacity"), ("K_S", "L/mg", "Affinity constant"), ("n", "", "Heterogeneity exponent; 1 gives Langmuir")],
          [0, 0, 0.05], [INF, INF, 5], lambda c, q: _lang_guess(c, q) + [1],
          ["Langmuir–Freundlich hybrid with a saturation limit.", "Three parameters: needs well-spread data."], extra=_coverage),
    Model("redlich_peterson", "Redlich–Peterson", "qₑ = K_R Cₑ / (1 + a_R Cₑ^g)", lambda c, k, a, g: k * c / (1 + a * np.power(c, g)),
          [("K_R", "L/g", "Initial slope"), ("a_R", "(L/mg)^g", "Constant"), ("g", "", "Exponent from 0 to 1; 1 gives Langmuir")],
          [0, 0, 0.01], [INF, INF, 1], lambda c, q: [np.prod(_lang_guess(c, q)), _lang_guess(c, q)[1], 0.9],
          ["Empirical hybrid; linear at low concentration.", "Three parameters: needs well-spread data."]),
    Model("toth", "Tóth", "qₑ = q_m K_T Cₑ / (1 + (K_T Cₑ)^t)^(1/t)",
          lambda c, qm, k, t: qm * k * c / np.power(1 + np.power(k * c, t), 1 / t),
          [("q_m", "mg/g", "Saturation capacity"), ("K_T", "L/mg", "Affinity constant"), ("t", "", "Heterogeneity exponent; 1 gives Langmuir")],
          [0, 0, 0.1], [INF, INF, 5], lambda c, q: _lang_guess(c, q) + [0.8],
          ["Asymmetric energy distribution with a saturation limit.", "Three parameters: needs well-spread data."], extra=_coverage),
]}


def analyse(ce, qe, models: list[str], c0=None, temperature_c=None) -> dict:
    ce, qe = np.asarray(ce, float), np.asarray(qe, float)
    if len(ce) != len(qe) or not len(ce):
        raise ValueError("Cₑ and qₑ must be lists of the same length.")
    if (ce < 0).any() or (qe < 0).any():
        raise ValueError("Cₑ and qₑ cannot be negative. Exclude or correct those measurements first.")
    unknown = [m for m in models if m not in MODELS]
    if unknown:
        raise ValueError(f"Unknown model: {', '.join(unknown)}.")
    ctx = {"c0": [c for c in (c0 or []) if c], "temperature_c": temperature_c}
    fits = [fit(MODELS[m], ce, qe, ctx) for m in models]
    warnings = []
    if len(set(ce)) < 6:
        warnings.append(f"{len(set(ce))} concentration levels. Six or more, reaching the plateau, are advisable.")
    if ce.min() > 0 and ce.max() / ce.min() < 10:
        warnings.append("Cₑ spans less than a factor of ten, so different models will look alike.")
    warnings.append(f"Do not use the fits outside the measured range, {ce.min():.3g}–{ce.max():.3g} mg/L.")
    return {"fits": fits, "comparison": compare(fits), "warnings": warnings,
            "assumptions": ["Unweighted nonlinear least squares on qₑ.", "Every point is at equilibrium, at one temperature and pH.",
                            "qₑ is calculated from Cₑ, so errors in the two are correlated; standard regression ignores this.",
                            "A good fit does not prove the model's assumptions about the surface."]}
