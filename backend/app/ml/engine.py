"""Leakage-aware training, evaluation, explanation and prediction for tabular adsorption data."""
import re
import warnings as pywarn

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import GroupKFold, GroupShuffleSplit
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import MinMaxScaler, OneHotEncoder, StandardScaler
from sklearn.svm import SVR

VERSION = "ml-1.0"
SEED = 42


def _xgb(**k):
    from xgboost import XGBRegressor
    return XGBRegressor(random_state=SEED, n_jobs=1, **k)


def _cat(**k):
    from catboost import CatBoostRegressor
    return CatBoostRegressor(random_seed=SEED, verbose=False, allow_writing_files=False, thread_count=1, **k)


# id: (name, factory, defaults, {parameter: (min, max)}, minimum rows)
ALGORITHMS = {
    "linear": ("Linear regression", LinearRegression, {}, {}, 10),
    "random_forest": ("Random forest", lambda **k: RandomForestRegressor(random_state=SEED, n_jobs=1, **k),
                      {"n_estimators": 300, "min_samples_leaf": 2, "max_depth": 12},
                      {"n_estimators": (10, 1000), "min_samples_leaf": (1, 50), "max_depth": (1, 40)}, 15),
    "svr": ("Support vector regression", SVR, {"C": 10.0, "epsilon": 0.1}, {"C": (0.001, 10000), "epsilon": (0.0001, 100)}, 10),
    "gradient_boosting": ("Gradient boosting", lambda **k: GradientBoostingRegressor(random_state=SEED, **k),
                          {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 3},
                          {"n_estimators": (10, 1000), "learning_rate": (0.001, 1), "max_depth": (1, 10)}, 15),
    "xgboost": ("XGBoost", _xgb, {"n_estimators": 200, "learning_rate": 0.05, "max_depth": 3, "reg_lambda": 1.0},
                {"n_estimators": (10, 1000), "learning_rate": (0.001, 1), "max_depth": (1, 10), "reg_lambda": (0, 100)}, 15),
    "catboost": ("CatBoost", _cat, {"iterations": 300, "learning_rate": 0.05, "depth": 4},
                 {"iterations": (10, 1000), "learning_rate": (0.001, 1), "depth": (1, 10)}, 30),
    "ann": ("Neural network", lambda hidden_units=16, **k: MLPRegressor(hidden_layer_sizes=(int(hidden_units),), solver="lbfgs", random_state=SEED, max_iter=2000, **k),
            {"hidden_units": 16, "alpha": 1.0}, {"hidden_units": (2, 128), "alpha": (0.0001, 1000)}, 50),
}
TREES = {"random_forest", "gradient_boosting", "xgboost", "catboost"}
INTS = {"n_estimators", "min_samples_leaf", "max_depth", "iterations", "depth", "hidden_units"}
# Quantities computed from the same final concentration. Using one to predict another leaks the answer.
OUTCOMES = {
    "removal": r"removal|efficien|%\s*r\b|adsorbed\s*%", "capacity": r"\bq[te]?\b|q_?max|capacity|uptake|mg/g|mg_g",
    "final concentration": r"\bc[tef]\b|c_?final|c_?eq|final.?conc|equilibrium.?conc|residual.?conc|\bct_|\bce_", "kd": r"\bk_?d\b|distribution",
}


def algorithms() -> list[dict]:
    return [{"id": k, "name": v[0], "defaults": v[2], "limits": v[3], "min_rows": v[4]} for k, v in ALGORITHMS.items()]


def outcome_kind(col: str) -> str | None:
    c = col.lower().replace("_mg_l", " ").strip()
    return next((k for k, p in OUTCOMES.items() if re.search(p, c)), None)


def profile(df: pd.DataFrame) -> dict:
    cols = []
    for c in df.columns:
        s = df[c]
        num = pd.api.types.is_numeric_dtype(s)
        d = {"name": str(c), "type": "number" if num else "category", "missing": int(s.isna().sum()), "unique": int(s.nunique()),
             "outcome": outcome_kind(str(c))}
        if num and s.notna().any():
            d |= {"min": float(s.min()), "max": float(s.max()), "mean": float(s.mean()), "sd": float(s.std()) if s.count() > 1 else None}
        elif not num:
            d["top"] = [str(v) for v in s.value_counts().index[:8]]
        cols.append(d)
    return {"columns": cols, "rows": len(df), "duplicate_rows": int(df.duplicated().sum())}


