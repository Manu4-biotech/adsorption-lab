from datetime import date

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from .core import COLORS, DASH, MARK, TYPES, attempt, base, call, can_edit, chart, day, exp_names, fetch, fmt, form, get, header, numbers, post, ref, table, warn

CONC = ["mg/L", "µg/L", "g/L", "ppm", "mmol/L", "mol/L"]
COLS = {"c0": ("C₀", CONC), "ct": ("Cₜ or Cₑ", CONC), "volume": ("Volume", ["mL", "L", "µL"]), "mass": ("Mass", ["g", "mg"]), "time": ("Time", ["min", "h", "s"]), "ph": ("pH", None), "temperature": ("Temperature", ["°C", "K"]), "replicate": ("Replicate", None)}
FIELD = {"c0_mg_l": "Initial concentration", "ct_mg_l": "Final concentration (required)", "volume_l": "Solution volume", "mass_g": "Adsorbent mass", "time_min": "Time", "ph": "pH", "temperature_c": "Temperature", "replicate": "Replicate"}
FLAG = {"missing_ct": "no final concentration", "missing_c0": "no initial concentration", "negative_ct": "negative concentration", "ct_above_c0": "final above initial", "possible_duplicate": "possible duplicate", "missing_mass": "no mass", "missing_volume": "no volume", "ph_out_of_range": "pH out of range"}
flag = lambda f: FLAG.get(f, f.replace("_", " "))  # noqa: E731


def data():
    header("Experimental database", "Raw measurements are never overwritten. A correction adds a new version and keeps the original.")
    tabs = st.tabs(["Measurements", "Enter data", "Import a file"] if can_edit() else ["Measurements"])
    names = exp_names()
    with tabs[0]:
        rows = get("/measurements")["rows"]
        if not rows:
            st.info("No measurements yet. Enter them or import a file.")
        else:
            a, b = st.columns(2)
            e = a.selectbox("Experiment", [None, *names], format_func=lambda i: names.get(i, "All experiments"))
            t = b.selectbox("Data type", [None, *TYPES], format_func=lambda x: f"{MARK[x]} {x.capitalize()}" if x else "All types")
            rows = [r for r in rows if (not e or r["experiment_id"] == e) and (not t or r["label"] == t)]
            r = table(rows, {"experiment": "Experiment", lambda r: f"{MARK[r['label']]} {r['label']}": "Type", "c0_mg_l": "C₀ (mg/L)", "ct_mg_l": "Cₜ (mg/L)", "time_min": "t (min)", "ph": "pH", "dosage_g_l": "Dose (g/L)", "removal_pct": "Removal (%)", "q_mg_g": "q (mg/g)", "is_equilibrium": "Equilibrium",
                              lambda r: ", ".join(flag(f) for f in r["flags"] if not f.endswith("_from_plan")): "Flags"}, key="meas", select=True)
            c, d = st.columns(2)
            for col, f, m in ((c, "csv", "text/csv"), (d, "xlsx", "application/octet-stream")):
                col.download_button(f"Export all as {'CSV' if f == 'csv' else 'Excel'}", fetch("/measurements/export", format=f), f"measurements.{f}", m, key="ex" + f)
            if r:
                _detail(r)
            else:
                st.caption("Select a row to see its source and history, or to correct it.")
    if len(tabs) == 1:
        return
    if not names:
        for t in tabs[1:]:
            t.info("Create an experiment first, so every measurement has a source.")
        return
    with tabs[1]:
        _enter(names)
    with tabs[2]:
        _import(names)


