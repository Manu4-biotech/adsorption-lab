"""Scientific checks against hand calculations, published reference data and synthetic data with known parameters."""
import math

import numpy as np
import pandas as pd
import pytest

from app.ml import engine
from app.science import applied, calculators, calibration, doe, isotherms, kinetics, statistics, thermodynamics
from app.science.units import UnitError, convert


def run(cid, **v):
    return calculators.run(cid, {k: {"value": x[0], "unit": x[1]} if isinstance(x, tuple) else {"value": x} for k, x in v.items()})


# ---- units -----------------------------------------------------------------
@pytest.mark.parametrize("v,s,t,kw,expect", [
    (1, "g/L", "mg/L", {}, 1000), (250, "µg/L", "mg/L", {}, .25), (250, "ug/L", "mg/L", {}, .25), (50, "mL", "L", {}, .05), (2, "h", "min", {}, 120),
    (1, "mmol/L", "mg/L", {"molar_mass": 51.996}, 51.996), (51.996, "mg/L", "µmol/L", {"molar_mass": 51.996}, 1000), (5, "ppm", "mg/L", {}, 5),
    (5, "ppm", "mg/L", {"density_kg_l": 1.2}, 6), (25, "°C", "K", {}, 298.15), (1, "mmol/g", "mg/g", {"molar_mass": 207.2}, 207.2), (3, "% w/w", "mg/kg", {}, 30000)])
def test_conversion(v, s, t, kw, expect):
    assert convert(v, s, t, **kw)[0] == pytest.approx(expect)


def test_ppm_states_its_assumption():
    assert "assumed" in convert(5, "ppm", "mg/L")[1][0]


@pytest.mark.parametrize("args,kw", [((1, "ppm", "mg/L"), {"matrix": "solid"}), ((1, "mg", "mL"), {}), ((1, "mol/L", "mg/L"), {}), ((1, "furlong", "mm"), {}), ((-300, "°C", "K"), {})])
def test_bad_conversions_raise(args, kw):
    with pytest.raises(UnitError):
        convert(*args, **kw)


# ---- calculators -----------------------------------------------------------
def test_removal_and_capacity_by_hand():
    # (100 - 20) mg/L x 0.05 L / 0.1 g = 40 mg/g; 80 %
    o = run("capacity_e", c0=(100, "mg/L"), ct=(20, "mg/L"), volume=(50, "mL"), mass=(100, "mg"))["outputs"]
    assert o == {"q": pytest.approx(40), "removal": pytest.approx(80)}


def test_mixed_units_agree():
    a = run("capacity_e", c0=(.1, "g/L"), ct=(20000, "µg/L"), volume=(.05, "L"), mass=(.1, "g"))["outputs"]["q"]
    assert a == pytest.approx(40)


def test_kd():
    assert run("kd", c0=100, ce=20, volume=(50, "mL"), mass=.1)["outputs"]["kd"] == pytest.approx(2)


def test_zero_final_concentration_is_full_removal():
    assert run("removal", c0=10, ct=0)["outputs"]["removal"] == 100


def test_dichromate_stock_matches_standard_methods_recipe():
    # 1000 mg/L Cr from K2Cr2O7: 2.829 g/L
    o = run("stock", conc=1000, volume=1, analyte_mass=51.996, salt_mass=294.185, atoms=2, purity=100)["outputs"]
    assert o["mass_g"] == pytest.approx(2.829, abs=.001)


def test_dilution():
    o = run("dilution", c1=1000, c2=10, v2=(100, "mL"))["outputs"]
    assert (o["v1_ml"], o["diluent_ml"]) == (pytest.approx(1), pytest.approx(99))


def test_replicate_statistics():
    o = run("replicates", values=[2, 4, 4, 4, 5, 5, 7, 9])["outputs"]
    assert o["mean"] == 5 and o["sd"] == pytest.approx(2.13809, abs=1e-5) and o["se"] == pytest.approx(.755929, abs=1e-5)
    assert o["ci_high"] - 5 == pytest.approx(2.364624 * .755929, abs=1e-4)


def test_mass_balance_closure():
    r = run("mass_balance", c0=100, cf=20, volume=(1, "L"), mass=2, q_solid=30)
    assert r["outputs"]["closure"] == pytest.approx(80) and r["warnings"]


