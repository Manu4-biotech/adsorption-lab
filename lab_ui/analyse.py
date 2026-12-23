import plotly.graph_objects as go
import streamlit as st

from .core import COLORS, DASH, TYPE_COLOR, attempt, call, can_edit, chart, ci, figure_downloads, fmt, form, get, header, name, num, numbers, pairs, past, pick_experiments, pick_type, points, post, provenance, pval, table, warn


@st.cache_data
def spec(what):
    return call("GET", f"/science/{what}")


def calculator():
    header("Adsorption calculator", "Every result is stored with its inputs, units, formula version and assumptions.")
    a, b, c, d = st.tabs(["Calculations", "UV-Vis calibration", "Unit conversion", "History"])
    with a:
        S = {x["id"]: x for x in spec("calculators")}
        i = st.selectbox("Calculation", list(S), index=2, format_func=lambda k: S[k]["title"])
        s = S[i]
        st.markdown(f"`{s['formula']}`")
        with st.form("calc" + i):
            v = {}
            for f in s["fields"]:
                x, y = st.columns([3, 1])
                l = f["label"] + ("" if f["required"] else " (optional)")
                if f["kind"] == "list":
                    val = x.text_input(l, help="Separate values with commas", key=i + f["key"])
                else:
                    val = x.number_input(l, value=None, format="%g", key=i + f["key"], help=f["help"] or None)
                u = y.selectbox("Unit", f["units"], index=f["units"].index(f["default_unit"]), key=i + f["key"] + "u", disabled=len(f["units"]) == 1)
                v[f["key"]] = (val, u, f["kind"])
            go_ = st.form_submit_button("Calculate", type="primary", disabled=not can_edit())
        if go_:
            with attempt():
                body = {k: {"value": numbers(x) if t == "list" else x, "unit": u} for k, (x, u, t) in v.items() if x not in (None, "")}
                st.session_state.calc = (i, post(f"/calculate/{i}", {"values": body}))
        if st.session_state.get("calc", ("",))[0] == i:
            r = st.session_state.calc[1]
            o = r["outputs"]
            if "table" in o["outputs"]:
                table(o["outputs"]["table"], {"target_mg_l": "Target (mg/L)", "stock_ml": "Stock (mL)", "diluent_ml": "Diluent (mL)"}, key="wk", download="working-standards")
            else:
                items = list(o["labels"].items())
                for n in range(0, len(items), 3):
                    for col, (k, (l, u)) in zip(st.columns(3), items[n:n + 3]):
                        col.metric(l, f"{fmt(o['outputs'][k])} {u}")
            warn(r["warnings"])
            provenance(r)
    with b:
        _uv()
    with c:
        U = list(dict.fromkeys(x for v in spec("units").values() for x in v))
        st.caption("ppm is a mass ratio. In water it equals mg/L only when the density is close to 1 kg/L; in a solid it means mg/kg.")
        v = form("conv", [dict(k="value", l="Value", t="num", req=1, d=1), dict(k="source", l="From", t="pick", req=1, o=U), dict(k="target", l="To", t="pick", req=1, o=U), dict(k="matrix", l="Sample", t="pick", req=1, o={"aqueous": "Solution", "solid": "Solid"}), dict(k="density_kg_l", l="Density (kg/L), for ppm", t="num", lo=0), dict(k="molar_mass", l="Molar mass (g/mol), for molar units", t="num", lo=0)], {"source": "ppm", "target": "mg/L"}, "Convert", 3)
        if v:
            with attempt():
                r = call("POST", "/science/convert", json=v)
                st.metric("Result", f"{fmt(r['value'], 6)} {v['target']}")
                st.caption(" ".join(r["assumptions"]))
    with d:
        h = get("/calculations", kind="calculator", limit=200)

        def res(r):
            o = r["outputs"]
            if "labels" not in o:
                return f"{fmt(o['concentration_mg_l'])} mg/L"
            k, (l, u) = next(iter(o["labels"].items()))
            return "Table" if k == "table" else f"{fmt(o['outputs'][k])} {u}"
        table(h, {lambda r: r["created_at"][:16].replace("T", " "): "When (UTC)", "title": "Calculation", res: "Result", lambda r: "; ".join(f"{k} = {x['value']} {x.get('unit', '')}" for k, x in r["inputs"].items() if isinstance(x, dict)): "Inputs"}, key="hist", download="calculations") if h else st.info("No calculations yet.")


