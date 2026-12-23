from datetime import date

import pandas as pd
import streamlit as st

from .core import MARK, attempt, call, can_edit, day, exp_names, fetch, fmt, form, get, header, numbers, post, project, records, ref, reload_projects, table, warn

KINDS = {"batch": "Batch adsorption", "ph_optimization": "pH optimisation", "dosage_optimization": "Dosage optimisation", "contact_time": "Contact time", "initial_concentration": "Initial concentration", "temperature": "Temperature", "pyrolysis_temperature": "Pyrolysis temperature",
         "single_pollutant": "Single pollutant", "multi_pollutant": "Multiple pollutants", "adsorbent_comparison": "Adsorbent comparison", "regeneration": "Regeneration and reuse", "designed": "Designed experiment", "validation": "Model validation"}


def dashboard():
    p, d = project(), get("/dashboard")
    header(p["title"], p["objective"])
    ex, m = d["experiments"], d["measurements"]
    a, b = st.columns([1.6, 1])
    with a:
        with st.container(border=True):
            st.subheader("Needs attention")
            for x in d["attention"]:
                st.markdown(f"- {x['text']}")
            if not d["attention"]:
                st.write("Nothing is overdue, flagged or waiting for review." if ex else "Start in **Experiment designer**: add a pollutant and an adsorbent, then create an experiment.")
        with st.container(border=True):
            st.subheader("Data held")
            st.markdown(" &nbsp;&nbsp; ".join(f"{MARK[k]} {k.capitalize()} **{m.get(k, 0)}**" for k in MARK))
        with st.container(border=True):
            st.subheader("Latest analyses")
            for x in d["analyses"]:
                st.markdown(f"- **{x['title']}**" + (f", lowest AICc: {x['best']}" if x["best"] else ""))
            if not d["analyses"]:
                st.write("Isotherm, kinetic and statistical results will be listed here.")
    with b:
        with st.container(border=True):
            st.subheader("Progress")
            for k, v in (("Experiments planned", ex.get("planned", 0)), ("Experiments running", ex.get("running", 0)), ("Experiments complete", ex.get("complete", 0)), ("Tasks done", f"{d['tasks']['done']} of {d['tasks']['total']}"), ("Papers", d["counts"]["papers"]), ("Trained models", d["counts"]["models"])):
                st.markdown(f"{k}: **{v}**")
        with st.container(border=True):
            st.subheader("Coming up")
            for c in d["upcoming"]:
                st.markdown(f"- {c['title']}, {day(c['due_date'])}" + (" **(overdue)**" if c["due_date"] < date.today().isoformat() else ""))
            if not d["upcoming"]:
                st.write("No open tasks.")


PROJECT = [dict(k="title", l="Project title", req=1, wide=1), dict(k="code", l="Short code", h="Used in experiment IDs, such as CRB-2026-0001"), dict(k="status", l="Status", t="pick", req=1, o=["active", "planning", "paused", "complete", "archived"]),
           dict(k="objective", l="Research objective", t="area"), dict(k="hypothesis", l="Hypothesis", t="area"), dict(k="background", l="Background", t="area"), dict(k="methodology", l="Methodology", t="area"),
           dict(k="domain", l="Research domain"), dict(k="principal_investigator", l="Principal investigator"), dict(k="start_date", l="Start date", t="date"), dict(k="target_date", l="Target completion", t="date"), dict(k="conclusions", l="Results and conclusions", t="area")]


