import plotly.graph_objects as go
import streamlit as st

from . import boot
from .analyse import spec
from .core import COLORS, MARK, attempt, can_edit, chart, ci, fetch, fmt, form, get, header, name, num, post, project, table, warn

STATUS = {"unreviewed": "Needs review", "validated": "Validated", "partially_validated": "Partially validated", "not_validated": "Not validated"}


def studio():
    header("Machine learning studio", "Train and compare models on approved datasets. Rows from the same source always stay on one side of the train and test split.")
    a, b, c = st.tabs(["Datasets", "Train", "Models"])
    ds = get("/ml/datasets")
    with a:
        _datasets(ds)
    with b:
        _train([d for d in ds if d["approved"]])
        _runs()
    with c:
        _models()


def _datasets(ds):
    if can_edit():
        with st.expander("Upload a dataset", expanded=not ds):
            st.caption("CSV or Excel, one row per experiment. Include a column naming the paper or batch.")
            f = st.file_uploader("Dataset file", ["csv", "xlsx"], key=f"ds{len(ds)}")
            n = st.text_input("Name", f.name.rsplit(".", 1)[0] if f else "")
            t = st.selectbox("Data type", ["literature", "experimental", "simulated"], format_func=lambda x: f"{MARK[x]} {x.capitalize()}")
            if st.button("Upload dataset", type="primary", disabled=not f):
                with attempt("Dataset uploaded.", rerun=True):
                    post("/ml/datasets/upload", files={"file": (f.name, f.getvalue())}, data={"name": n, "label": t})
        with st.expander("Use this project's measurements"):
            v = form(f"sn{len(ds)}", [dict(k="name", l="Name", req=1), dict(k="label", l="Data type", t="pick", req=1, o=["experimental", "literature", "simulated"])], submit="Create snapshot")
            if v:
                with attempt("Snapshot created.", rerun=True):
                    post("/ml/datasets/snapshot", v)
    if not ds:
        return
    r = table(ds, {lambda d: f"{d['name']} v{d['version']}": "Dataset", "label": "Type", "n_rows": "Rows", "origin": "Origin", "approved": "Approved"}, key="dst", select=True)
    if not r:
        st.caption("Select a dataset to inspect or approve it.")
        return
    if not r["approved"]:
        if project()["role"] == "owner":
            if st.button(f"Approve {r['name']} v{r['version']} for training", type="primary"):
                with attempt("Approved.", rerun=True):
                    post(f"/ml/datasets/{r['id']}/approve")
        else:
            st.info("A project owner must approve this dataset before training.")
    table(r["profile"]["columns"], {"name": "Column", "type": "Kind", "missing": "Missing", "unique": "Distinct", lambda c: f"{fmt(c.get('min'))} to {fmt(c.get('max'))}" if c["type"] == "number" else ", ".join(c.get("top", [])): "Range or values"}, key="dsc")