def _uv():
    cs = {c["id"]: c for c in get("/calibrations")}
    if cs:
        i = st.selectbox("Calibration curve", list(cs), format_func=lambda k: cs[k]["name"])
        c, f = cs[i], cs[i]["fit"]
        chart([go.Scatter(x=[p["conc"] for p in c["points"]], y=[p["abs"] - f["blank"] for p in c["points"]], mode="markers", name="Standards", marker=dict(color=COLORS[0], size=9)), go.Scatter(x=f["range"], y=[f["slope"] * x + f["intercept"] for x in f["range"]], mode="lines", name="Fitted line", line=dict(color="#1b2523"))], "Concentration (mg/L)", "Absorbance (blank corrected)", 320, "cal")
        st.markdown(f"A = {fmt(f['slope'])} C + {fmt(f['intercept'], 3)}. R² = {f['r2']:.5f}. Range {fmt(f['range'][0])} to {fmt(f['range'][1])} mg/L. LOD {fmt(f['lod'], 2)}, LOQ {fmt(f['loq'], 2)} mg/L.")
        st.caption(f["lod_basis"])
        warn(f["warnings"])
        v = form("rd" + i, [dict(k="a", l="Absorbance readings of one sample, with commas", req=1), dict(k="dilution", l="Dilution factor", t="num", lo=1, d=1, req=1)], submit="Calculate concentration")
        if v and can_edit():
            with attempt():
                r = post(f"/calibrations/{i}/read", {"absorbances": numbers(v["a"]), "dilution": v["dilution"]})
                st.metric("Concentration", f"{fmt(r['outputs']['concentration_mg_l'])} mg/L")
                st.caption(f"95% CI {ci(r['outputs']['ci'])} mg/L")
                warn(r["warnings"])
                provenance(r)
    else:
        st.info("Concentrations are only calculated from a calibration you supply.")
    if can_edit():
        with st.expander("Add calibration", expanded=not cs):
            v = form(f"nc{len(cs)}", [dict(k="name", l="Name", req=1), dict(k="analyte", l="Analyte"), dict(k="wavelength_nm", l="Wavelength (nm)", t="num", lo=0), dict(k="b", l="Blank absorbances, with commas", h="Three or more also give the detection limit"), dict(k="p", l="Concentration (mg/L), raw absorbance: one standard per line", t="area", req=1)], submit="Fit and save")
            if v:
                with attempt("Calibration saved.", rerun=True):
                    post("/calibrations", {"name": v["name"], "analyte": v["analyte"], "wavelength_nm": v["wavelength_nm"], "points": [{"conc": a, "abs": b} for a, b in pairs(v["p"])], "blanks": numbers(v["b"])})


def isotherms():
    _fit("isotherm")


def kinetics():
    _fit("kinetics")