def projects():
    header("Research projects", "Each project keeps its own experiments, papers, datasets and models.")
    p = project()
    if p:
        table(st.session_state.projects, {"title": "Project", "code": "Code", "status": "Status", "role": "Your role"}, key="projects-t")
    with st.expander("New project", expanded=not p):
        v = form("newp", [f for f in PROJECT if f["k"] != "conclusions"], submit="Create project")
        if v:
            with attempt():
                n = call("POST", "/projects", json=v)
                reload_projects()
                st.session_state.pid = n["id"]
                st.session_state.flash = "Project created."
                st.rerun()
    if not p:
        return
    if can_edit():
        with st.expander(f"Edit {p['title']}"):
            v = form("editp" + p["id"], [f for f in PROJECT if f["k"] != "code"], p, "Save changes")
            if v:
                with attempt():
                    post("", v, "PATCH")
                    reload_projects()
                    st.session_state.flash = "Saved."
                    st.rerun()
    with st.expander("Team"):
        st.caption("Owners manage people and approve datasets. Editors add and change data. Viewers read.")
        ms = get("/members")
        r = table(ms, {"name": "Name", "email": "Email", "role": "Role"}, key="team", select=p["role"] == "owner")
        if p["role"] == "owner":
            if r and st.button(f"Remove {r['name']}"):
                with attempt("Removed.", rerun=True):
                    post(f"/members/{r['id']}", method="DELETE")
            v = form("mem", [dict(k="email", l="Email of a registered user", req=1), dict(k="role", l="Role", t="pick", req=1, o=["viewer", "editor", "owner"])], submit="Add or change role")
            if v:
                with attempt("Team updated.", rerun=True):
                    post("/members", v)


POL = [dict(k="name", l="Name", req=1), dict(k="chemical_form", l="Oxidation state or form"), dict(k="molar_mass_g_mol", l="Molar mass (g/mol)", t="num", lo=0), dict(k="notes", l="Notes", t="area")]
ADS = [dict(k="name", l="Name", req=1), dict(k="category", l="Type", t="pick", blank=1, o=["Raw biomass", "Biochar", "Activated carbon", "Composite", "Modified biochar", "Mineral", "Commercial", "Other"]), dict(k="biomass", l="Biomass"), dict(k="pyrolysis_temp_c", l="Pyrolysis temperature (°C)", t="num", lo=0),
       dict(k="activation", l="Activation or modification"), dict(k="surface_area_m2_g", l="BET surface area (m²/g)", t="num", lo=0), dict(k="pore_volume_cm3_g", l="Pore volume (cm³/g)", t="num", lo=0), dict(k="material_cost_per_kg", l="Material cost per kg", t="num", lo=0), dict(k="preparation_cost_per_kg", l="Preparation cost per kg", t="num", lo=0),
       dict(k="regeneration_efficiency_pct", l="Regeneration efficiency (%)", t="num", lo=0, hi=100), dict(k="sustainability_score", l="Sustainability score, 0 to 10", t="num", lo=0, hi=10, h="Your own judgement"), dict(k="property_source", l="Source of these values"), dict(k="notes", l="Notes", t="area")]
COND = ["pollutant_id", "c0_mg_l", "dosage_g_l", "volume_ml", "ph", "contact_time_min", "temperature_c", "agitation_rpm", "particle_size_um", "pyrolysis_temp_c", "electrolyte", "competing_ions", "cycle"]
EXP = [dict(k="title", l="Title", req=1, wide=1), dict(k="kind", l="Type of study", t="pick", req=1, o=KINDS), dict(k="status", l="Status", t="pick", req=1, o=["planned", "running", "complete", "failed", "archived"]), dict(k="adsorbent_id", l="Adsorbent", t="pick", o=ref("/adsorbents")), dict(k="planned_date", l="Planned date", t="date"), dict(k="objective", l="Objective", t="area"),
       dict(k="pollutant_id", l="Pollutant", t="pick", o=ref("/pollutants"), sec="Conditions"), dict(k="c0_mg_l", l="Initial concentration (mg/L)", t="num", lo=0), dict(k="dosage_g_l", l="Adsorbent dose (g/L)", t="num", lo=0), dict(k="volume_ml", l="Solution volume (mL)", t="num", lo=0), dict(k="ph", l="pH", t="num", lo=0, hi=14),
       dict(k="contact_time_min", l="Contact time (min)", t="num", lo=0), dict(k="temperature_c", l="Temperature (°C)", t="num", lo=0, hi=100), dict(k="agitation_rpm", l="Agitation (rpm)", t="num", lo=0), dict(k="particle_size_um", l="Particle size (µm)"), dict(k="pyrolysis_temp_c", l="Pyrolysis temperature (°C)", t="num", lo=0),
       dict(k="electrolyte", l="Background electrolyte"), dict(k="competing_ions", l="Competing ions"), dict(k="cycle", l="Reuse cycle", t="int", lo=1),
       dict(k="replicates", l="Replicates", t="int", lo=1, hi=50, d=3, req=1, sec="Method"), dict(k="analytical_technique", l="Analytical technique"), dict(k="controls", l="Controls and blanks", t="area"), dict(k="method", l="Procedure", t="area")]