def leakage(features: list[str], target: str, df: pd.DataFrame) -> tuple[list[str], list[str]]:
    """Return (blocking errors, warnings)."""
    errors, warn = [], []
    kind = outcome_kind(target)
    for f in features:
        fk = outcome_kind(f)
        if kind and fk:
            errors.append(f"'{f}' looks like a {fk} column, which is measured or calculated from the same result as '{target}'. It would leak the answer.")
        elif pd.api.types.is_numeric_dtype(df[f]):
            d = df[[f, target]].dropna()
            if len(d) > 5 and d[f].nunique() > 2 and abs(d[f].corr(d[target])) > 0.995:
                warn.append(f"'{f}' tracks the target almost perfectly. Confirm it is known before the experiment is run.")
        elif df[f].nunique() > 0.5 * df[f].count():
            warn.append(f"'{f}' is nearly unique per row, like an ID. It cannot generalise.")
    return errors, warn


def make_groups(df: pd.DataFrame, features: list[str], group_col: str | None) -> tuple[np.ndarray, str]:
    """Rows sharing a source, or identical inputs (replicates), must stay on the same side of a split."""
    dup = df[features].astype(object).where(df[features].notna(), "·missing·").astype(str).agg("|".join, axis=1)
    if not group_col:
        return pd.factorize(dup)[0], "replicates (rows with identical inputs kept together)"
    # Union of both rules: merge groups that share an identical input row.
    g = df[group_col].astype(str).where(df[group_col].notna(), "row" + df.index.astype(str)).to_numpy()
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            a = parent[a]
        return a
    for a, b in zip("g" + pd.Series(g), "d" + dup.reset_index(drop=True)):
        parent[find(a)] = find(b)
    return pd.factorize(np.array([find("g" + x) for x in g]))[0], f"'{group_col}' (and identical inputs) kept together"


def build(algorithm: str, params: dict, num: list[str], cat: list[str], scaling: str, impute: str) -> Pipeline:
    name, factory, defaults, limits, _ = ALGORITHMS[algorithm]
    p = dict(defaults)
    for k, v in (params or {}).items():
        if k not in limits:
            raise ValueError(f"{name} has no setting '{k}'.")
        lo, hi = limits[k]
        if not lo <= float(v) <= hi:
            raise ValueError(f"{name}: {k} must be from {lo} to {hi}.")
        p[k] = int(v) if k in INTS else float(v)
    steps = [("impute", SimpleImputer(strategy=impute))]
    if algorithm in ("svr", "ann") and scaling == "none":
        scaling = "standard"
    if scaling != "none":
        steps.append(("scale", StandardScaler() if scaling == "standard" else MinMaxScaler()))
    pre = ColumnTransformer([("num", Pipeline(steps), num),
                             ("cat", Pipeline([("impute", SimpleImputer(strategy="most_frequent")),
                                               ("onehot", OneHotEncoder(handle_unknown="ignore", sparse_output=False))]), cat)])
    return Pipeline([("pre", pre), ("model", factory(**p))])


def scores(y, p) -> dict:
    return {"r2": float(r2_score(y, p)) if len(y) > 1 and np.ptp(y) > 0 else None, "rmse": float(mean_squared_error(y, p) ** 0.5),
            "mae": float(mean_absolute_error(y, p)), "n": len(y)}


def _origin(pipe, num, cat) -> list[str]:
    """Original column behind each transformed column."""
    out = list(num)
    if cat:
        for c, levels in zip(cat, pipe["pre"].named_transformers_["cat"]["onehot"].categories_):
            out += [c] * len(levels)
    return out


