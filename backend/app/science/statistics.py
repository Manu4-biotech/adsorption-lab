import itertools
import math

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

VERSION = "statistics-1.0"


def _arr(v, name="Group", least=2):
    a = np.asarray([x for x in v if x is not None], float)
    a = a[np.isfinite(a)]
    if len(a) < least:
        raise ValueError(f"{name} needs at least {least} numeric values; it has {len(a)}.")
    return a


def describe(values, name="Group") -> dict:
    a = _arr(values, name)
    n, m, s = len(a), a.mean(), a.std(ddof=1)
    h = stats.t.ppf(0.975, n - 1) * s / math.sqrt(n)
    return {"name": name, "n": n, "mean": m, "sd": s, "se": s / math.sqrt(n), "ci": [m - h, m + h], "median": np.median(a),
            "min": a.min(), "max": a.max(), "rsd": s / abs(m) * 100 if m else None}


def assumptions_check(groups: dict) -> dict:
    out, w = {"normality": []}, []
    for k, v in groups.items():
        a = _arr(v, k)
        if len(a) >= 3 and np.ptp(a) > 0:
            p = float(stats.shapiro(a).pvalue)
            out["normality"].append({"group": k, "p": p})
            if p < 0.05:
                w.append(f"{k} departs from normality (Shapiro–Wilk p = {p:.3g}).")
    if len(groups) > 1 and all(len(_arr(v)) >= 3 for v in groups.values()):
        p = float(stats.levene(*[_arr(v) for v in groups.values()], center="median").pvalue)
        out["equal_variance_p"] = p
        if p < 0.05:
            w.append(f"Group variances differ (Brown–Forsythe p = {p:.3g}).")
    if min(len(_arr(v)) for v in groups.values()) < 5:
        w.append("Some groups have fewer than five values. Normality tests have little power at this size, so a pass is not evidence of normality.")
    return out | {"warnings": w}


def ttest(a, b, paired=False, names=("A", "B")) -> dict:
    if paired:
        if len(a) != len(b):
            raise ValueError("A paired test needs the same number of values in both groups, in matching order.")
        pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
        x, y = _arr([p[0] for p in pairs], names[0]), _arr([p[1] for p in pairs], names[1])
        d = x - y
        if np.ptp(d) == 0:
            raise ValueError("All paired differences are identical, so the test is undefined.")
        r, df, test = stats.ttest_rel(x, y), len(d) - 1, "Paired t-test"
        effect = d.mean() / d.std(ddof=1)
        ch = assumptions_check({"Differences": d})
    else:
        x, y = _arr(a, names[0]), _arr(b, names[1])
        if np.ptp(x) == 0 and np.ptp(y) == 0:
            raise ValueError("Neither group varies, so the test is undefined.")
        r, test = stats.ttest_ind(x, y, equal_var=False), "Welch's t-test (does not assume equal variances)"
        df = float(r.df)
        effect = (x.mean() - y.mean()) / math.sqrt((x.var(ddof=1) + y.var(ddof=1)) / 2)
        ch = assumptions_check({names[0]: x, names[1]: y})
    ci = r.confidence_interval(0.95)
    return {"test": test, "statistic": r.statistic, "df": df, "p": r.pvalue, "difference": x.mean() - y.mean(),
            "ci": [ci.low, ci.high], "effect_size_d": effect, "groups": [describe(x, names[0]), describe(y, names[1])],
            "checks": ch, "warnings": ch["warnings"], "assumptions": ["Independent observations: replicate experiments, not repeat readings of one flask.",
                                                                      "Two-sided test."]}


def anova(groups: dict) -> dict:
    if len(groups) < 3:
        raise ValueError("ANOVA compares three or more groups. Use a t-test for two.")
    g = {k: _arr(v, k) for k, v in groups.items()}
    if all(np.ptp(v) == 0 for v in g.values()):
        raise ValueError("No group varies internally, so ANOVA is undefined.")
    ch = assumptions_check(g)
    f, p = stats.f_oneway(*g.values())
    al = np.concatenate(list(g.values()))
    ssb = sum(len(v) * (v.mean() - al.mean()) ** 2 for v in g.values())
    ssw = sum(((v - v.mean()) ** 2).sum() for v in g.values())
    k, n = len(g), len(al)
    from statsmodels.stats.oneway import anova_oneway
    welch = None if any(np.ptp(v) == 0 for v in g.values()) else float(anova_oneway(list(g.values()), use_var="unequal").pvalue)
    t = stats.tukey_hsd(*g.values())
    ci = t.confidence_interval(0.95)
    names = list(g)
    post = [{"a": names[i], "b": names[j], "difference": g[names[i]].mean() - g[names[j]].mean(), "p": t.pvalue[i, j],
             "ci": [ci.low[i, j], ci.high[i, j]]} for i, j in itertools.combinations(range(k), 2)]
    w = list(ch["warnings"])
    if ch.get("equal_variance_p", 1) < 0.05:
        w.append("Prefer the Welch ANOVA p-value here, and treat the Tukey comparisons with caution.")
    if p >= 0.05:
        w.append("The overall test is not significant at 5%; individual comparisons should not be over-read.")
    return {"test": "One-way ANOVA", "table": [
        {"source": "Between groups", "ss": ssb, "df": k - 1, "ms": ssb / (k - 1), "f": f, "p": p},
        {"source": "Within groups", "ss": ssw, "df": n - k, "ms": ssw / (n - k), "f": None, "p": None}],
        "p": p, "welch_p": welch, "eta_squared": ssb / (ssb + ssw), "posthoc": {"method": "Tukey HSD", "rows": post},
        "groups": [describe(v, k_) for k_, v in g.items()], "checks": ch, "warnings": w,
        "assumptions": ["Independent observations.", "Normal residuals with equal variance (Welch relaxes the second)."]}