def _pack(v):
    return {k: x for k, x in v.items() if k not in COND} | {"conditions": {k: v[k] for k in COND}}


def experiments():
    header("Experiment designer", "Plan experiments with their conditions, controls and replicates. IDs are assigned automatically.")
    a, b, c, d = st.tabs(["Experiments", "Templates", "Statistical designs", "Pollutants and adsorbents"])
    with a:
        _experiments(False)
    with b:
        _experiments(True)
    with c:
        _designs()
    with d:
        st.subheader("Pollutants")
        records("pollutants", "pollutant", POL, {"name": "Name", "chemical_form": "Form", "molar_mass_g_mol": "Molar mass (g/mol)"}, "Add the pollutant and its chemical form, such as Cr(VI) as K₂Cr₂O₇.")
        st.subheader("Adsorbents")
        records("adsorbents", "adsorbent", ADS, {"name": "Name", "category": "Type", "biomass": "Biomass", "pyrolysis_temp_c": "Pyrolysis (°C)", "surface_area_m2_g": "Surface area (m²/g)"}, "Add each material you test.")
        st.subheader("Batches")
        records("batches", "batch", [dict(k="adsorbent_id", l="Adsorbent", t="pick", req=1, o=ref("/adsorbents")), dict(k="label", l="Batch label", req=1), dict(k="prepared_on", l="Prepared on", t="date"), dict(k="raw_mass_g", l="Dry raw mass (g)", t="num", lo=0), dict(k="product_mass_g", l="Product mass (g)", t="num", lo=0), dict(k="notes", l="Notes", t="area")],
                {"label": "Batch", lambda r: day(r["prepared_on"]): "Prepared", lambda r: r["product_mass_g"] / r["raw_mass_g"] * 100 if r["raw_mass_g"] and r["product_mass_g"] is not None else None: "Yield (%)"}, "Record each preparation, with masses for yield.")
        st.subheader("Samples")
        records("samples", "sample", [dict(k="label", l="Sample label", req=1), dict(k="batch_id", l="Batch", t="pick", o=ref("/batches", lambda r: r["label"])), dict(k="description", l="Description", t="area")], {"label": "Sample", "description": "Description"}, "Label the samples you measure or characterise.")


def _experiments(template):
    t = "tpl" if template else "exp"
    rows, one = get("/experiments", template=template), "template" if template else "experiment"
    r = table(rows, {"code": "ID", "title": "Title", "status": "Status", "n_measurements": "Data", lambda e: e["conditions"].get("ph"): "pH", lambda e: e["conditions"].get("c0_mg_l"): "C₀ (mg/L)", lambda e: e["conditions"].get("dosage_g_l"): "Dose (g/L)"}, key="t-" + t, select=True, download=t) if rows else st.info(f"No {one}s yet.")
    if r and rows:
        st.subheader(f"{r['code']}, version {r['version']}")
        if can_edit():
            v = form(f"{t}-{r['id']}-{r['version']}", EXP, r | r["conditions"], "Save new version")
            if v:
                with attempt("Saved as a new version.", rerun=True):
                    post(f"/experiments/{r['id']}", _pack(v), "PUT")
            x, y, z = st.columns(3)
            if x.button("Use template" if template else "Duplicate", key=f"cp-{r['id']}"):
                with attempt():
                    n = post(f"/experiments/{r['id']}/copy", {})
                    st.session_state.flash = f"Created {n['code']}."
                    st.rerun()
            if not template and y.button("Save as template", key=f"tp-{r['id']}"):
                with attempt("Template saved.", rerun=True):
                    post(f"/experiments/{r['id']}/copy", {"as_template": True})
            with z.popover("Delete"):
                st.write("An experiment with measurements cannot be deleted; archive it instead.")
                if st.button("Delete it", key=f"dx-{r['id']}"):
                    with attempt("Deleted.", rerun=True):
                        post(f"/experiments/{r['id']}", method="DELETE")
        with st.expander("Version history"):
            for h in get(f"/experiments/{r['id']}/history"):
                st.markdown(f"- Version {h['version']} replaced by {h['changed_by_name']}, {h['created_at'][:16].replace('T', ' ')} UTC")
        if r.get("design"):
            with st.expander("Design runs"):
                table(r["design"]["runs"], {"run": "Run", "type": "Point"} | {(lambda x, i=i: x["actual"][i]): f["name"] for i, f in enumerate(r["design"]["factors"])}, key="dr-" + r["id"], download=r["code"] + "-runs")
        st.download_button("Protocol to print", _protocol(r), f"{r['code']}-protocol.html", "text/html", key="pr-" + r["id"])
    elif can_edit():
        with st.expander(f"New {one}", expanded=not rows):
            v = form(f"new-{t}-{len(rows)}", EXP, submit="Create")
            if v:
                with attempt():
                    n = post("/experiments", _pack(v) | {"is_template": template})
                    st.session_state.flash = f"Created {n['code']}."
                    st.rerun()