def _detail(r):
    h = get(f"/measurements/{r['id']}/history")
    st.subheader(f"Measurement in {r['experiment']}")
    st.write(f"Row {h['file']['row']} of {h['file']['filename']}" if h["file"] else "Entered by hand")
    for i, v in enumerate(h["versions"]):
        st.markdown(f"- **{'Earlier' if i else 'Current'} version**, {v['created_at'][:16].replace('T', ' ')} UTC: C₀ {fmt(v['c0_mg_l'])}, Cₜ {fmt(v['ct_mg_l'])} mg/L" + (f". Reason: {v['correction_reason']}" if v["correction_reason"] else ""))
    if not can_edit():
        return
    with st.expander("Correct the values"):
        v = form("cor" + r["id"], [dict(k="c0", l="C₀ (mg/L)", t="num"), dict(k="ct", l="Cₜ (mg/L)", t="num"), dict(k="volume", l="Volume (mL)", t="num"), dict(k="mass", l="Mass (g)", t="num"), dict(k="time", l="Time (min)", t="num"), dict(k="ph", l="pH", t="num", lo=0, hi=14), dict(k="temperature", l="Temperature (°C)", t="num"), dict(k="is_equilibrium", l="At equilibrium", t="check"), dict(k="reason", l="Reason", req=1, wide=1)],
                 {"c0": r["c0_mg_l"], "ct": r["ct_mg_l"], "volume": round(r["volume_l"] * 1000, 9) if r["volume_l"] else None, "mass": r["mass_g"], "time": r["time_min"], "ph": r["ph"], "temperature": r["temperature_c"], "is_equilibrium": r["is_equilibrium"]}, "Save correction")
        if v:
            with attempt("Corrected. The original is kept.", rerun=True):
                post(f"/measurements/{r['id']}/correct", v)
    with st.expander("Exclude from analysis"):
        v = form("exc" + r["id"], [dict(k="reason", l="Laboratory reason", req=1, wide=1)], submit="Exclude")
        if v:
            with attempt("Excluded. It stays in the record.", rerun=True):
                post(f"/measurements/{r['id']}/correct", v | {"exclude": True})


def _enter(names):
    a, b = st.columns([2, 1])
    e = a.selectbox("Experiment", list(names), format_func=names.get, key="en-e")
    with b:
        t = st.selectbox("Data type", TYPES, key="en-t2", format_func=lambda x: f"{MARK[x]} {x.capitalize()}")
    with st.expander("Units"):
        cs = st.columns(3)
        units = {k: cs[i % 3].selectbox(n, u, key="u-" + k) for i, (k, (n, u)) in enumerate((k, v) for k, v in COLS.items() if v[1])}
    st.caption("Leave a cell blank if it was not measured. You can paste cells from a spreadsheet.")
    n = st.session_state.setdefault("en-n", 0)
    heads = {k: v[0] + (f" ({units[k]})" if k in units else "") for k, v in COLS.items()}
    d = st.data_editor(pd.DataFrame({k: pd.Series([None] * 4, dtype="float") for k in COLS}), num_rows="dynamic", hide_index=True, width="stretch", key=f"ed{n}", column_config={k: st.column_config.NumberColumn(h, format="%g") for k, h in heads.items()})
    eq = st.checkbox("These points are at equilibrium", help="Needed for isotherms and distribution coefficients")
    fill = st.checkbox("Fill blanks from the experiment plan", True, help="Filled values are marked, so you can tell them from measured ones")
    if st.button("Save measurements", type="primary"):
        rows = [{k: (int(v) if k == "replicate" else float(v)) for k, v in r.items() if pd.notna(v)} for r in d.to_dict("records")]
        rows = [r | {k + "_unit": u for k, u in units.items()} | {"is_equilibrium": eq} for r in rows if r]
        if not rows:
            st.error("Enter at least one row.")
            return
        with attempt():
            x = post("/measurements", {"experiment_id": e, "label": t, "fill_from_plan": fill, "rows": rows})
            st.session_state["en-n"] = n + 1
            st.session_state.flash = f"Saved {x['created']} measurements." + (f" {x['possible_duplicates']} look like duplicates." if x["possible_duplicates"] else "")
            st.rerun()