def regression(df: pd.DataFrame, y: str, xs: list[str]) -> dict:
    d = df[[y, *xs]].apply(pd.to_numeric, errors="coerce").dropna()
    if len(d) <= len(xs) + 1:
        raise ValueError(f"Only {len(d)} complete rows for {len(xs) + 1} coefficients.")
    if any(d[x].nunique() < 2 for x in xs):
        raise ValueError("A predictor has only one value, so its effect cannot be estimated.")
    X = sm.add_constant(d[xs])
    if np.linalg.matrix_rank(X.to_numpy()) < X.shape[1]:
        raise ValueError("Two or more predictors carry the same information. Remove one.")
    m = sm.OLS(d[y], X).fit()
    ci = m.conf_int()
    w = []
    if len(d) < 10 * len(xs):
        w.append(f"{len(d)} rows for {len(xs)} predictor(s): fewer than ten rows per predictor.")
    if len(d) >= 8:
        p = float(stats.shapiro(m.resid).pvalue)
        if p < 0.05:
            w.append(f"Residuals depart from normality (Shapiro–Wilk p = {p:.3g}).")
    cook = m.get_influence().cooks_distance[0]
    hit = [int(i) + 1 for i in np.where(cook > 4 / len(d))[0]]
    if hit:
        w.append(f"Influential rows by Cook's distance: {', '.join(map(str, hit[:10]))}. Check them; do not delete them on this basis alone.")
    return {"test": "Ordinary least squares", "n": len(d), "r2": m.rsquared, "adj_r2": m.rsquared_adj, "f_p": m.f_pvalue,
            "coefficients": [{"term": k, "estimate": m.params[k], "se": m.bse[k], "t": m.tvalues[k], "p": m.pvalues[k], "ci": list(ci.loc[k])} for k in X],
            "fitted": m.fittedvalues.tolist(), "residuals": m.resid.tolist(), "observed": d[y].tolist(),
            "x": d[xs[0]].tolist() if len(xs) == 1 else None, "warnings": w,
            "assumptions": ["Linear effects.", "Independent residuals with constant variance.", "Association, not proof of cause."]}


def correlation(df: pd.DataFrame, cols: list[str], method="pearson") -> dict:
    if method not in ("pearson", "spearman"):
        raise ValueError("Method must be pearson or spearman.")
    d = df[cols].apply(pd.to_numeric, errors="coerce")
    fn = stats.pearsonr if method == "pearson" else stats.spearmanr
    k = len(cols)
    r, p, n = np.full((k, k), np.nan), np.full((k, k), np.nan), np.zeros((k, k), int)
    for i in range(k):
        for j in range(k):
            s = d[[cols[i], cols[j]]].dropna() if i != j else d[[cols[i]]].dropna()
            n[i, j] = len(s)
            if i == j:
                r[i, j] = 1
            elif len(s) >= 3 and s.iloc[:, 0].nunique() > 1 and s.iloc[:, 1].nunique() > 1:
                r[i, j], p[i, j] = fn(s.iloc[:, 0], s.iloc[:, 1])
    m = k * (k - 1) // 2
    return {"method": method, "columns": cols, "r": r.tolist(), "p": p.tolist(), "n": n.tolist(),
            "warnings": [f"{m} pairs were tested; at 5% about {m * 0.05:.1f} would look significant by chance."] if m > 1 else [],
            "assumptions": ["Pearson measures straight-line association; Spearman measures monotonic association."]}


def outliers(values) -> dict:
    a = _arr(values, "The sample", 3)
    n, s = len(a), a.std(ddof=1)
    if s == 0:
        raise ValueError("All values are identical.")
    i = int(np.argmax(np.abs(a - a.mean())))
    g = abs(a[i] - a.mean()) / s
    t = stats.t.ppf(1 - 0.05 / (2 * n), n - 2)
    crit = (n - 1) / math.sqrt(n) * math.sqrt(t * t / (n - 2 + t * t))
    q1, q3 = np.percentile(a, [25, 75])
    lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
    return {"n": n, "grubbs": {"value": a[i], "position": i + 1, "g": g, "critical": crit, "flagged": bool(g > crit)},
            "iqr": {"low": lo, "high": hi, "flagged": [{"position": int(j) + 1, "value": a[j]} for j in np.where((a < lo) | (a > hi))[0]]},
            "warnings": ["Nothing was removed. Exclude a value only for a documented laboratory reason."]
            + (["With fewer than seven values, outlier tests rarely have enough power to be useful."] if n < 7 else []),
            "assumptions": ["Grubbs' test assumes the other values are normal and checks one outlier at the 5% level."]}


def consistency(groups: dict, limit=10.0) -> dict:
    rows = [describe(v, k) for k, v in groups.items() if len([x for x in v if x is not None]) >= 2]
    if not rows:
        raise ValueError("No group has two or more replicates.")
    for r in rows:
        r["consistent"] = r["rsd"] is not None and r["rsd"] <= limit
    return {"limit_rsd": limit, "rows": rows, "warnings": [f"{r['name']}: RSD {r['rsd']:.1f}% is above {limit:g}%." for r in rows if r["rsd"] is not None and not r["consistent"]],
            "assumptions": ["RSD exaggerates scatter when the mean is close to zero."]}