def _protocol(e):
    from html import escape as h
    c, pol, ads = e["conditions"], ref("/pollutants")(), ref("/adsorbents")()
    mass = c["dosage_g_l"] * c["volume_ml"] / 1000 if c.get("dosage_g_l") and c.get("volume_ml") else None
    rows = [("Adsorbent", ads.get(e["adsorbent_id"])), ("Pollutant", pol.get(c.get("pollutant_id"))), ("Initial concentration (mg/L)", c.get("c0_mg_l")), ("Volume (mL)", c.get("volume_ml")), ("Dose (g/L)", c.get("dosage_g_l")), ("Weigh per flask (g)", mass), ("pH", c.get("ph")), ("Contact time (min)", c.get("contact_time_min")),
            ("Temperature (°C)", c.get("temperature_c")), ("Agitation (rpm)", c.get("agitation_rpm")), ("Particle size (µm)", c.get("particle_size_um")), ("Electrolyte", c.get("electrolyte")), ("Competing ions", c.get("competing_ions")), ("Replicates", e["replicates"]), ("Analysis", e["analytical_technique"])]
    d = e.get("design")
    heads = ["Run"] + ([f["name"] for f in d["factors"]] if d else []) + ["Mass (g)", "Final pH", "Absorbance", "Cₜ (mg/L)", "Notes"]
    runs = [[r["run"], *[fmt(x, 3) for x in r["actual"]]] for r in d["runs"]] if d else [[i + 1] for i in range(e["replicates"])]
    return (f"<!doctype html><meta charset=utf-8><title>{h(e['code'])}</title><style>body{{font:15px/1.5 sans-serif;max-width:800px;margin:2em auto;padding:0 1em}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #bbb;padding:5px 8px;text-align:left;height:1.6em}}</style><h1>{h(e['code'])}: {h(e['title'])}</h1><p>{h(project()['title'])}. Version {e['version']}.</p>"
            + "".join(f"<h2>{t}</h2><p style='white-space:pre-wrap'>{h(x)}</p>" for t, x in (("Objective", e["objective"]),) if x) + "<h2>Conditions</h2><table>" + "".join(f"<tr><th>{h(k)}</th><td>{h(fmt(v))}</td></tr>" for k, v in rows if v not in (None, "")) + "</table>"
            + "".join(f"<h2>{t}</h2><p style='white-space:pre-wrap'>{h(x)}</p>" for t, x in (("Controls and blanks", e["controls"]), ("Procedure", e["method"])) if x) + "<h2>Record sheet</h2><table><tr>" + "".join(f"<th>{h(x)}</th>" for x in heads) + "</tr>" + "".join("<tr>" + "".join(f"<td>{x}</td>" for x in r + [""] * (len(heads) - len(r))) + "</tr>" for r in runs) + "</table><p>Performed by and date: ____________________ &nbsp; Checked by and date: ____________________</p>")