def _train(ds):
    if not ds:
        st.info("Add a dataset and approve it first.")
        return
    import re
    D = {d["id"]: d for d in ds}
    d = D[st.selectbox("Dataset", list(D), format_func=lambda i: f"{D[i]['name']} v{D[i]['version']}")]
    cols, k = {c["name"]: c for c in d["profile"]["columns"]}, d["id"]
    nums = [c for c in cols if cols[c]["type"] == "number"]
    first = next((c for c in nums if cols[c]["outcome"] == "removal"), next((c for c in nums if cols[c]["outcome"]), nums[0] if nums else None))
    a, b = st.columns(2)
    target = a.selectbox("Predict", nums, index=nums.index(first) if first else None, format_func=name, key="tg" + k)
    g0 = next((c for c in cols if re.search("source|paper|ref|doi|study|batch|experiment", c, re.I)), None)
    o = [None, *[c for c in cols if c != target]]
    group = b.selectbox("Keep together by", o, index=o.index(g0) if g0 in o else 0, format_func=lambda c: c or "No source column", key="gr" + k, help="Paper, material or batch. Prevents leakage.")
    leak = [c for c in cols if c != target and target and cols[target]["outcome"] and cols[c]["outcome"]]
    ok = [c for c in cols if c not in (target, group) and c not in leak]
    feats = st.multiselect("Input features", ok, [c for c in ok if cols[c]["unique"] > 1 and (cols[c]["type"] == "number" or cols[c]["unique"] <= max(10, d["n_rows"] / 3))], format_func=name, key=f"ft{k}{target}{group}")
    if leak:
        st.caption(f"Blocked, because they come from the same result as the target: {', '.join(leak)}.")
    A = {x["id"]: x for x in spec("algorithms")}
    algos = st.multiselect("Models", list(A), ["linear", "random_forest", "xgboost"], format_func=lambda i: A[i]["name"])
    a, b, c = st.columns(3)
    test = a.slider("Held out for testing (%)", 10, 50, 20)
    miss = b.selectbox("Missing inputs", ["impute", "drop"], format_func={"impute": "Fill with training median", "drop": "Leave out the row"}.get)
    scale = c.selectbox("Scaling", ["standard", "minmax", "none"], format_func={"standard": "Standardise", "minmax": "0 to 1", "none": "None"}.get)
    params = {}
    with st.expander("Model settings"):
        for i in algos:
            if A[i]["defaults"]:
                st.markdown(f"**{A[i]['name']}**")
                for col, (p, v) in zip(st.columns(len(A[i]["defaults"])), A[i]["defaults"].items()):
                    lo, hi = A[i]["limits"][p]
                    params.setdefault(i, {})[p] = col.number_input(p.replace("_", " "), float(lo), float(hi), float(v), format="%g", key=f"pa{i}{p}")
    if st.button(f"Train {len(algos)} models", type="primary", disabled=not can_edit() or not algos or not feats):
        with attempt("Training started. The result appears under Models.", rerun=True):
            post("/ml/train", {"dataset_id": d["id"], "target": target, "features": feats, "group_column": group, "test_size": test / 100, "missing": miss, "scaling": scale, "algorithms": [{"id": i, "params": params.get(i, {})} for i in algos]})
            boot.train()


@st.fragment(run_every=3)
def _runs():
    rs = get("/ml/runs")
    if not rs:
        return
    st.markdown("**Training runs**")
    table(rs[:8], {lambda r: r["created_at"][:16].replace("T", " "): "Started (UTC)", lambda r: name(r["config"]["target"]): "Target", lambda r: len(r["config"]["algorithms"]): "Models", "status": "Status", "error": "Problem"}, key="runs-t")
    busy = any(r["status"] in ("queued", "running") for r in rs)
    if st.session_state.get("busy") and not busy:
        st.session_state.busy = False
        st.rerun(scope="app")
    st.session_state.busy = busy