def _fit(kind):
    iso = kind == "isotherm"
    X, Y = ("Cₑ (mg/L)", "qₑ (mg/g)") if iso else ("Time (min)", "qₜ (mg/g)")
    header("Adsorption isotherms" if iso else "Adsorption kinetics", "Fit models by nonlinear regression and compare them on information criteria. A good fit describes the data; it does not prove a mechanism.")
    M = {m["id"]: m for m in spec("models")[kind]}
    with st.expander("Set up a fit", expanded=True):
        src = st.radio("Data", ["Stored data", "Type data"], horizontal=True, key=kind + "src")
        ids, text = [], ""
        if src == "Stored data":
            ids = pick_experiments(kind + "e")
        else:
            text = st.text_area(f"{X}, {Y}: one pair per line", height=180, key=kind + "txt")
        t = pick_type(kind + "t")
        ms = st.multiselect("Models", list(M), ["langmuir", "freundlich", "temkin"] if iso else ["pfo", "pso", "elovich"], format_func=lambda k: M[k]["name"], key=kind + "m")
        a, b = st.columns(2)
        title = a.text_input("Title", key=kind + "ti")
        with b:
            ex = num("Temperature (°C), optional", key=kind + "x") if iso else num("q∞ for Boyd (mg/g), optional", key=kind + "x", lo=0)
        if st.button("Fit models", type="primary", disabled=not can_edit() or not ms):
            with attempt():
                p = pairs(text) if src == "Type data" else None
                r = post(f"/analysis/{kind}", {"title": title, "label": t, "experiment_ids": ids, "models": ms, "x": [i[0] for i in p] if p else None, "y": [i[1] for i in p] if p else None, "temperature_c" if iso else "q_inf": ex})
                st.session_state[kind + "r"] = r["id"]
    c = past(kind, kind + "r")
    if not c:
        st.info("Six or more concentrations that reach the plateau give usable parameters." if iso else "Several points before half the uptake make the rate constants reliable.")
        return
    o = c["outputs"]
    good = [f for f in o["fits"] if f["ok"]]
    for f in o["fits"]:
        if not f["ok"]:
            st.error(f["error"])
    boyd = o.get("boyd")
    tabs = st.tabs(["Data and fits", "Residuals"] + (["Boyd plot"] if boyd else []))
    if good:
        big = max(good, key=lambda f: len(f["x"]))
        with tabs[0]:
            chart([points(big["x"], big["y"], c["label"])] + [go.Scatter(x=f["curve"]["x"], y=f["curve"]["y"], mode="lines", name=f["name"] + " (fitted)", line=dict(color=COLORS[i % 6], dash=DASH[i % 6], width=2)) for i, f in enumerate(good)], X, Y, 430, kind + "c")
            figure_downloads(c)
        with tabs[1]:
            chart([go.Scatter(x=f["x"], y=f["residuals"], mode="markers", name=f["name"], marker=dict(color=COLORS[i % 6], size=9, symbol=["circle", "square", "diamond", "triangle-up", "cross", "x"][i % 6])) for i, f in enumerate(good)] + [go.Scatter(x=[min(big["x"]), max(big["x"])], y=[0, 0], mode="lines", showlegend=False, line=dict(color="#1b2523", width=1))], X, "Measured − fitted (mg/g)", 400, kind + "re")
    if boyd:
        with tabs[2]:
            if boyd["ok"]:
                chart([go.Scatter(x=boyd["x"], y=boyd["y"], mode="markers", name="Bt", marker=dict(color=TYPE_COLOR[c["label"]], size=9)), go.Scatter(**boyd["curve"], mode="lines", name="Linear fit", line=dict(color=COLORS[1]))], "Time (min)", "Bt", 380, "boyd")
                st.write(f"Intercept {fmt(boyd['intercept'], 3)} (95% CI {ci(boyd['intercept_ci'])}). " + ("The interval includes zero, which is compatible with particle diffusion control." if boyd["through_origin"] else "The interval excludes zero, so film diffusion probably contributes."))
            else:
                st.warning(boyd["error"])
    if not iso:
        e = o["equilibrium"]["plateau_from_min"]
        st.write(f"Uptake is level from **{fmt(e)} min** ({o['equilibrium']['rule']})." if e is not None else "No plateau was reached, so equilibrium time cannot be estimated.")
    warn(c["warnings"])
    if good:
        st.subheader("Parameters")
        table([e | {"m": f["name"]} for f in good for e in f["estimates"]], {"m": "Model", "symbol": "Parameter", "value": "Estimate", "se": "Std. error", lambda e: ci(e["ci"]): "95% CI", "unit": "Unit"}, key=kind + "p", download=kind + "-parameters")
        ex = [f"{f['name']}, {k.replace('_', ' ')}: {ci(v) if isinstance(v, list) else fmt(v, 3)}" for f in good for k, v in f["derived"].items() if v is not None]
        if ex:
            st.caption(". ".join(ex) + ".")
    m = o["comparison"]
    if m and m["rows"]:
        st.subheader("Model comparison")
        st.caption(f"Ranked by {m['criterion']}. R² is shown but not used for ranking, because it always rewards extra parameters." if m["criterion"] else "These fits are not ranked.")
        table(m["rows"], {"name": "Model", "delta": f"Δ{m['criterion'] or ''}", "weight": "Weight", "rmse": "RMSE", "mae": "MAE", "aic": "AIC", "r2": "R²", "adj_r2": "Adj. R²", "n": "n"}, key=kind + "cmp", download=kind + "-comparison")
        for n in m["notes"]:
            st.caption(n)
    provenance(c)