@pytest.mark.parametrize("cid,kw", [("removal", dict(c0=0, ct=0)), ("removal", dict(c0=10, ct=-1)), ("capacity_e", dict(c0=10, ct=1, volume=1, mass=0)), ("kd", dict(c0=10, ce=0, volume=1, mass=1)),
                                    ("dilution", dict(c1=1, c2=2, v2=1)), ("removal", dict(c0=10)), ("removal", dict(c0=(10, "mL"), ct=1)), ("removal", dict(c0=("abc", "mg/L"), ct=1)), ("removal", dict(c0=(1, "mol/L"), ct=1)), ("removal", dict(c0=float("nan"), ct=1))])
def test_calculator_rejects_invalid(cid, kw):
    with pytest.raises(ValueError):
        run(cid, **kw)


def test_final_above_initial_warns_not_hides():
    r = run("removal", c0=10, ct=11)
    assert r["outputs"]["removal"] == pytest.approx(-10) and r["warnings"]


# ---- calibration -----------------------------------------------------------
PTS = [{"conc": c, "abs": .02 + .7 * c} for c in (0, .2, .4, .6, .8, 1)]


def test_calibration_and_back_calculation():
    f = calibration.fit(PTS, [.02, .02, .02])
    assert f["slope"] == pytest.approx(.7) and f["r2"] == pytest.approx(1)
    assert calibration.back_calculate(f, [.37], 10)["concentration_mg_l"] == pytest.approx(5)


def test_reading_outside_calibration():
    f = calibration.fit([{"conc": c, "abs": .7 * c + e} for c, e in zip((0, .25, .5, .75, 1), (.002, -.003, .001, .002, -.002))])
    assert not calibration.back_calculate(f, [1.4])["in_range"]
    r = calibration.back_calculate(f, [-.1])
    assert r["concentration_mg_l"] is None and r["warnings"]
    assert f["lod"] == pytest.approx(3.3 * f["syx"] / f["slope"])


def test_calibration_needs_three_levels():
    with pytest.raises(ValueError):
        calibration.fit([{"conc": 1, "abs": .1}, {"conc": 1, "abs": .1}, {"conc": 2, "abs": .2}])


# ---- isotherms and kinetics ------------------------------------------------
CE = np.array([.5, 1, 3, 8, 20, 45, 90, 150.])
TRUE_ISO = {"langmuir": (50, .08), "freundlich": (8, .4), "temkin": (9, 4), "sips": (50, .05, .7), "redlich_peterson": (4, .1, .85), "toth": (60, .08, .6)}


@pytest.mark.parametrize("m,p", TRUE_ISO.items())
def test_isotherm_recovers_known_parameters(m, p):
    r = isotherms.analyse(CE, isotherms.MODELS[m].func(CE, *p), [m])["fits"][0]
    assert r["ok"] and [e["value"] for e in r["estimates"]] == pytest.approx(p, rel=1e-3)


T = np.array([0, 2, 5, 10, 20, 40, 60, 120, 240.])
TRUE_KIN = {"pfo": (30, .05), "pso": (30, .004), "elovich": (10, .2), "ipd": (1.5, 4)}


@pytest.mark.parametrize("m,p", TRUE_KIN.items())
def test_kinetics_recovers_known_parameters(m, p):
    r = kinetics.analyse(T, kinetics.MODELS[m].func(T, *p), [m])["fits"][0]
    assert r["ok"] and [e["value"] for e in r["estimates"]] == pytest.approx(p, rel=1e-3)


def test_nist_misra1a_certified_values():
    """NIST StRD Misra1a: y = b1(1 - exp(-b2 x)), the same form as pseudo-first-order. Certified parameters and standard errors."""
    x = [77.6, 114.9, 141.1, 190.8, 239.9, 289.0, 332.8, 378.4, 434.8, 477.3, 536.8, 593.1, 689.1, 760.0]
    y = [10.07, 14.73, 17.94, 23.93, 29.61, 35.18, 40.02, 44.82, 50.76, 55.05, 61.01, 66.40, 75.47, 81.78]
    e = kinetics.analyse(x, y, ["pfo"])["fits"][0]
    assert [p["value"] for p in e["estimates"]] == pytest.approx([238.94212918, 5.5015643181e-4], rel=1e-6)
    assert [p["se"] for p in e["estimates"]] == pytest.approx([2.7070075241, 7.2668688436e-6], rel=1e-4)
    assert e["gof"]["sse"] == pytest.approx(.12455138894, rel=1e-6)