def _designs():
    st.caption("Runs are given in random order to spread out drift. The seed reproduces the same order.")
    k = {"ccd": "Central composite (RSM)", "bbd": "Box–Behnken (RSM)", "factorial": "Two-level factorial", "levels": "General factorial"}
    a, b, c, d = st.columns(4)
    kind = a.selectbox("Design", list(k), format_func=k.get)
    centre = b.number_input("Centre points", 0, 12, 6, disabled=kind == "levels")
    alpha = c.selectbox("Axial distance", ["rotatable", "face"], disabled=kind != "ccd", format_func={"rotatable": "Rotatable", "face": "Face-centred"}.get)
    seed = d.number_input("Seed", 0, 10 ** 6, 1)
    st.caption("Edit the factors. Add a row at the bottom for another factor.")
    lv = kind == "levels"
    f0 = pd.DataFrame({"Factor": ["pH", "Dose", "C0"], "Unit": ["", "g/L", "mg/L"]} | ({"Levels": ["2, 4, 6", "1, 2", "20, 40"]} if lv else {"Low": [3.0, 1.0, 20.0], "High": [7.0, 3.0, 60.0]}))
    f = st.data_editor(f0, num_rows="dynamic", hide_index=True, width="stretch", key=f"fac-{lv}")
    if st.button("Generate runs", type="primary"):
        with attempt():
            f = f[f["Factor"].fillna("").astype(str).str.strip() != ""]
            if not lv and f[["Low", "High"]].isna().any().any():
                raise ValueError("Give every factor a low and a high level.")
            body = [{"name": str(r["Factor"]), "unit": str(r["Unit"] or "") if pd.notna(r["Unit"]) else ""} | ({"levels": numbers(str(r["Levels"] or ""))} if lv else {"low": float(r["Low"]), "high": float(r["High"])}) for r in f.to_dict("records")]
            st.session_state.design = post("/experiments/design/preview", {"kind": kind, "factors": body, "centre": 0 if lv else int(centre), "alpha": alpha, "seed": int(seed)})
    if x := st.session_state.get("design"):
        warn(x["warnings"])
        st.subheader(f"{x['n_runs']} runs")
        table(x["runs"], {"run": "Run", "type": "Point"} | {(lambda r, i=i: r["actual"][i]): g["name"] + (f" ({g['unit']})" if g["unit"] else "") for i, g in enumerate(x["factors"])}, key="runs", download="design-runs")
        if can_edit():
            v = form("sd", [dict(k="title", l="Save as experiment, title", req=1, wide=1)], submit="Save design")
            if v:
                with attempt():
                    n = post("/experiments", {"title": v["title"], "kind": "designed", "design": x})
                    del st.session_state.design
                    st.session_state.flash = f"Saved as {n['code']}. Analyse the responses under Statistics, Response surface."
                    st.rerun()


def calendar():
    header("Research calendar", "Tasks, milestones and planned experiments.")
    items = get("/calendar")
    plans = [{"title": f"{e['code']}: {e['title']}", "due_date": e["planned_date"], "kind": "experiment", "done": e["status"] == "complete"} for e in get("/experiments") if e["planned_date"] and e["status"] != "archived"]
    todo = sorted([i for i in items if not i["done"]], key=lambda i: i["due_date"])
    st.subheader("Open items")
    for i in todo:
        late = " **(overdue)**" if i["due_date"] < date.today().isoformat() else ""
        if st.checkbox(f"{i['title']}, {day(i['due_date'])}{late}", key="c-" + i["id"], disabled=not can_edit()):
            with attempt("Marked as done.", rerun=True):
                post(f"/calendar/{i['id']}", {"done": True}, "PATCH")
    if not todo:
        st.write("Nothing is open.")
    if plans:
        st.subheader("Planned experiments")
        table(sorted(plans, key=lambda i: i["due_date"]), {"title": "Experiment", lambda i: day(i["due_date"]): "Planned", "done": "Complete"}, key="plans")
    st.subheader("All items")
    records("calendar", "item", [dict(k="title", l="Title", req=1, wide=1), dict(k="kind", l="Type", t="pick", req=1, o=["task", "milestone", "meeting", "booking"]), dict(k="due_date", l="Date", t="date", req=1, d=date.today()), dict(k="experiment_id", l="Experiment", t="pick", o=exp_names), dict(k="done", l="Done", t="check"), dict(k="notes", l="Notes", t="area")],
            {"title": "Title", "kind": "Type", lambda i: day(i["due_date"]): "Date", "done": "Done"}, "No tasks yet.")