def thermodynamics():
    header("Thermodynamics", "Van't Hoff analysis for ΔH°, ΔS° and ΔG°. At least three temperatures are required.")
    R = {"langmuir": "Langmuir K_L (L/mg)", "kd": "Distribution coefficient K_d (L/g)", "dimensionless": "Dimensionless K°"}
    with st.expander("Set up", expanded=True):
        r = st.selectbox("Which constant do you have?", list(R), format_func=R.get)
        mm = num("Molar mass of adsorbate (g/mol)", lo=0) if r == "langmuir" else None
        if r == "kd":
            st.caption("K_d is valid only where uptake is linear with concentration.")
            k = get("/analysis/kd-by-temperature")
            if k:
                table(k, {"adsorbent": "Adsorbent", "pollutant": "Pollutant", "c0_mg_l": "C₀ (mg/L)", "temperature_c": "T (°C)", "kd_l_g": "K_d (L/g)", "n": "n"}, key="kd")
        t = st.text_area("Temperature (°C), constant: one pair per line")
        title = st.text_input("Title")
        if st.button("Calculate", type="primary", disabled=not can_edit()):
            with attempt():
                st.session_state.thr = post("/analysis/thermodynamics", {"title": title, "route": r, "molar_mass": mm, "points": [{"temperature_c": a, "k": b} for a, b in pairs(t)]})["id"]
    c = past("thermodynamics", "thr")
    if not c:
        return
    o = c["outputs"]
    a, b = st.columns(2)
    a.metric("ΔH° (kJ/mol)", fmt(o["dH_kJ_mol"], 3))
    a.caption(f"95% CI {ci(o['dH_ci'])}")
    b.metric("ΔS° (J/(mol·K))", fmt(o["dS_J_mol_K"], 3))
    b.caption(f"95% CI {ci(o['dS_ci'])}")
    chart([go.Scatter(x=o["plot"]["x"], y=o["plot"]["y"], mode="markers", name="Data", marker=dict(color=COLORS[0], size=10)), go.Scatter(x=o["plot"]["fit_x"], y=o["plot"]["fit_y"], mode="lines", name=f"Linear fit, R² {o['r2']:.4f}", line=dict(color="#1b2523"))], "1000/T (K⁻¹)", "ln K°", 360, "vh")
    figure_downloads(c)
    warn(c["warnings"])
    table(o["rows"], {"temperature_k": "T (K)", "K0": "K°", "lnK0": "ln K°", "dG_kJ_mol": "ΔG° (kJ/mol)", "dG_from_fit_kJ_mol": "ΔG° from fit"}, key="thg", download="thermodynamics")
    provenance(c)


TESTS = {"describe": "Describe groups", "ttest": "Compare two groups (t-test)", "paired": "Paired t-test", "anova": "Compare three or more (ANOVA)", "regression": "Linear regression", "correlation": "Correlation matrix", "outliers": "Outlier check", "consistency": "Replicate consistency"}
VARS = ["removal_pct", "q_mg_g", "ct_mg_l", "c0_mg_l", "dosage_g_l", "ph", "time_min", "temperature_c", "pyrolysis_temp_c", "surface_area_m2_g", "cycle"]
FACT = ["ph", "experiment", "adsorbent", "pollutant", "dosage_g_l", "c0_mg_l", "time_min", "temperature_c", "pyrolysis_temp_c", "cycle"]


def statistics():
    header("Statistical analysis", "Tests report effect sizes, intervals and assumption checks next to the p-value. No data point is ever removed automatically.")
    a, b = st.tabs(["Tests", "Response surface (RSM)"])
    with a:
        _tests()
    with b:
        _rsm()