def _import(names):
    st.caption("Your original file is kept unchanged and linked to every imported row.")
    f = st.file_uploader("CSV or Excel file", ["csv", "xlsx", "txt"], key=f"imp{st.session_state.setdefault('im-n', 0)}")
    if not f:
        st.session_state.pop("im", None)
        return
    if st.session_state.get("im", {}).get("fid") != f.file_id:
        with attempt():
            st.session_state.im = {"fid": f.file_id, "p": post("/imports/preview", files={"file": (f.name, f.getvalue())})}
    if "im" not in st.session_state:
        return
    p = st.session_state.im["p"]
    sheet = st.selectbox("Sheet", p["sheets"]) if len(p["sheets"]) > 1 else None
    if sheet and sheet != p["sheets"][0]:
        p = p | get(f"/imports/{p['file_id']}/sheet", name=sheet)
    st.dataframe(pd.DataFrame(p["rows"], columns=p["columns"]).head(8), hide_index=True, width="stretch")
    st.markdown("**Match columns**")
    m, k = {}, f"{f.file_id}{sheet}"
    for fld, us in p["fields"].items():
        g = p["guess"].get(fld, {})
        a, b = st.columns([3, 1])
        o = [None, *p["columns"]]
        c = a.selectbox(FIELD[fld], o, index=o.index(g.get("column")) if g.get("column") in o else 0, format_func=lambda x: x or "Not in file", key=k + fld)
        u = b.selectbox("Unit", us, index=us.index(g["unit"]) if g.get("unit") in us else 0, key=k + fld + "u", disabled=us == [""] or not c)
        if c:
            m[fld] = {"column": c, "unit": u or ""}
    e = st.selectbox("Experiment", list(names), format_func=names.get, key="im-e")
    t = st.selectbox("Data type", TYPES, key="im-t", format_func=lambda x: f"{MARK[x]} {x.capitalize()}")
    eq, fill = st.checkbox("These points are at equilibrium", key="im-q"), st.checkbox("Fill blanks from the experiment plan", True, key="im-f")
    skip = st.checkbox("Skip rows that repeat an existing measurement", True, help="Turn off if identical readings are genuine replicates")
    if "ct_mg_l" not in m:
        st.info("Choose the column that holds the measured concentration.")
        return
    body = {"file_id": p["file_id"], "sheet": sheet, "experiment_id": e, "label": t, "mapping": m, "is_equilibrium": eq, "fill_from_plan": fill, "skip_duplicates": skip}
    with attempt():
        c = post("/imports", body | {"dry_run": True})
        st.info(f"{c['accepted']} of {c['rows_in_file']} rows are ready to import.")
        warn([f"Row {r['row']} will not be imported: {r['reason']}." for r in c["rejected"][:10]] + ([f"Duplicate rows: {', '.join(map(str, c['duplicate_rows'][:20]))}."] if c["duplicate_rows"] else []) + [f"Row {r['row']}: {', '.join(flag(x) for x in r['flags'])}." for r in c["flagged"][:10]])
        if c["accepted"] and st.button(f"Import {c['accepted']} rows", type="primary"):
            post("/imports", body | {"dry_run": False})
            st.session_state["im-n"] += 1
            st.session_state.flash = f"Imported {c['accepted']} rows."
            st.rerun()


CATS = ["activity", "method change", "observation", "unexpected finding", "failure", "instrument issue", "supervisor feedback", "progress"]


def _attach(key):
    """Upload a file and return its record ID."""
    f = st.file_uploader("Attach a file or image", key=key)
    if f:
        ids = st.session_state.setdefault("att", {})
        if f.file_id not in ids:
            with attempt():
                ids[f.file_id] = post("/files", files={"file": (f.name, f.getvalue())})["id"]
        return ids.get(f.file_id)