def test_confidence_intervals_cover_truth():
    """95% intervals should contain the true q_m in roughly 95% of simulated experiments."""
    rng, hit = np.random.default_rng(3), 0
    q = isotherms.MODELS["langmuir"].func(CE, 50, .08)
    for _ in range(200):
        e = isotherms.analyse(CE, np.abs(q + rng.normal(0, .8, len(q))), ["langmuir"])["fits"][0]["estimates"][0]
        hit += e["ci"][0] <= 50 <= e["ci"][1]
    assert .90 <= hit / 200 <= .99


def test_ranking_uses_information_criterion_not_r2():
    """Data come from Langmuir. R² always prefers an extra parameter; AICc should pick the true, simpler model most of the time."""
    rng, by_aicc, by_r2 = np.random.default_rng(5), 0, 0
    for _ in range(40):
        q = isotherms.MODELS["langmuir"].func(CE, 50, .08) + rng.normal(0, .5, len(CE))
        c = isotherms.analyse(CE, np.abs(q), ["langmuir", "sips"])["comparison"]
        assert c["criterion"] == "AICc"
        by_aicc += c["rows"][0]["id"] == "langmuir"
        by_r2 += max(c["rows"], key=lambda r: r["r2"])["id"] == "langmuir"
    assert by_aicc >= 32 and by_r2 <= 4


def test_too_few_points_is_refused_with_a_reason():
    f = isotherms.analyse([1, 2, 3], [1, 2, 3], ["sips"])["fits"][0]
    assert not f["ok"] and "needs at least 4" in f["error"]


def test_low_coverage_warning():
    c = np.array([.5, 1, 2, 3, 4, 5.])
    assert any("extrapolation" in w for w in isotherms.analyse(c, isotherms.MODELS["langmuir"].func(c, 50, .02), ["langmuir"])["fits"][0]["warnings"])


def test_boyd_and_plateau():
    q = kinetics.MODELS["pfo"].func(T, 30, .05)
    r = kinetics.analyse(T, q, ["boyd"], q_inf=30)
    assert r["boyd"]["ok"] and r["equilibrium"]["plateau_from_min"] == 60
    assert kinetics.analyse([1, 2, 4, 8, 16], [1, 2, 4, 8, 16], ["ipd"])["equilibrium"]["plateau_from_min"] is None


def test_boyd_branches_meet():
    f = .85
    assert -.4977 - math.log(1 - f) == pytest.approx((math.sqrt(math.pi) - math.sqrt(math.pi - math.pi ** 2 * f / 3)) ** 2, abs=.01)


# ---- thermodynamics --------------------------------------------------------
def test_vant_hoff_recovers_known_values():
    t = np.array([298.15, 308.15, 318.15, 328.15])
    k = np.exp(-20000 / (8.314462618 * t) + 100 / 8.314462618)
    r = thermodynamics.analyse([{"temperature_c": a - 273.15, "k": b} for a, b in zip(t, k)], "dimensionless")
    assert r["dH_kJ_mol"] == pytest.approx(20) and r["dS_J_mol_K"] == pytest.approx(100)
    assert r["rows"][0]["dG_kJ_mol"] == pytest.approx(20 - 298.15 * .1)


def test_thermo_refuses_two_temperatures_and_zero_k():
    with pytest.raises(ValueError):
        thermodynamics.analyse([{"temperature_c": 25, "k": 1}, {"temperature_c": 35, "k": 2}], "kd")
    with pytest.raises(ValueError):
        thermodynamics.analyse([{"temperature_c": 25, "k": 0}, {"temperature_c": 35, "k": 2}, {"temperature_c": 45, "k": 3}], "kd")


# ---- statistics ------------------------------------------------------------
def test_welch_against_reference():
    a, b = [27.5, 21, 19, 23.6, 17, 17.9, 16.9, 20.1, 21.9, 22.6, 23.1, 19.6, 19, 21.7, 21.4], [27.1, 22, 20.8, 23.4, 23.4, 23.5, 25.8, 22, 24.8, 20.2, 21.9, 22.1, 22.9, 30.5, 24.4]
    r = statistics.ttest(a, b)
    ma, mb, va, vb = np.mean(a), np.mean(b), np.var(a, ddof=1) / 15, np.var(b, ddof=1) / 15
    assert r["statistic"] == pytest.approx((ma - mb) / math.sqrt(va + vb)) and r["df"] == pytest.approx((va + vb) ** 2 / (va ** 2 / 14 + vb ** 2 / 14))