def inventory():
    header("Chemical inventory", "Track stock, lots and expiry. Follow the safety data sheet for handling and disposal.")
    state = lambda r: "Expired" if r["expires_on"] and r["expires_on"] <= date.today().isoformat() else "Reorder" if r["reorder_level"] is not None and r["quantity"] <= r["reorder_level"] else "In stock"  # noqa: E731
    records("inventory", "chemical", [dict(k="name", l="Name", req=1), dict(k="cas_number", l="CAS number", h="Such as 7778-50-9"), dict(k="quantity", l="Quantity", t="num", lo=0, req=1), dict(k="unit", l="Unit", t="pick", req=1, o=["g", "kg", "mg", "mL", "L", "bottle", "piece"]), dict(k="reorder_level", l="Reorder at or below", t="num", lo=0), dict(k="location", l="Location"),
                                      dict(k="supplier", l="Supplier"), dict(k="grade", l="Grade"), dict(k="lot", l="Lot number"), dict(k="hazards", l="Hazards"), dict(k="opened_on", l="Opened on", t="date"), dict(k="expires_on", l="Expires on", t="date")],
            {"name": "Chemical", "cas_number": "CAS", lambda r: f"{fmt(r['quantity'])} {r['unit']}": "Quantity", state: "State", "location": "Location", lambda r: day(r["expires_on"]): "Expires", "hazards": "Hazards"}, "Add the salts, acids and reagents used in this project.", "chemicals")


VAL = [dict(k="adsorbent", l="Adsorbent"), dict(k="pollutant", l="Pollutant"), dict(k="capacity_mg_g", l="Capacity (mg/g)", t="num", lo=0), dict(k="removal_pct", l="Removal (%)", t="num", lo=0, hi=100), dict(k="ph", l="pH", t="num", lo=0, hi=14), dict(k="dosage_g_l", l="Dose (g/L)", t="num", lo=0), dict(k="c0_mg_l", l="C₀ (mg/L)", t="num", lo=0),
       dict(k="contact_time_min", l="Contact time (min)", t="num", lo=0), dict(k="temperature_c", l="Temperature (°C)", t="num", lo=0, hi=100), dict(k="isotherm_model", l="Isotherm model"), dict(k="page", l="Page", t="int", lo=1)]
META = [dict(k="title", l="Title", req=1, wide=1), dict(k="authors", l="Authors, one per line as Family, Given", t="area"), dict(k="journal", l="Journal"), dict(k="year", l="Year", t="int", lo=1800, hi=2100), dict(k="volume", l="Volume"), dict(k="issue", l="Issue"), dict(k="pages", l="Pages"), dict(k="doi", l="DOI"), dict(k="category", l="Category"),
        dict(k="metadata_checked", l="I have checked these details against the paper", t="check"), dict(k="abstract", l="Abstract", t="area"), dict(k="notes", l="Your notes", t="area")]


def _authors(v):
    a = [x.split(",", 1) for x in v["authors"].splitlines() if x.strip()]
    return v | {"authors": [{"family": x[0].strip(), "given": x[1].strip() if len(x) > 1 else ""} for x in a]}