def notebook():
    header("Lab notebook", "Entries are dated, signed with your name and never deleted. Revisions keep the earlier text and your reason.")
    es, names = get("/notebook"), exp_names()
    F = [dict(k="entry_date", l="Date", t="date", req=1, d=date.today()), dict(k="category", l="Category", t="pick", req=1, o=CATS), dict(k="title", l="Title", req=1, wide=1), dict(k="body", l="Entry", t="area"), dict(k="experiment_id", l="Experiment", t="pick", o=names)]
    if can_edit():
        with st.expander("New entry", expanded=not es):
            fid = _attach(f"nf{len(es)}")
            v = form(f"nb{len(es)}", F, submit="Add entry")
            if v:
                with attempt("Entry added.", rerun=True):
                    post("/notebook", v | {"file_id": fid})
    a, b = st.columns([2, 1])
    q, cat = a.text_input("Search entries").lower(), b.selectbox("Category", [None, *CATS], format_func=lambda c: c or "All categories")
    for e in es:
        if (cat and e["category"] != cat) or q not in (e["title"] + e["body"]).lower():
            continue
        with st.container(border=True):
            st.markdown(f"**{e['title']}**")
            st.caption(f"{day(e['entry_date'])}, {e['author']}, {e['category']}" + (f", {names.get(e['experiment_id'], '').split(' ')[0]}" if e["experiment_id"] else "") + (f", version {e['version']}" if e["version"] > 1 else ""))
            st.text(e["body"])
            if e["file_id"]:
                st.download_button("Attached file", fetch(f"/files/{e['file_id']}/download"), "attachment", key="nf-" + e["id"])
            if e["version"] > 1:
                with st.expander("Earlier versions"):
                    for h in get(f"/notebook/{e['id']}/history"):
                        st.text(h["snapshot"]["body"])
                        st.caption(f"Replaced by {h['changed_by_name']}. Reason: {h['reason']}")
            if can_edit():
                with st.expander("Revise"):
                    v = form(f"rv{e['id']}{e['version']}", F + [dict(k="reason", l="Reason for the revision", req=1, wide=1)], e, "Save revision")
                    if v:
                        with attempt("Revised.", rerun=True):
                            post(f"/notebook/{e['id']}", v | {"file_id": e["file_id"]}, "PUT")


TECH = ["SEM", "EDX", "FTIR", "BET surface area", "Pore volume", "Pore size distribution", "CHNS", "XRD", "Zeta potential", "Point of zero charge", "TGA", "DSC"]
AXIS = {"FTIR": ("Wavenumber (cm⁻¹)", "Transmittance or absorbance"), "XRD": ("2θ (°)", "Intensity"), "TGA": ("Temperature (°C)", "Mass (%)"), "DSC": ("Temperature (°C)", "Heat flow"), "EDX": ("Energy (keV)", "Counts"), "Zeta potential": ("pH", "Zeta potential (mV)"), "Point of zero charge": ("Initial pH", "ΔpH")}