def test_anova_by_hand():
    # Textbook example: F = 9.3 with 2 and 15 df
    r = statistics.anova({"a": [6, 8, 4, 5, 3, 4], "b": [8, 12, 9, 11, 6, 8], "c": [13, 9, 11, 8, 7, 12]})
    assert r["table"][0]["f"] == pytest.approx(9.3, abs=.05) and r["table"][0]["ss"] == pytest.approx(84) and r["table"][1]["ss"] == pytest.approx(68)
    assert r["p"] == pytest.approx(.0024, abs=.0002) and len(r["posthoc"]["rows"]) == 3


def test_paired_needs_equal_lengths_and_outliers_are_only_flagged():
    with pytest.raises(ValueError):
        statistics.ttest([1, 2, 3], [1, 2], paired=True)
    r = statistics.outliers([10, 10.1, 9.9, 10.05, 9.95, 10.02, 15])
    assert r["grubbs"]["flagged"] and r["n"] == 7 and "Nothing was removed" in r["warnings"][0]


def test_regression_recovers_line():
    x = np.arange(20.)
    r = statistics.regression(pd.DataFrame({"y": 3 + 2 * x + np.sin(x) * .01, "x": x}), "y", ["x"])
    assert r["coefficients"][1]["estimate"] == pytest.approx(2, abs=.01)


# ---- designs ---------------------------------------------------------------
F3 = [{"name": n, "low": lo, "high": hi} for n, lo, hi in (("pH", 3, 7), ("dose", 1, 3), ("C0", 20, 60))]


@pytest.mark.parametrize("kind,centre,n", [("factorial", 0, 8), ("ccd", 6, 20), ("bbd", 3, 15)])
def test_design_sizes(kind, centre, n):
    assert doe.generate(kind, F3, centre=centre)["n_runs"] == n


def test_ccd_is_rotatable_and_bbd_avoids_corners():
    a = max(abs(c) for r in doe.generate("ccd", F3)["runs"] for c in r["coded"])
    assert a == pytest.approx(8 ** .25)
    assert all(sum(abs(c) for c in r["coded"]) in (0, 2) for r in doe.generate("bbd", F3)["runs"])


def test_impossible_axial_points_warn():
    assert doe.generate("ccd", [{"name": "dose", "low": .1, "high": 5}, {"name": "pH", "low": 3, "high": 7}])["warnings"]


def test_response_surface_finds_known_optimum():
    d = doe.generate("ccd", F3, centre=6)
    A = np.array([r["actual"] for r in d["runs"]])
    y = 90 - 2 * (A[:, 0] - 5.5) ** 2 - 5 * (A[:, 1] - 2.2) ** 2 - .01 * (A[:, 2] - 35) ** 2 + np.random.default_rng(0).normal(0, .05, len(A))
    s = doe.response_surface(F3, A.tolist(), y.tolist())["stationary_point"]
    assert s["nature"] == "maximum" and s["inside_region"]
    assert list(s["actual"].values()) == pytest.approx([5.5, 2.2, 35], rel=.03)


# ---- applied ---------------------------------------------------------------
def test_treatment_dose_by_hand():
    # q at 1 mg/L = 50 x 0.1 / 1.1 = 4.545 mg/g; dose = 9 / 4.545 = 1.98 g/L; 1000 L needs 1.98 kg
    r = applied.treatment(1000, [{"name": "Cr", "c0_mg_l": 10, "target_mg_l": 1, "q_m": 50, "k_l": .1}], 200)
    assert r["dose_g_l"] == pytest.approx(1.98) and r["fresh_adsorbent_kg"] == pytest.approx(1.98) and r["adsorbent_cost"] == pytest.approx(396)


def test_cost_by_hand_and_nothing_invented():
    r = applied.cost({"biomass": 100}, 10, 8, 2, 2, 9)
    # (100 + 80) / 2 = 90 per kg; 90 x 2 / 1000 = 0.18 per L; / 0.009 g = 20 per g
    assert r["preparation_per_kg"] == 90 and r["per_litre"] == pytest.approx(.18) and r["per_gram_removed"] == pytest.approx(20)
    assert "drying" in r["warnings"][0]


