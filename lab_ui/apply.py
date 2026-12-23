import plotly.graph_objects as go
import streamlit as st

from .core import COLORS, MARK, TYPE_COLOR, attempt, base, call, can_edit, chart, ci, exp_names, fetch, figure_downloads, fmt, form, get, header, num, past, post, project, provenance, reload_projects, table, warn

CR = {"removal_pct": ("Removal (%)", 1), "capacity_mg_g": ("Uptake (mg/g)", 1), "equilibrium_min": ("Equilibrium time (min)", 0), "surface_area_m2_g": ("Surface area (m²/g)", 1), "pore_volume_cm3_g": ("Pore volume (cm³/g)", 1), "material_cost_per_kg": ("Material cost per kg", 0), "preparation_cost_per_kg": ("Preparation cost per kg", 0),
      "regeneration_efficiency_pct": ("Regeneration (%)", 1), "last_cycle_removal_pct": ("Removal in last cycle (%)", 1), "sustainability_score": ("Sustainability (0 to 10)", 1)}


def materials():
    header("Material comparison", "Compare adsorbents on performance, structure and cost. Data types are shown side by side and never averaged together.")
    d = get("/materials/comparison")
    rows = [r | {"show": r["name"] + (f", {r['pollutant']}" if r["pollutant"] else "")} for r in d["rows"]]
    if not rows:
        st.info("Record measurements for at least two adsorbents, or confirm values from papers.")
        return
    warn(d["warnings"])
    rng = lambda k: lambda r: ci(r["conditions"].get(k)) if r["conditions"].get(k) else "–"  # noqa: E731
    table(rows, {"show": "Material", lambda r: f"{MARK[r['label']]} {r['label']}": "Type", "n": "n"} | {k: v[0] for k, v in CR.items() if any(r.get(k) is not None for r in rows)} | {rng("ph"): "pH", rng("c0_mg_l"): "C₀ (mg/L)", rng("dosage_g_l"): "Dose (g/L)"}, key="mat", download="materials")
    st.caption(d["note"])
    types = sorted({r["label"] for r in rows})
    a, b = st.columns(2)
    view = a.selectbox("Chart", ["Bars", "Scatter", "Radar", "Heatmap"])
    key = b.selectbox("Compare", list(CR), index=1, format_func=lambda k: CR[k][0], disabled=view in ("Radar", "Heatmap"))
    if view == "Bars":
        chart([go.Bar(x=[r["show"] for r in rows if r["label"] == t and r.get(key) is not None], y=[r[key] for r in rows if r["label"] == t and r.get(key) is not None], name=t.capitalize(), marker=dict(color=TYPE_COLOR[t])) for t in types], "", CR[key][0], key="mb")
    elif view == "Scatter":
        x = st.selectbox("Horizontal axis", list(CR), index=3, format_func=lambda k: CR[k][0])
        chart([go.Scatter(x=[r[x] for r in s], y=[r[key] for r in s], text=[r["show"] for r in s], mode="markers+text", textposition="top center", name=t.capitalize(), marker=dict(color=TYPE_COLOR[t], size=11)) for t in types for s in [[r for r in rows if r["label"] == t and r.get(x) is not None and r.get(key) is not None]]], CR[x][0], CR[key][0], key="ms")
    t = st.selectbox("Data type", types, format_func=str.capitalize) if len(types) > 1 else types[0]
    sub = [r for r in rows if r["label"] == t]
    used = [k for k in CR if any(r.get(k) is not None for r in sub)]

    def sc(r, k):
        v = [q[k] for q in sub if q.get(k) is not None]
        if r.get(k) is None:
            return None
        s = 1 if max(v) == min(v) else (r[k] - min(v)) / (max(v) - min(v))
        return s if CR[k][1] or max(v) == min(v) else 1 - s
    if view == "Radar":
        if len(used) < 3:
            st.info("A radar chart needs three criteria.")
        else:
            chart([go.Scatterpolar(r=[sc(r, k) for k in used + used[:1]], theta=[CR[k][0] for k in used + used[:1]], name=r["show"], line=dict(color=COLORS[i % 6])) for i, r in enumerate(sub[:6])], height=460, key="mr", polar=dict(radialaxis=dict(range=[0, 1])))
            st.caption("Scaled within this set; the outer edge is the best material on that criterion.")
    elif view == "Heatmap":
        chart([go.Heatmap(x=[CR[k][0] for k in used], y=[r["show"] for r in sub], z=[[sc(r, k) for k in used] for r in sub], text=[[fmt(r.get(k), 3) for k in used] for r in sub], texttemplate="%{text}", colorscale=[[0, "#f1f6f5"], [1, "#0b6e69"]], showscale=False)], height=170 + 40 * len(sub), key="mh")
    if len(sub) > 1 and can_edit():
        st.subheader("Weighted ranking")
        st.caption("Set how much each criterion matters. Zero leaves it out.")
        with st.form("rank"):
            cs = st.columns(3)
            w = {k: cs[i % 3].number_input(CR[k][0], 0.0, 100.0, 1.0 if k in ("removal_pct", "capacity_mg_g") else 0.0) for i, k in enumerate(used)}
            if st.form_submit_button(f"Rank {len(sub)} materials", type="primary"):
                with attempt():
                    r = post("/materials/rank", {"items": [{"name": x["show"], "label": x["label"]} | {k: x.get(k) for k in used} for x in sub], "criteria": [{"key": k, "weight": w[k], "higher_is_better": bool(CR[k][1])} for k in used]})
                    table(r["outputs"]["rows"], {"name": "Material", "score": "Score (0 to 1)", lambda x: ", ".join(CR[k][0] for k in x["missing"]): "Missing"}, key="rk")
                    warn(r["warnings"])