def _tests():
    with st.expander("Set up", expanded=True):
        t = st.selectbox("Analysis", list(TESTS), index=3, format_func=TESTS.get)
        many = t in ("regression", "correlation")
        src = st.radio("Data", ["Stored data", "Type data"], horizontal=True, key="st-src")
        body = {"test": t}
        text = ""
        if src == "Stored data":
            body["experiment_ids"] = pick_experiments("st-e", "Choose none to use every experiment")
            body["label"] = pick_type("st-t")
            body["response"] = st.selectbox("Response", VARS, format_func=name)
            if many:
                body["predictors"] = st.multiselect("Predictors" if t == "regression" else "Other variables", [v for v in VARS if v != body["response"]], ["ph"] if body["response"] != "ph" else [], format_func=name)
            else:
                body["factor"] = st.selectbox("Group by", FACT, format_func=name)
        else:
            text = st.text_area("One group per line, such as  pH 2: 91.2, 90.8, 92.0" if not many else "One variable per line, response first, such as  removal: 90, 85, 70", height=140)
        if t == "correlation":
            body["method"] = st.selectbox("Method", ["pearson", "spearman"], format_func=str.capitalize)
        if t == "consistency":
            body["limit_rsd"] = st.number_input("RSD limit (%)", 0.1, 100.0, 10.0)
        body["title"] = st.text_input("Title", key="st-ti") or TESTS[t]
        if st.button("Run analysis", type="primary", disabled=not can_edit()):
            with attempt():
                if src == "Type data":
                    g = {}
                    for i, l in enumerate((x for x in text.splitlines() if x.strip()), 1):
                        if ":" not in l:
                            raise ValueError(f"Line {i} needs a name, a colon and values.")
                        n, v = l.split(":", 1)
                        g[n.strip()] = numbers(v)
                    if not g:
                        raise ValueError("Type the data first.")
                    body["groups"] = g
                st.session_state["st-r"] = post("/analysis/statistics", body)["id"]
    c = past("statistics", "st-r")
    if not c:
        return
    o, y = c["outputs"], "Value" if c["inputs"].get("groups") else name(c["inputs"].get("response", ""))
    st.subheader(c["title"])
    ms = [("p-value", pval(o.get("p", o.get("f_p"))) if "p" in o or "f_p" in o else None), ("t", fmt(o["statistic"], 3) if "statistic" in o else None), ("Mean difference", fmt(o["difference"], 3) if "difference" in o else None), ("Effect size d", fmt(o["effect_size_d"], 3) if "effect_size_d" in o else None), ("Welch ANOVA p", pval(o["welch_p"]) if o.get("welch_p") is not None else None), ("η²", fmt(o["eta_squared"], 3) if "eta_squared" in o else None), ("R²", fmt(o["r2"], 3) if "r2" in o else None)]
    ms = [m for m in ms if m[1]]
    if ms:
        st.caption(o.get("test", ""))
        for col, (k, v) in zip(st.columns(len(ms)), ms):
            col.metric(k, v)
        if "difference" in o:
            st.caption(f"95% CI of the difference: {ci(o['ci'])}")
    if o.get("groups"):
        g, raw = o["groups"], o.get("raw_groups") or {}
        chart(([go.Scatter(x=[k for k, v in raw.items() for _ in v], y=[i for v in raw.values() for i in v], mode="markers", name="Values", marker=dict(color="#9aa6a3", symbol="circle-open"))] if raw else []) + [go.Scatter(x=[i["name"] for i in g], y=[i["mean"] for i in g], error_y=dict(array=[i["ci"][1] - i["mean"] for i in g], color=COLORS[0]), mode="markers", name="Mean and 95% CI", marker=dict(color=COLORS[0], size=10))], "", y, 360, "stg", xaxis=dict(type="category"))
        figure_downloads(c)
        table(g, {"name": "Group", "n": "n", "mean": "Mean", "sd": "SD", "se": "SE", lambda i: ci(i["ci"]): "95% CI", "median": "Median", "rsd": "RSD (%)"}, key="stgt", download="groups")
    if o.get("table"):
        table(o["table"], {"source": "Source", "ss": "Sum of squares", "df": "df", "ms": "Mean square", "f": "F", lambda r: pval(r["p"]): "p"}, key="aov")
    if o.get("posthoc"):
        st.markdown(f"**Pairwise comparisons ({o['posthoc']['method']})**")
        table(o["posthoc"]["rows"], {"a": "Group", "b": "Against", "difference": "Difference", lambda r: ci(r["ci"]): "95% CI", lambda r: pval(r["p"]): "Adjusted p"}, key="ph", download="pairwise")
    if o.get("coefficients"):
        _coef(o["coefficients"], "co")
        x, z = st.columns(2)
        with x:
            chart([go.Scatter(x=o["fitted"], y=o["observed"], mode="markers", marker=dict(color=COLORS[0]))], "Fitted", "Observed", 300, "rf")
        with z:
            chart([go.Scatter(x=o["fitted"], y=o["residuals"], mode="markers", marker=dict(color=COLORS[1]))], "Fitted", "Residual", 300, "rr")
    if o.get("r"):
        n = [name(k) for k in o["columns"]]
        chart([go.Heatmap(z=o["r"], x=n, y=n, zmin=-1, zmax=1, colorscale=[[0, "#b34d14"], [.5, "#fff"], [1, "#0b6e69"]], text=[[fmt(v, 2) for v in r] for r in o["r"]], texttemplate="%{text}")], height=max(340, 80 + 48 * len(n)), key="hm", yaxis=dict(autorange="reversed"))
    if o.get("by_group"):
        table([{"g": k, **v} for k, v in o["by_group"].items()], {"g": "Group", "n": "n", lambda r: r["grubbs"]["value"]: "Most extreme", lambda r: "Flagged" if r["grubbs"]["flagged"] else "Not flagged": "Grubbs", lambda r: ", ".join(fmt(x["value"]) for x in r["iqr"]["flagged"]) or "None": "IQR rule"}, key="ol")
    if o.get("rows"):
        table(o["rows"], {"name": "Group", "n": "n", "mean": "Mean", "sd": "SD", "rsd": "RSD (%)", "consistent": "Within limit"}, key="cons")
    warn(c["warnings"])
    provenance(c)