def literature():
    header("Literature library", "Upload papers, search their full text and collect reported values with the page they came from.")
    ps, vals = get("/papers"), get("/literature-values")
    title = {p["id"]: p["title"] for p in ps}
    wait = [v for v in vals if v["status"] == "candidate"]
    a, b, c, d = st.tabs(["Papers", "Search text", f"Reported values{f' ({len(wait)} to check)' if wait else ''}", "References"])
    with a:
        if can_edit():
            n = st.session_state.setdefault("up", 0)
            fs = st.file_uploader("PDF papers", "pdf", accept_multiple_files=True, key=f"pdf{n}")
            if fs and st.button("Upload", type="primary"):
                msgs, bad = [], []
                for f in fs:
                    try:
                        r = post("/papers/upload", files={"file": (f.name, f.getvalue())})
                        msgs.append(f"{r['title']}: {r['n_pages']} pages, {r['candidates']} possible values. {' '.join(r['warnings'])}")
                    except Exception as e:
                        bad.append(f"{f.name}: {e}")
                st.session_state.up = n + 1
                st.session_state.flash = "\n\n".join(msgs + [f"Not added. {x}" for x in bad])
                st.rerun()
        r = table(ps, {"title": "Paper", lambda p: p["authors"][0]["family"] if p["authors"] else "": "First author", "year": "Year", "journal": "Journal", "metadata_checked": "Checked"}, key="papers", select=True) if ps else st.info("No papers yet. Upload a PDF and its text becomes searchable.")
        if ps and r:
            if r["file_id"]:
                st.download_button("Download PDF", fetch(f"/files/{r['file_id']}/download"), "paper.pdf", "application/pdf")
            if can_edit():
                v = form("p-" + r["id"], META, r | {"authors": "\n".join(", ".join(x for x in (q["family"], q["given"]) if x) for q in r["authors"])}, "Save details")
                if v:
                    with attempt("Saved.", rerun=True):
                        post(f"/papers/{r['id']}", _authors(v), "PATCH")
                with st.popover("Delete paper"):
                    st.write("This also deletes the values taken from it.")
                    if st.button("Delete it"):
                        with attempt("Deleted.", rerun=True):
                            post(f"/papers/{r['id']}", method="DELETE")
        elif can_edit():
            with st.expander("Add a paper without a PDF"):
                v = form(f"np{len(ps)}", META, submit="Add paper")
                if v:
                    with attempt("Added.", rerun=True):
                        post("/papers", _authors(v))
    with b:
        q = st.text_input("Pollutant, adsorbent, model or topic")
        if q.strip():
            s = get("/papers/search", q=q)
            for x in s["passages"]:
                st.markdown(f"**{x['title']}, page {x['page']}**")
                st.markdown(x["passage"].replace("*", r"\*").replace("[[", "**").replace("]]", "**"))
            if s["papers"]:
                st.write("Matching papers: " + "; ".join(p["title"] for p in s["papers"]))
            if not s["passages"] and not s["papers"]:
                st.info("Nothing found. Scanned PDFs need OCR before their text can be searched.")
    with c:
        if wait:
            st.caption("Found by pattern matching, so numbers may belong to another study cited in the sentence. Nothing is used until you confirm it.")
        for v in wait[:20]:
            got = ", ".join(f"{f['l']} {fmt(v[f['k']])}" for f in VAL if f.get("t") == "num" and v[f["k"]] is not None)
            with st.expander(f"Page {v['page']}: {got}"):
                st.caption(title.get(v["paper_id"], ""))
                st.write(v["snippet"])
                if can_edit():
                    x = form("v-" + v["id"], VAL, v, "Confirm value")
                    if x:
                        with attempt("Confirmed.", rerun=True):
                            post(f"/literature-values/{v['id']}", x | {"status": "confirmed"}, "PATCH")
                    if st.button("Discard", key="x-" + v["id"]):
                        with attempt("Discarded.", rerun=True):
                            post(f"/literature-values/{v['id']}", method="DELETE")
        good = [v for v in vals if v["status"] == "confirmed"]
        if good:
            st.subheader("Confirmed values")
            table(good, {lambda v: title.get(v["paper_id"], "")[:60]: "Paper"} | {f["k"]: f["l"] for f in VAL}, key="vals", download="literature-values")
        if ps and can_edit():
            with st.expander("Add a value by hand"):
                x = form(f"nv{len(vals)}", [dict(k="paper_id", l="Paper", t="pick", req=1, wide=1, o=title)] + VAL, submit="Add value")
                if x:
                    with attempt("Added.", rerun=True):
                        post("/literature-values", x)
    with d:
        style = st.selectbox("Style", ["apa", "vancouver", "ieee", "bibtex"], format_func={"apa": "APA", "vancouver": "Vancouver", "ieee": "IEEE", "bibtex": "BibTeX"}.get)
        refs = get("/papers/bibliography", style=style)
        for r in refs:
            st.text(r["text"])
            if r["missing"] or not r["checked"]:
                st.caption((f"Missing: {', '.join(r['missing'])}. " if r["missing"] else "") + ("" if r["checked"] else "Not yet checked against the paper."))
        if refs:
            st.download_button("Download list", "\n\n".join(r["text"] for r in refs), f"bibliography-{style}.{'bib' if style == 'bibtex' else 'txt'}")