def shap_values(bundle: dict, X: pd.DataFrame) -> tuple[np.ndarray, float]:
    """SHAP values summed back to the original columns, and the base value."""
    import shap
    pipe, feats = bundle["pipeline"], bundle["features"]
    Z = np.asarray(pipe["pre"].transform(X[feats]), float)
    with pywarn.catch_warnings():
        pywarn.simplefilter("ignore")
        if bundle["algorithm"] in TREES:
            ex = shap.TreeExplainer(pipe["model"])
            v, base = np.asarray(ex.shap_values(Z)), float(np.ravel(ex.expected_value)[0])
        else:
            e = shap.PermutationExplainer(pipe["model"].predict, bundle["background"], seed=SEED)(Z, max_evals=max(2 * Z.shape[1] + 1, 200), silent=True)
            v, base = e.values, float(np.ravel(e.base_values)[0])
    org = bundle["origin"]
    return np.column_stack([v[:, [i for i, o in enumerate(org) if o == f]].sum(axis=1) for f in feats]), base


def validate_config(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, list[str], list[str], list[str]]:
    target, feats, group = cfg["target"], cfg["features"], cfg.get("group_column")
    missing = [c for c in [target, *feats, *([group] if group else [])] if c not in df.columns]
    if missing:
        raise ValueError(f"Column not in the dataset: {', '.join(missing)}.")
    if not feats:
        raise ValueError("Choose at least one input feature.")
    if target in feats:
        raise ValueError("The target cannot also be an input feature.")
    if group and group in feats:
        raise ValueError("The grouping column cannot be an input feature; it identifies the source, not the conditions.")
    if not pd.api.types.is_numeric_dtype(df[target]):
        raise ValueError("The target must be numeric.")
    errors, warn = leakage(feats, target, df)
    if errors:
        raise ValueError(" ".join(errors))
    n0 = len(df)
    df = df[df[target].notna()].reset_index(drop=True)
    if len(df) < n0:
        warn.append(f"{n0 - len(df)} row(s) without a target value were left out. Targets are never imputed.")
    dropped = [f for f in feats if df[f].nunique() < 2]
    if dropped:
        warn.append(f"Left out because they never change: {', '.join(dropped)}.")
    feats = [f for f in feats if f not in dropped]
    if cfg.get("missing") == "drop":
        k = len(df)
        df = df.dropna(subset=feats).reset_index(drop=True)
        if len(df) < k:
            warn.append(f"{k - len(df)} row(s) with missing inputs were left out.")
    if not feats:
        raise ValueError("Every chosen feature has a single value, so there is nothing to learn from.")
    if len(df) < 10:
        raise ValueError(f"Only {len(df)} usable rows. At least 10 are needed, and far more for a dependable model.")
    if np.ptp(df[target]) == 0:
        raise ValueError("The target never changes.")
    if len(df) < 100:
        warn.append(f"Small dataset ({len(df)} rows). Expect overfitting and scores that change with the split; treat predictions as hypotheses to test.")
    if len(df) < 10 * len(feats):
        warn.append(f"Fewer than ten rows per feature ({len(df)} rows, {len(feats)} features).")
    return df, feats, warn, dropped