def _models():
    ms = {m["id"]: m for m in get("/ml/models")}
    if not ms:
        st.info("No trained models yet.")
        return
    st.caption("Judge by cross-validated and test error, not by R² alone. Compare only models with the same target and dataset.")
    table(ms.values(), {lambda m: f"{m['name']} v{m['version']}": "Model", lambda m: name(m["target"]): "Target", "dataset": "Dataset", lambda m: f"{fmt(m['metrics']['cv']['rmse_mean'], 3)} ± {fmt(m['metrics']['cv']['rmse_sd'], 2)}": "CV RMSE", lambda m: m["metrics"]["test"]["rmse"]: "Test RMSE", lambda m: m["metrics"]["test"]["mae"]: "Test MAE", lambda m: m["metrics"]["test"]["r2"]: "Test R²", lambda m: m["metrics"]["train"]["rmse"]: "Train RMSE"}, key="mdt", download="models")
    i = st.selectbox("Inspect", list(ms), format_func=lambda k: f"{ms[k]['name']} v{ms[k]['version']} for {name(ms[k]['target'])}")
    m = ms[i]
    M, D = m["metrics"], m["diagnostics"]
    warn(m["warnings"])
    al = D["train_actual"] + D["test_actual"] + D["test_predicted"]
    a, b = st.columns(2)
    with a:
        chart([go.Scatter(x=[min(al), max(al)], y=[min(al), max(al)], mode="lines", showlegend=False, line=dict(color="#1b2523", width=1)), go.Scatter(x=D["train_actual"], y=D["train_predicted"], mode="markers", name="Training", marker=dict(color="#8b9794", symbol="circle-open")), go.Scatter(x=D["test_actual"], y=D["test_predicted"], mode="markers", name="Test", marker=dict(color=COLORS[1], size=9))], "Measured", "Predicted", 360, "avp")
    with b:
        chart([go.Scatter(x=D["test_predicted"], y=[x - y for x, y in zip(D["test_actual"], D["test_predicted"])], mode="markers", name="Test", marker=dict(color=COLORS[1], size=9))], "Predicted", "Measured − predicted", 360, "res")
    a, b = st.columns(2)
    for col, rows, v, l, c, k in ((a, D["shap"], "mean_abs", f"Mean |SHAP|, units of {m['target']}", COLORS[0], "shap"), (b, D["permutation"], "importance", "Rise in test RMSE when shuffled", COLORS[2], "perm")):
        with col:
            chart([go.Bar(x=[r[v] for r in rows][::-1], y=[name(r["feature"]) for r in rows][::-1], orientation="h", marker=dict(color=c))], l, "", 90 + 36 * len(rows), k)
    st.caption("Importance shows what this model relies on. It does not show that a condition causes the change.")
    st.caption(f"Always guessing the training average gives a test RMSE of {fmt(M['baseline_rmse'], 3)}. Training {M['train']['n']} rows, test {M['test']['n']}. Kept together: {m['config']['split_rule']}. Settings: {', '.join(f'{k} {fmt(v)}' for k, v in m['config']['params'].items()) or 'none'}.")
    st.download_button("Predictions as CSV", fetch(f"/ml/models/{i}/export"), "predictions.csv", "text/csv")


def prediction():
    header("Adsorption prediction", "Predictions are hypotheses to test. They are stored apart from experimental data.")
    ms = {m["id"]: m for m in get("/ml/models")}
    if not ms:
        st.info("Train a model in Machine learning studio first.")
        return
    i = st.selectbox("Model", list(ms), format_func=lambda k: f"{ms[k]['name']} v{ms[k]['version']} for {name(ms[k]['target'])}, test RMSE {fmt(ms[k]['metrics']['test']['rmse'], 3)}")
    m, n = ms[i], st.number_input("Scenarios to compare", 1, 6, 1)
    sc, names = [], []
    cols = st.columns(min(n, 3))
    for j in range(n):
        with cols[j % 3], st.container(border=True):
            names.append(st.text_input("Scenario name", f"Scenario {j + 1}", key=f"sn{i}{j}"))
            s = {}
            for f in m["features"]:
                r = m["domain"]["numeric"].get(f)
                if r:
                    s[f] = num(name(f), key=f"s{i}{j}{f}")
                    out = s[f] is not None and not r["min"] <= s[f] <= r["max"]
                    st.caption((":red[Outside the training range,] " if out else "Trained on ") + f"{fmt(r['min'], 3)} to {fmt(r['max'], 3)}")
                else:
                    s[f] = st.selectbox(name(f), [None, *m["domain"]["categorical"][f]], format_func=lambda x: x or "Not given", key=f"s{i}{j}{f}")
            sc.append(s)
    sig = repr((i, sc, names))
    if st.button("Predict", type="primary", disabled=not can_edit()):
        with attempt():
            st.session_state.pred = (sig, post("/ml/predict", {"model_id": i, "scenarios": sc, "names": names}))
    got = st.session_state.get("pred")
    if not got or got[0] != sig:
        return
    r = got[1]
    st.subheader(f"Predicted {name(m['target'])}")
    for p in r["predictions"]:
        with st.container(border=True):
            st.metric(f"▲ {p['name']}", fmt(p["value"]))
            st.write(f"90% interval {fmt(p['lower'])} to {fmt(p['upper'])}" if p["lower"] is not None else "No interval")
            d = p["derived"]
            if d.get("removal_pct") is not None:
                st.caption(f"By mass balance: removal {fmt(d['removal_pct'])}%, Cₑ {fmt(d['ce_mg_l'])} mg/L" + (f", uptake {fmt(d['capacity_mg_g'])} mg/g" if "capacity_mg_g" in d else ""))
            warn(p["warnings"])
            c = p["contributions"][:6][::-1]
            chart([go.Bar(x=[x["effect"] for x in c], y=[name(x["feature"]) for x in c], orientation="h", marker=dict(color=[COLORS[1] if x["effect"] > 0 else COLORS[2] for x in c]))], f"Shift from the average of {fmt(p['base_value'], 3)}", "", 100 + 32 * len(c), "k" + p["name"] + str(r["predictions"].index(p)))
    st.caption(r["interval_note"])
    warn(r["model_warnings"])
    if st.button("Save predictions", type="primary"):
        with attempt():
            post("/ml/predict", {"model_id": i, "scenarios": sc, "names": names, "save": True})
            del st.session_state.pred
            st.session_state.flash = "Saved. Test them under Experimental validation."
            st.rerun()