def test_rank_leaves_gaps_unscored():
    r = applied.rank([{"name": "A", "q": 10}, {"name": "B", "q": 20}, {"name": "C", "q": None}], [{"key": "q", "weight": 1, "higher_is_better": True}])
    assert [x["name"] for x in r["rows"]] == ["B", "A", "C"] and r["rows"][2]["score"] is None


# ---- machine learning safeguards ------------------------------------------
def data(n=90, seed=1):
    g = np.random.default_rng(seed)
    d = pd.DataFrame({"paper": g.integers(0, 15, n).astype(str), "biomass": g.choice(["agave", "tea"], n), "pH": g.uniform(2, 8, n), "dosage_g_l": g.uniform(.5, 5, n), "c0_mg_l": g.uniform(5, 100, n)})
    d["removal_pct"] = (90 - 8 * (d.pH - 2) + 3 * d.dosage_g_l - .2 * d.c0_mg_l + g.normal(0, 2, n)).clip(0, 100)
    return d


CFG = {"target": "removal_pct", "features": ["biomass", "pH", "dosage_g_l", "c0_mg_l"], "group_column": "paper", "algorithms": [{"id": "linear"}]}


@pytest.mark.parametrize("col", ["qe", "q_mg_g", "Ce", "ct_mg_l", "adsorption capacity", "Kd"])
def test_features_from_the_same_outcome_are_blocked(col):
    d = data()
    d[col] = d.removal_pct * .4
    with pytest.raises(ValueError, match="leak"):
        engine.train(d, CFG | {"features": ["pH", col]})


def test_groups_never_straddle_the_split():
    d = data()
    g, _ = engine.make_groups(d, CFG["features"], "paper")
    from sklearn.model_selection import GroupShuffleSplit
    tr, te = next(GroupShuffleSplit(1, test_size=.2, random_state=engine.SEED).split(d, d.removal_pct, g))
    assert not set(d.paper.iloc[tr]) & set(d.paper.iloc[te])


def test_replicates_share_a_group_across_papers():
    d = pd.DataFrame({"paper": ["1", "2", "3"], "pH": [2, 2, 5]})
    g, _ = engine.make_groups(d, ["pH"], "paper")
    assert g[0] == g[1] != g[2]


def test_preprocessing_is_fitted_on_training_rows_only():
    d = data()
    r = engine.train(d, CFG)
    b = r["models"][0]["bundle"]
    mean = b["pipeline"]["pre"].named_transformers_["num"]["scale"].mean_[0]
    n = r["models"][0]["metrics"]["train"]["n"]
    assert b["pipeline"]["pre"].named_transformers_["num"]["scale"].n_samples_seen_ == n < len(d) and mean != pytest.approx(d.pH.mean(), abs=1e-9)


def test_target_is_never_imputed_and_small_data_warns():
    d = data(40)
    d.loc[:4, "removal_pct"] = np.nan
    r = engine.train(d, CFG)
    m = r["models"][0]["metrics"]
    assert m["train"]["n"] + m["test"]["n"] == 35 and any("Small dataset" in w for w in r["warnings"])


def test_out_of_range_prediction_warns_and_gives_no_interval():
    r = engine.train(data(), CFG)
    m = r["models"][0]
    inside, outside, new = engine.predict(m["bundle"], r["domain"], m["metrics"]["interval_half_width"], [{"biomass": "agave", "pH": 4, "dosage_g_l": 2, "c0_mg_l": 40}, {"biomass": "agave", "pH": 12, "dosage_g_l": 2, "c0_mg_l": 40}, {"biomass": "rice", "pH": 4, "dosage_g_l": 2, "c0_mg_l": 40}])
    assert inside["lower"] is not None and not inside["outside_domain"]
    for x in (outside, new):
        assert x["outside_domain"] and x["lower"] is None and any("Extrapolation" in w for w in x["warnings"])


@pytest.mark.parametrize("a", list(engine.ALGORITHMS))
def test_each_algorithm_trains_and_shap_adds_up(a):
    r = engine.train(data(120), CFG | {"algorithms": [{"id": a}]})
    m = r["models"][0]
    p = engine.predict(m["bundle"], r["domain"], None, [{"biomass": "tea", "pH": 4, "dosage_g_l": 2, "c0_mg_l": 40}])[0]
    assert m["metrics"]["test"]["r2"] > .5
    assert p["base_value"] + sum(c["effect"] for c in p["contributions"]) == pytest.approx(p["value"], rel=.02)