def train(df: pd.DataFrame, cfg: dict) -> dict:
    """cfg: target, features, group_column, test_size, missing (impute|drop), impute (median|mean), scaling, algorithms [{id, params}]"""
    df, feats, warn, _ = validate_config(df, cfg)
    target = cfg["target"]
    y = df[target].to_numpy(float)
    num = [f for f in feats if pd.api.types.is_numeric_dtype(df[f])]
    cat = [f for f in feats if f not in num]
    X = df[feats].copy()
    X[cat] = X[cat].astype(object).where(X[cat].notna(), np.nan)
    groups, rule = make_groups(df, feats, cfg.get("group_column"))
    ng = len(set(groups))
    if ng < 5:
        raise ValueError(f"Only {ng} independent group(s) after keeping related rows together. At least five are needed for an honest test.")
    if ng < 15:
        warn.append(f"Only {ng} independent groups. The test score rests on very few of them.")
    if not cfg.get("group_column"):
        warn.append("No source column was chosen. If rows come from shared papers, materials or batches, choose it; otherwise scores will be optimistic.")
    ts = float(cfg.get("test_size", 0.2))
    if not 0.1 <= ts <= 0.5:
        raise ValueError("Test share must be from 10% to 50%.")
    tr, te = next(GroupShuffleSplit(1, test_size=ts, random_state=SEED).split(X, y, groups))
    assert not set(groups[tr]) & set(groups[te])
    folds = min(5, len(set(groups[tr])))
    cv = GroupKFold(folds)
    results = []
    for spec in cfg["algorithms"]:
        a = spec["id"]
        if a not in ALGORITHMS:
            raise ValueError(f"Unknown algorithm '{a}'.")
        mw = []
        if len(tr) < ALGORITHMS[a][4]:
            mw.append(f"{ALGORITHMS[a][0]} is not advisable with {len(tr)} training rows (guideline: {ALGORITHMS[a][4]}).")
        pipe = build(a, spec.get("params"), num, cat, cfg.get("scaling", "standard"), cfg.get("impute", "median"))
        with pywarn.catch_warnings():
            pywarn.simplefilter("ignore")
            oof = np.full(len(tr), np.nan)
            fold_scores = []
            for ftr, fva in cv.split(X.iloc[tr], y[tr], groups[tr]):
                m = clone(pipe).fit(X.iloc[tr[ftr]], y[tr[ftr]])
                oof[fva] = np.ravel(m.predict(X.iloc[tr[fva]]))
                fold_scores.append(scores(y[tr[fva]], oof[fva]))
            pipe.fit(X.iloc[tr], y[tr])
            ptr, pte = np.ravel(pipe.predict(X.iloc[tr])), np.ravel(pipe.predict(X.iloc[te]))
            imp = permutation_importance(pipe, X.iloc[te], y[te], n_repeats=20, random_state=SEED, scoring="neg_root_mean_squared_error")
        origin = _origin(pipe, num, cat)
        Ztr = np.asarray(pipe["pre"].transform(X.iloc[tr]), float)
        bg = Ztr[np.random.default_rng(SEED).choice(len(Ztr), min(50, len(Ztr)), replace=False)]
        bundle = {"pipeline": pipe, "features": feats, "num": num, "cat": cat, "algorithm": a, "origin": origin, "background": bg, "version": VERSION, "target": target}
        sv, _ = shap_values(bundle, X.iloc[te].head(200))
        # Interval half-width from cross-validated errors, with the finite-sample correction used in conformal prediction.
        err = np.sort(np.abs(y[tr] - oof))
        rank_ = int(np.ceil((len(err) + 1) * 0.9))
        half = float(err[rank_ - 1]) if rank_ <= len(err) and len(err) >= 20 else None
        mtr, mte = scores(y[tr], ptr), scores(y[te], pte)
        r2s = [f["r2"] for f in fold_scores if f["r2"] is not None]
        cvm = {"folds": folds, "rmse_mean": float(np.mean([f["rmse"] for f in fold_scores])), "rmse_sd": float(np.std([f["rmse"] for f in fold_scores], ddof=1)),
               "mae_mean": float(np.mean([f["mae"] for f in fold_scores])), "r2_mean": float(np.mean(r2s)) if r2s else None, "r2_sd": float(np.std(r2s, ddof=1)) if len(r2s) > 1 else None,
               "pooled": scores(y[tr], oof)}
        base = float(np.sqrt(np.mean((y[te] - y[tr].mean()) ** 2)))
        if mte["rmse"] >= base:
            mw.append("On the test set this model does no better than predicting the training average.")
        if cvm["pooled"]["rmse"] > 1.5 * max(mtr["rmse"], 1e-12) and cvm["pooled"]["rmse"] > 0.05 * np.ptp(y):
            mw.append("Cross-validated error is well above training error: the model is over-fitted.")
        if mte["n"] < 10:
            mw.append(f"The test set has only {mte['n']} rows, so its score is very uncertain.")
        if half is None:
            mw.append("Too few training rows for a prediction interval.")
        inside = float(np.mean(np.abs(y[te] - pte) <= half)) if half is not None else None
        results.append({"algorithm": a, "name": ALGORITHMS[a][0], "bundle": bundle,
                        "config": {"params": {k: v for k, v in (ALGORITHMS[a][2] | (spec.get("params") or {})).items()}, "scaling": cfg.get("scaling", "standard"),
                                   "missing": cfg.get("missing", "impute"), "impute": cfg.get("impute", "median"), "test_size": ts, "split_rule": rule, "seed": SEED, "engine": VERSION},
                        "metrics": {"train": mtr, "test": mte, "cv": cvm, "baseline_rmse": base, "interval_half_width": half, "interval_level": 0.9, "interval_test_coverage": inside},
                        "diagnostics": {"test_actual": y[te].tolist(), "test_predicted": pte.tolist(), "train_actual": y[tr].tolist(), "train_predicted": ptr.tolist(),
                                        "permutation": sorted([{"feature": f, "importance": float(i), "sd": float(s)} for f, i, s in zip(feats, imp.importances_mean, imp.importances_std)], key=lambda r: -r["importance"]),
                                        "shap": sorted([{"feature": f, "mean_abs": float(v)} for f, v in zip(feats, np.abs(sv).mean(axis=0))], key=lambda r: -r["mean_abs"])},
                        "warnings": mw})
    dom = {"numeric": {c: {"min": float(X.iloc[tr][c].min()), "max": float(X.iloc[tr][c].max()), "median": float(X.iloc[tr][c].median())} for c in num},
           "categorical": {c: sorted(X.iloc[tr][c].dropna().astype(str).unique().tolist()) for c in cat},
           "target": {"min": float(y[tr].min()), "max": float(y[tr].max())}, "outcome": outcome_kind(target)}
    return {"models": results, "warnings": warn, "domain": dom, "features": feats, "n_groups": ng, "split_rule": rule}