def validation():
    header("Experimental validation", "A prediction counts as validated only after you measure it in the laboratory and review the comparison.")
    ps, v = get("/ml/predictions"), get("/ml/validations")
    if not ps:
        st.info("Save a prediction first, turn it into an experiment, then compare it with what you measure.")
        return
    st.subheader("Predictions to test")
    r = table(ps, {"name": "Prediction", "value": "Predicted", lambda p: ci([p["lower"], p["upper"]]): "Interval", lambda p: name(p["target"]): "Of", lambda p: "; ".join(f"{name(k)} {fmt(x)}" for k, x in p["inputs"].items() if x is not None): "Conditions", lambda p: (p["experiment"] or {}).get("code", ""): "Experiment"}, key="prt", select=can_edit(), download="predictions")
    if r and r["experiment"]:
        if st.button(f"Compare {r['name']} with the measurements in {r['experiment']['code']}", type="primary"):
            with attempt("Compared. Review it below.", rerun=True):
                post(f"/ml/predictions/{r['id']}/validate")
    elif r:
        x = form("pro" + r["id"], [dict(k="volume_ml", l="Solution volume (mL)", t="num", lo=0, req=1), dict(k="replicates", l="Replicates", t="int", lo=1, hi=20, d=3, req=1)], submit="Create the validation experiment")
        if x:
            with attempt():
                e = post(f"/ml/predictions/{r['id']}/experiment", x)
                st.session_state.flash = f"Created {e['code']}. Record its measurements in the experimental database."
                st.rerun()
    elif can_edit():
        st.caption("Select a prediction to create its experiment, or to compare it with your measurements.")
    if not v["rows"]:
        return
    st.subheader("Predicted and observed")
    for t, s in v["summary"].items():
        st.write(f"**{name(t)}**: {s['n']} experiment(s), MAE {fmt(s['mae'], 3)}, RMSE {fmt(s['rmse'], 3)}, bias {fmt(s['bias'], 3)}")
    w = table(v["rows"], {"experiment": "Experiment", "prediction": "Prediction", "predicted": "Predicted", lambda r: f"{fmt(r['observed'])} (n = {r['n']})": "Observed", "absolute_error": "Error", "percentage_error": "Error (%)", "in_interval": "In interval", lambda r: STATUS[r["status"]]: "Status"}, key="vat", select=can_edit(), download="validation")
    if w:
        x = form("rev" + w["id"], [dict(k="status", l="Your judgement", t="pick", req=1, o={k: s for k, s in STATUS.items() if k != "unreviewed"}), dict(k="note", l="Reason", t="area", req=1)], submit="Save review")
        if x:
            with attempt("Review saved.", rerun=True):
                post(f"/ml/validations/{w['id']}/review", x)
        if w["status"] != "unreviewed" and not w["added_to_dataset_id"] and st.button("Add the observed result to the dataset"):
            with attempt("Added as a new dataset version. An owner must approve it before retraining.", rerun=True):
                post(f"/ml/validations/{w['id']}/add-to-dataset")
    elif can_edit():
        st.caption("Select a row to review it.")