def treatment():
    import pandas as pd
    header("Water treatment analysis", "Estimate the adsorbent needed to bring a volume of water to a target concentration. These are laboratory-scale estimates.")
    with st.expander("New estimate", expanded=True):
        a, b = st.columns(2)
        ww = a.selectbox("Wastewater", ["Chromium-containing", "Textile", "Mining", "Electroplating", "Other"])
        mx = b.selectbox("Isotherm measured in", ["synthetic", "real"], format_func={"synthetic": "Synthetic water", "real": "Real wastewater"}.get)
        with a:
            vol = num("Volume to treat (L)", lo=0)
        ions = b.text_input("Competing ions")
        st.caption("For each pollutant, give Langmuir q_m and K_L, or a working capacity q.")
        N = {"name": "Pollutant", "c0_mg_l": "Initial (mg/L)", "target_mg_l": "Target (mg/L)", "q_m": "q_m (mg/g)", "k_l": "K_L (L/mg)", "q_mg_g": "or q (mg/g)"}
        e = st.data_editor(pd.DataFrame({k: pd.Series([None], dtype="object" if k == "name" else "float") for k in N}), num_rows="dynamic", hide_index=True, width="stretch", column_config={k: st.column_config.TextColumn(v) if k == "name" else st.column_config.NumberColumn(v, format="%g", min_value=0) for k, v in N.items()})
        a, b, c = st.columns(3)
        cyc, keep = a.number_input("Uses before replacement", 1, 50, 1), b.number_input("Capacity kept each cycle (%)", 1.0, 100.0, 100.0)
        with c:
            price = num("Adsorbent cost per kg (INR), optional", lo=0)
        title = st.text_input("Title")
        if st.button("Estimate", type="primary", disabled=not can_edit()):
            with attempt():
                sp = [{k: v for k, v in r.items() if pd.notna(v)} for r in e.to_dict("records")]
                sp = [s for s in sp if s]
                if not sp or vol is None or any(not {"name", "c0_mg_l", "target_mg_l"} <= set(s) for s in sp):
                    raise ValueError("Give the volume, and a name, initial and target concentration for every pollutant.")
                st.session_state.trr = post("/analysis/treatment", {"title": title, "wastewater": ww, "matrix": mx, "competing_ions": ions, "volume_l": vol, "species": sp, "unit_cost_per_kg": price, "reuse_cycles": cyc, "capacity_retained_pct": keep})["id"]
    c = past("treatment", "trr")
    if c:
        o = c["outputs"]
        a, b, d = st.columns(3)
        a.metric("Dose needed", f"{fmt(o['dose_g_l'], 3)} g/L")
        b.metric("Adsorbent for this volume", f"{fmt(o['fresh_adsorbent_kg'], 3)} kg")
        d.metric("Cost per m³", f"{c['inputs']['currency']} {fmt(o['cost_per_m3'], 3)}" if "cost_per_m3" in o else "–")
        st.caption(f"Dose set by {o['controlling']}.")
        warn(c["warnings"])
        table(o["rows"], {"name": "Pollutant", "removal_pct": "Removal (%)", "capacity_mg_g": "q used (mg/g)", "dose_g_l": "Dose (g/L)", "removed_g": "Removed (g)"}, key="trt", download="treatment")
        provenance(c)