def _sig(v: float, unc: float | None) -> float:
    """Round to the precision that the uncertainty supports."""
    if unc is None or unc <= 0:
        return float(f"{v:.3g}")
    return float(round(v, max(0, 1 - int(np.floor(np.log10(unc))))))


def predict(bundle: dict, domain: dict, half: float | None, rows: list[dict]) -> list[dict]:
    feats = bundle["features"]
    X = pd.DataFrame([{f: r.get(f) for f in feats} for r in rows])
    for c in bundle["num"]:
        X[c] = pd.to_numeric(X[c], errors="coerce")
    for c in bundle["cat"]:
        X[c] = X[c].astype(object).where(X[c].notna() & (X[c] != ""), np.nan)
    pred = np.ravel(bundle["pipeline"].predict(X))
    sv, base = shap_values(bundle, X)
    out = []
    for i in range(len(X)):
        w, outside = [], 0
        for c in bundle["num"]:
            v, d = X.at[i, c], domain["numeric"][c]
            if pd.isna(v):
                w.append(f"{c} was not given; the model used the training median ({d['median']:.4g}).")
            elif not d["min"] <= v <= d["max"]:
                outside += 1
                w.append(f"Extrapolation: {c} = {v:g} is outside the training range ({d['min']:g} to {d['max']:g}).")
        for c in bundle["cat"]:
            v = X.at[i, c]
            if pd.isna(v):
                w.append(f"{c} was not given; the model used the most common category.")
            elif str(v) not in domain["categorical"][c]:
                outside += 1
                w.append(f"Extrapolation: '{v}' never appeared in training for {c}.")
        v, lo, hi = float(pred[i]), None, None
        if half is not None and not outside:
            lo, hi = v - half, v + half
        elif outside:
            w.append("No interval is given outside the training range, because its error is unknown there.")
        kind = domain.get("outcome")
        if kind == "removal":
            if not 0 <= v <= 100:
                w.append(f"The raw model output was {v:.3g}%, which is physically impossible. Do not use this prediction.")
            lo, hi = (max(lo, 0.0), min(hi, 100.0)) if lo is not None else (None, None)
        elif kind in ("capacity", "final concentration"):
            if v < 0:
                w.append(f"The raw model output was negative ({v:.3g}). Do not use this prediction.")
            lo = max(lo, 0.0) if lo is not None else None
        out.append({"value": _sig(v, half), "lower": None if lo is None else _sig(lo, half), "upper": None if hi is None else _sig(hi, half),
                    "outside_domain": bool(outside), "warnings": w, "base_value": base,
                    "contributions": sorted([{"feature": f, "value": None if pd.isna(X.at[i, f]) else X.at[i, f], "effect": float(s)} for f, s in zip(feats, sv[i])], key=lambda r: -abs(r["effect"]))})
    return out