def _coef(rows, key):
    table(rows, {lambda r: name(r["term"]): "Term", "estimate": "Estimate", "se": "SE", lambda r: ci(r["ci"]): "95% CI", lambda r: pval(r["p"]): "p"}, key=key, download="coefficients")


def _rsm():
    D = {e["id"]: e for e in get("/experiments") if (e.get("design") or {}).get("kind") in ("ccd", "bbd", "factorial")}
    if D:
        i = st.selectbox("Saved design", list(D), format_func=lambda k: f"{D[k]['code']} {D[k]['title']}")
        d = D[i]["design"]
        n = st.text_input("Response name", "Removal (%)")
        t = st.text_area(f"Responses in run order, {d['n_runs']} values", key="rsmt")
        if st.button("Fit response surface", type="primary", disabled=not can_edit()):
            with attempt():
                y = numbers(t)
                if len(y) != d["n_runs"]:
                    raise ValueError(f"The design has {d['n_runs']} runs; you entered {len(y)} responses.")
                st.session_state.rsmr = post("/analysis/rsm", {"title": f"{D[i]['code']}: {n}", "response_name": n, "factors": [{k: f[k] for k in ("name", "low", "high")} for f in d["factors"]], "runs": [r["actual"] for r in d["runs"]], "response": y})["id"]
    else:
        st.info("Create a design first under Experiment designer, Statistical designs.")
    c = past("rsm", "rsmr")
    if not c:
        return
    o = c["outputs"]
    f, s = o["surface"], o["stationary_point"]
    chart([go.Contour(x=f["x"], y=f["y"], z=f["z"], colorscale=[[0, "#f1f6f5"], [1, "#0b6e69"]], contours=dict(showlabels=True))], f["x_name"], f["y_name"], 440, "rsmc")
    if f["held"]:
        st.caption("Held at mid-level: " + ", ".join(f"{k} = {fmt(v)}" for k, v in f["held"].items()))
    if s:
        st.write(f"The fitted {s['nature']} is at {', '.join(f'{k} = {fmt(v, 3)}' for k, v in s['actual'].items())}, with a predicted response of {fmt(s['predicted'], 3)}. " + ("It lies inside the tested region. Confirm it with a new experiment." if s["inside_region"] else "It lies outside the tested region, so do not report it as an optimum."))
    st.caption(f"R² {fmt(o['r2'], 3)}, adjusted {fmt(o['adj_r2'], 3)}, predicted {fmt(o['pred_r2'], 3)}. Model p {pval(o['model_p'])}." + (f" Lack of fit p {pval(o['lack_of_fit']['p'])}." if o["lack_of_fit"] else ""))
    _coef(o["terms"], "rsmk")
    warn(c["warnings"])
    provenance(c)