def characterization():
    header("Adsorbent characterization", "Keep instrument data with its sample, stage and conditions. The app does not infer functional groups or pore sizes from images.")
    ads, rows, files = ref("/adsorbents")(), get("/characterizations"), {f["id"]: f for f in get("/files")}
    F = [dict(k="adsorbent_id", l="Adsorbent", t="pick", req=1, o=ads), dict(k="sample_id", l="Sample", t="pick", o=ref("/samples", lambda r: r["label"])), dict(k="technique", l="Technique", t="pick", req=1, o=TECH), dict(k="stage", l="Stage", t="pick", req=1, o={"before": "Before adsorption", "after": "After adsorption"}), dict(k="quantity", l="Quantity measured"), dict(k="value", l="Value", t="num"),
         dict(k="unit", l="Unit"), dict(k="measured_on", l="Measured on", t="date"), dict(k="instrument", l="Instrument"), dict(k="magnification", l="Magnification"), dict(k="measurement_conditions", l="Measurement conditions", t="area"), dict(k="interpretation", l="Your interpretation", t="area"), dict(k="interpretation_basis", l="Evidence for it", wide=1)]
    nm = lambda r: ads.get(r["adsorbent_id"], "")  # noqa: E731
    a, b, c, d = st.tabs(["Records", "Before and after", "Overlay spectra", "Images"])
    with a:
        if not ads:
            st.info("Add an adsorbent in Experiment designer first.")
            return
        r = table(rows, {nm: "Adsorbent", "technique": "Technique", "stage": "Stage", "quantity": "Quantity", "value": "Value", "unit": "Unit", "instrument": "Instrument"}, key="cha", select=can_edit(), download="characterization") if rows else st.info("No records yet.")
        if can_edit():
            old = r if rows and r else None
            st.subheader("Edit record" if old else "Add record")
            fid = _attach("cf" + (old["id"] if old else str(len(rows))))
            v = form("ch" + (old["id"] if old else str(len(rows))), F, old, "Save")
            if v:
                with attempt("Saved.", rerun=True):
                    v |= {"file_id": fid or (old or {}).get("file_id")}
                    post("/characterizations" + (f"/{old['id']}" if old else ""), v, "PATCH" if old else "POST")
            if old and st.button("Delete record"):
                with attempt("Deleted.", rerun=True):
                    post(f"/characterizations/{old['id']}", method="DELETE")
    with b:
        g = {}
        for r in rows:
            if r["value"] is not None:
                g.setdefault((nm(r), r["technique"], r["quantity"], r["unit"]), {}).setdefault(r["stage"], r["value"])
        x = [{"a": k[0], "t": k[1], "q": k[2], "u": k[3], **v, "c": (v["after"] - v["before"]) / abs(v["before"]) * 100 if v["before"] else None} for k, v in g.items() if len(v) == 2]
        table(x, {"a": "Adsorbent", "t": "Technique", "q": "Quantity", "before": "Before", "after": "After", "u": "Unit", "c": "Change (%)"}, key="ba", download="before-after") if x else st.info("Record the same quantity, with the same unit, before and after adsorption.")
    with c:
        t = st.selectbox("Technique", TECH, index=2, key="sp")
        o = {r["id"]: r for r in rows if r["technique"] == t and files.get(r["file_id"], {}).get("media_type", "").startswith("text/")}
        pick = st.multiselect("Spectra", list(o), format_func=lambda i: f"{nm(o[i])}, {o[i]['stage']} ({files[o[i]['file_id']]['filename']})")
        tr = []
        for i, k in enumerate(pick):
            pts = []
            for l in call("GET", f"{base()}/files/{o[k]['file_id']}/download", raw=True).decode("utf-8", "replace").splitlines():
                try:
                    n = numbers(l)
                    pts += [n[:2]] if len(n) > 1 else []
                except ValueError:
                    pass
            if len(pts) < 5:
                st.warning(f"{files[o[k]['file_id']]['filename']} has no two-column numeric data.")
                continue
            tr.append(go.Scatter(x=[p[0] for p in pts], y=[p[1] for p in pts], name=f"{nm(o[k])}, {o[k]['stage']}", line=dict(color=COLORS[i % 6], dash=DASH[i % 6], width=1.5)))
        if tr:
            chart(tr, *AXIS.get(t, ("", "")), key="spec", xaxis=dict(autorange="reversed") if t == "FTIR" else {})
        elif not o:
            st.info(f"No {t} record has a CSV or text file attached.")
    with d:
        im = [r for r in rows if files.get(r["file_id"], {}).get("media_type") in ("image/png", "image/jpeg")]
        cs = st.columns(3)
        for i, r in enumerate(im):
            cs[i % 3].image(call("GET", f"{base()}/files/{r['file_id']}/download", raw=True), caption=f"{nm(r)}, {r['technique']}, {r['stage']} adsorption. {r['magnification']}")
        if not im:
            st.info("Attach a PNG or JPEG to a record to see it here.")