IT = {"biomass": "Biomass collection", "drying": "Drying", "grinding": "Grinding", "pyrolysis": "Pyrolysis, except energy", "activation": "Chemical activation", "labour": "Labour", "other": "Other"}


def cost():
    header("Cost and sustainability", "All prices and energy figures come from you. The app supplies no default values.")
    N = lambda k, l, **x: dict(k=k, l=l, t="num", lo=0) | x  # noqa: E731
    F = [dict(k="adsorbent", l="Adsorbent", req=1, sec="Preparation, per batch"), dict(k="currency", l="Currency", req=1, d="INR")] + [N(k, l) for k, l in IT.items()] + [N("energy_kwh", "Energy used (kWh)", req=1), N("energy_price", "Energy price per kWh", req=1), N("product_kg", "Adsorbent produced (kg)", req=1),
         N("dose_g_l", "Dose (g/L)", req=1, sec="Use"), N("removed_mg_l", "Pollutant removed (mg/L)", req=1), dict(k="cycles", l="Number of uses", t="int", lo=1, d=1, req=1), N("retained_pct", "Capacity kept each cycle (%)", hi=100, d=100, req=1), N("regeneration_per_kg_cycle", "Regeneration cost per kg per cycle", d=0, req=1), N("disposal_per_kg", "Disposal cost per kg", d=0, req=1), N("swing_pct", "Sensitivity range (±%)", d=20, hi=90, req=1),
         N("waste_used_kg", "Waste biomass used (kg)", sec="Sustainability, if known"), N("waste_disposal_avoided_per_kg", "Disposal cost avoided per kg of waste"), N("grid_emission_kg_per_kwh", "Grid emission factor (kg CO₂/kWh)"), dict(k="price_source", l="Where the prices and energy figures come from", req=1, wide=1)]
    old = get("/calculations", kind="cost")
    if can_edit():
        with st.expander("New estimate", expanded=not old):
            v = form("cost", F, submit="Calculate cost", cols=3)
            if v:
                with attempt():
                    st.session_state.cor = post("/analysis/cost", {k: x for k, x in v.items() if k not in IT} | {"batch_costs": {k: v[k] for k in IT}})["id"]
                    st.rerun()
    c = past("cost", "cor")
    if not c:
        return
    o, u = c["outputs"], c["inputs"]["currency"]
    for col, (l, k) in zip(st.columns(4), (("Preparation, per kg", "preparation_per_kg"), ("Per litre treated", "per_litre"), ("Per m³ treated", "per_m3"), ("Per gram removed", "per_gram_removed"))):
        col.metric(l, f"{u} {fmt(o[k], 3)}")
    a, b = st.columns(2)
    bd, s = [(IT.get(k, "Energy"), v) for k, v in o["breakdown"].items() if v][::-1], o["sensitivity"][:8][::-1]
    with a:
        chart([go.Bar(x=[v for _, v in bd], y=[k for k, _ in bd], orientation="h", marker=dict(color=COLORS[0]))], f"Cost per batch ({u})", "", 340, "cb")
    with b:
        chart([go.Bar(x=[r["range"] for r in s], y=[r["input"] for r in s], base=[min(r["low"], r["high"]) for r in s], orientation="h", marker=dict(color=COLORS[1]))], f"{u} per g removed, inputs ±{fmt(o['swing_pct'])}%", "", 340, "cs")
    for k, v in o["sustainability"].items():
        st.write(f"{k.replace('_', ' ').replace('co2', 'CO₂').capitalize()}: {fmt(v, 3)}")
    figure_downloads(c)
    warn(c["warnings"])
    if len(old) > 1:
        st.subheader("Compare estimates")
        table(old, {"title": "Estimate", lambda r: r["outputs"]["preparation_per_kg"]: "Per kg", lambda r: r["outputs"]["per_m3"]: "Per m³", lambda r: r["outputs"]["per_gram_removed"]: "Per g removed", lambda r: r["inputs"]["currency"]: "Currency", lambda r: r["inputs"]["price_source"]: "Price source"}, key="cc", download="costs")
    provenance(c)


def assistant():
    header("Research assistant", "Answers come from this project's data and uploaded papers, with sources. Nothing it writes becomes research data.")
    d = get("/assistant")
    if not d["configured"]:
        st.info("No language model is connected, so the assistant quotes matching records and passages without interpreting them. Add ANTHROPIC_API_KEY to the app's secrets for written answers.")
    if can_edit():
        v = form("ask", [dict(k="question", l="Your question", t="area", req=1)], submit="Ask")
        if v:
            with attempt(), st.spinner("Looking through your data and papers…"):
                post("/assistant", v)
                st.rerun()
    for m in d["messages"]:
        with st.container(border=True):
            st.markdown(f"**{m['question']}**")
            st.caption(f"AI-generated, {m['model']}" if m["mode"] == "model" else "Quoted sources only")
            st.write(m["answer"])
            warn(m["warnings"])
            if m["sources"]:
                with st.expander(f"Sources ({len(m['sources'])})"):
                    for s in m["sources"]:
                        st.markdown(f"**[{s['n']}] {s['title']}** ({s['kind']})")
                        st.text(s["text"])


def reports():
    header("Reports and thesis", "Drafts are assembled from stored records. Each number is traceable to its source, and passages in square brackets are for you to write.")
    d = get("/reports")
    if can_edit():
        with st.expander("New draft", expanded=not d["reports"]):
            k = st.selectbox("Type", list(d["kinds"]), index=list(d["kinds"]).index("results"), format_func=d["kinds"].get)
            t = st.text_input("Title")
            E = exp_names()
            ids = st.multiselect("Experiments", list(E), format_func=E.get, placeholder="The whole project")
            if st.button("Create draft", type="primary", disabled=not t.strip()):
                with attempt():
                    st.session_state["rep"] = post("/reports", {"kind": k, "title": t, "experiment_ids": ids})["id"]
                    st.rerun()
    R = {r["id"]: r for r in d["reports"]}
    if not R:
        return
    if st.session_state.get("rep") not in R:
        st.session_state.pop("rep", None)
    i = st.selectbox("Draft", list(R), format_func=lambda x: f"{R[x]['title']} ({d['kinds'][R[x]['kind']]})", key="rep")
    r = R[i]
    st.markdown("**Export the saved version**")
    for col, (f, n) in zip(st.columns(4), (("docx", "Word"), ("pdf", "PDF"), ("pptx", "PowerPoint"), ("xlsx", "Excel tables"))):
        col.download_button(n, fetch(f"/reports/{i}/export", format=f), f"report.{f}", key=f"rx{f}{i}", width="stretch")
    todo = sum("[" in s["body"] and any(w in s["body"] for w in ("[Write", "[Add", "[State", "[No ")) for s in r["sections"])
    if todo:
        st.warning(f"{todo} section(s) have text in square brackets that still needs you.")
    with st.form("rf" + i + r["updated_at"]):
        t = st.text_input("Title", r["title"])
        S = []
        for j, s in enumerate(r["sections"]):
            st.divider()
            h = st.text_input(f"Section {j + 1}", s["heading"], key=f"h{i}{j}")
            b = st.text_area("Text", s["body"], height=min(400, 110 + len(s["body"]) // 3), key=f"b{i}{j}", label_visibility="collapsed")
            for q, x in enumerate(s["tables"]):
                st.caption(x["title"])
                table([dict(enumerate(y)) for y in x["rows"]], {(lambda y, n=n: y.get(n)): c for n, c in enumerate(x["columns"])}, key=f"tb{i}{j}{q}")
            for x in s["figures"]:
                try:
                    st.image(call("GET", f"{base()}/calculations/{x['calculation_id']}/figure" if x.get("calculation_id") else f"{base()}/ml/models/{x['model_id']}/export", raw=True, params={"format": "png"}), caption=x["title"], width=520)
                except Exception:
                    st.caption(f"{x['title']}: no figure for this result.")
            if not st.checkbox("Leave this section out", key=f"o{i}{j}"):
                S.append(s | {"heading": h, "body": b})
        if st.form_submit_button("Save draft", type="primary", disabled=not can_edit()):
            with attempt("Draft saved.", rerun=True):
                post(f"/reports/{i}", {"title": t, "sections": S}, "PUT")
    if r["sources"]:
        with st.expander("Data sources"):
            for n, s in enumerate(r["sources"], 1):
                st.markdown(f"[S{n}] {s['description']} ({s['kind']})")
    if can_edit():
        with st.popover("Delete draft"):
            if st.button("Delete it"):
                with attempt("Deleted.", rerun=True):
                    post(f"/reports/{i}", method="DELETE")


def settings():
    header("Settings")
    u, p = st.session_state.user, project()
    names = ["Profile"] + (["Files", "Audit log"] if p else []) + (["Users"] if u["is_admin"] else []) + (["Delete project"] if p and p["role"] == "owner" else [])
    T = dict(zip(names, st.tabs(names)))
    with T["Profile"]:
        st.caption(u["email"])
        v = form("me", [dict(k="name", l="Name", req=1, wide=1)], u)
        if v:
            with attempt("Saved.", rerun=True):
                st.session_state.user = call("PATCH", "/auth/me", json=v)
        with st.form("pw"):
            a, b = st.text_input("Current password", type="password", autocomplete="current-password"), st.text_input("New password, at least 10 characters", type="password", autocomplete="new-password")
            if st.form_submit_button("Change password"):
                with attempt("Password changed.", rerun=True):
                    call("POST", "/auth/password", json={"current": a, "new": b})
    if p:
        with T["Files"]:
            fs = get("/files")
            r = table(fs, {"filename": "File", "purpose": "Used for", lambda f: f["size_bytes"] / 1024: "Size (KB)", lambda f: f["sha256"][:12]: "SHA-256"}, key="fl", select=True) if fs else st.info("No files yet.")
            if fs and r:
                st.download_button(f"Download {r['filename']}", fetch(f"/files/{r['id']}/download"), r["filename"])
        with T["Audit log"]:
            table(get("/audit", limit=500), {lambda r: r["at"][:16].replace("T", " "): "When (UTC)", "user": "Who", "action": "Action", "entity": "Record", lambda r: str(r["detail"] or ""): "Detail"}, key="au", download="audit-log")
    if "Users" in T:
        with T["Users"]:
            st.caption("Administrators manage accounts. They cannot open projects they are not a member of.")
            r = table(call("GET", "/admin/users"), {"name": "Name", "email": "Email", "is_active": "Active", "is_admin": "Administrator"}, key="us", select=True)
            if r and r["id"] != u["id"]:
                a, b = st.columns(2)
                for col, k, l in ((a, "is_active", ("Disable account", "Enable account")), (b, "is_admin", ("Remove administrator", "Make administrator"))):
                    if col.button(l[0] if r[k] else l[1]):
                        with attempt("Changed.", rerun=True):
                            call("PATCH", f"/admin/users/{r['id']}", json={k: not r[k]})
    if "Delete project" in T:
        with T["Delete project"]:
            st.write("A project that holds raw measurements cannot be deleted. Set its status to archived instead.")
            v = form("delp", [dict(k="title", l="Type the project title to confirm", req=1, wide=1)], submit="Delete project permanently")
            if v:
                with attempt():
                    post("/delete", v)
                    reload_projects()
                    st.session_state.pop("pid", None)
                    st.session_state.flash = "Project deleted."
                    st.rerun()
