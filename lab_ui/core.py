"""Shared pieces: API client, sign-in, forms, tables, charts."""
import math
from contextlib import contextmanager
from datetime import date, datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

COLORS = ["#0b6e69", "#b34d14", "#4b5fa8", "#8a6d1f", "#8d3b72", "#4f6b3a"]
DASH = ["solid", "dash", "dashdot", "dot", "longdash", "longdashdot"]
TYPES = ["experimental", "literature", "simulated"]
TYPE_COLOR = {"experimental": "#0b6e69", "literature": "#4b5fa8", "simulated": "#6b7573", "prediction": "#b34d14"}
MARK = {"experimental": "●", "literature": "■", "simulated": "○", "prediction": "▲"}
NAMES = {"removal_pct": "Removal (%)", "q_mg_g": "Uptake q (mg/g)", "ct_mg_l": "Final concentration (mg/L)", "c0_mg_l": "Initial concentration (mg/L)", "dosage_g_l": "Dose (g/L)", "ph": "pH", "time_min": "Time (min)",
         "temperature_c": "Temperature (°C)", "pyrolysis_temp_c": "Pyrolysis temperature (°C)", "surface_area_m2_g": "Surface area (m²/g)", "pore_volume_cm3_g": "Pore volume (cm³/g)", "cycle": "Reuse cycle", "const": "Intercept"}


def name(k: str) -> str:
    return NAMES.get(k, k.replace("_", " ")[:1].upper() + k.replace("_", " ")[1:])


# ---- API client ------------------------------------------------------------
class ApiError(Exception):
    pass


def client():
    if "api" not in st.session_state:
        from fastapi.testclient import TestClient

        from app.main import app
        # Runs the API in this process. https keeps the secure session cookie working; one client per visitor.
        st.session_state.api = TestClient(app, base_url="https://lab.internal", headers={"X-Requested-With": "adsorption-lab"}, raise_server_exceptions=False)
    return st.session_state.api


def call(method: str, path: str, raw=False, **kw):
    r = client().request(method, "/api" + path, **kw)
    if r.status_code == 401 and "user" in st.session_state:
        st.session_state.clear()
        st.rerun()
    if r.status_code >= 400:
        try:
            d = r.json()["detail"]
        except Exception:
            d = f"The request failed (status {r.status_code})."
        raise ApiError(d if isinstance(d, str) else "Some values are not valid.")
    return r.content if raw else r.json() if r.content else None


def fetch(path: str, **params):
    """A download prepared on click. It runs outside the page session, so the client and project are fixed here."""
    c, b = client(), base()

    def load() -> bytes:
        r = c.get("/api" + b + path, params=params)
        if r.status_code >= 400:
            raise RuntimeError(r.json().get("detail", "The download failed."))
        return r.content
    return load


def base() -> str:
    return f"/projects/{project()['id']}"


def get(path: str, **params):
    """Read from the current project; shows the problem and stops the page if it fails."""
    try:
        return call("GET", base() + path, params=params)
    except ApiError as e:
        st.error(str(e))
        st.stop()


def post(path: str, body=None, method="POST", **kw):
    return call(method, base() + path, **({"json": body} if body is not None else {}), **kw)


@contextmanager
def attempt(done: str = "", rerun=False):
    """Show an error next to the form instead of a crash. The message survives the page refresh."""
    try:
        yield
    except ApiError as e:
        st.error(str(e))
    except ValueError as e:
        st.error(str(e))
    else:
        if done:
            st.session_state.flash = done
        if rerun:
            st.rerun()


def header(title: str, intro: str = ""):
    st.title(title)
    if intro:
        st.caption(intro)
    # The slot is always there: if it came and went, everything below would move and open tabs would reset.
    slot = st.container()
    if m := st.session_state.pop("flash", None):
        slot.success(m)


# ---- people and project ----------------------------------------------------
def _enter(u):
    st.session_state.user = u
    st.session_state.pop("pid", None)
    st.rerun()


def sign_in(mode: str):
    _, mid, _ = st.columns([1, 1.6, 1])
    with mid:
        st.title("Adsorption Lab")
        st.caption("Plan, record, analyse and report adsorption research.")
        if mode == "trial":
            st.warning("**Trial mode.** No permanent database is connected, so everything is erased when the app restarts. Do not enter real research data yet.")
            if st.button("Try it with demo data", type="primary", width="stretch"):
                import secrets

                from app.seed_demo import main as seed
                with attempt(), st.spinner("Preparing the demo project…"):
                    email = f"guest-{secrets.token_hex(5)}@example.org"
                    from app.config import get_settings
                    u = call("POST", "/auth/register", json={"email": email, "name": "Guest", "password": secrets.token_urlsafe(20), "signup_code": get_settings().signup_code})
                    seed(email)
                    _enter(u)
        a, b = st.tabs(["Sign in", "Create account"])
        with a, st.form("in"):
            e, p = st.text_input("Email", autocomplete="email"), st.text_input("Password", type="password", autocomplete="current-password")
            if st.form_submit_button("Sign in", type="primary"):
                with attempt():
                    _enter(call("POST", "/auth/login", json={"email": e, "password": p}))
        with b, st.form("new"):
            coded = call("GET", "/auth/config")["signup_code_required"]
            n, e, o = st.text_input("Full name"), st.text_input("Email", autocomplete="email", key="ne"), st.text_input("Institution")
            p = st.text_input("Password", type="password", autocomplete="new-password", key="np", help="At least 10 characters")
            c = st.text_input("Sign-up code", help="From the person who runs this site") if coded else ""
            if st.form_submit_button("Create account", type="primary"):
                with attempt():
                    _enter(call("POST", "/auth/register", json={"email": e, "name": n, "password": p, "organization": o, "signup_code": c}))


def project():
    if "projects" not in st.session_state:
        st.session_state.projects = call("GET", "/projects")
    ps = st.session_state.projects
    return next((p for p in ps if p["id"] == st.session_state.get("pid")), ps[0] if ps else None)


def reload_projects():
    st.session_state.pop("projects", None)


def can_edit() -> bool:
    return project()["role"] != "viewer"


def sidebar(mode: str):
    with st.sidebar:
        ps, cur = (project() and st.session_state.projects) or [], project()
        if ps:
            ids = [p["id"] for p in ps]
            pick = st.selectbox("Project", ids, index=ids.index(cur["id"]), format_func=lambda i: next(f"{p['code']} · {p['title']}" for p in ps if p["id"] == i))
            if pick != cur["id"]:
                # Drop page state so nothing from one project shows in another.
                for k in [k for k in st.session_state if k not in ("api", "user", "projects")]:
                    del st.session_state[k]
                st.session_state.pid = pick
                st.rerun()
        if mode == "trial":
            st.warning("Trial mode: data is erased when the app restarts.")
        if st.button("Sign out", width="stretch"):
            try:
                call("POST", "/auth/logout")
            except ApiError:
                pass
            st.session_state.clear()
            st.rerun()


# ---- numbers, forms, tables ------------------------------------------------
def fmt(v, d=4) -> str:
    if v is None or v == "" or (isinstance(v, float) and not math.isfinite(v)):
        return "–"
    if isinstance(v, bool):
        return "Yes" if v else "No"
    if not isinstance(v, (int, float)):
        return str(v)
    if v and (abs(v) >= 1e6 or abs(v) < 1e-3):
        m, e = f"{v:.{max(0, d - 2)}e}".split("e")
        return f"{m} × 10^{int(e)}".replace("-", "−")
    return f"{float(f'{v:.{d}g}'):,.6f}".rstrip("0").rstrip(".").replace("-", "−")


def pval(p) -> str:
    return "–" if p is None else "< 0.001" if p < .001 else f"{p:.3f}"


def day(s) -> str:
    return datetime.fromisoformat(s).strftime("%d %b %Y") if s else "–"


def ci(x, d=3) -> str:
    return "–" if not x or x[0] is None else f"{fmt(x[0], d)} to {fmt(x[1], d)}"


def numbers(text: str) -> list[float]:
    import re
    try:
        return [float(x) for x in re.split(r"[\s,;]+", text.strip()) if x]
    except ValueError as e:
        raise ValueError(f"{str(e).split(':')[-1].strip()} is not a number.")


def pairs(text: str, what="two numbers") -> list[list[float]]:
    rows = [numbers(l) for l in text.strip().splitlines() if l.strip()]
    if not rows:
        raise ValueError("Type or paste the data first.")
    for i, r in enumerate(rows, 1):
        if len(r) != 2:
            raise ValueError(f"Line {i} needs {what}.")
    return rows


def num(label, value=None, lo=None, hi=None, key=None, help=None, whole=False, **kw):
    """Number box that keeps blanks blank and shows every digit typed."""
    c = int if whole else float
    f = lambda v: None if v is None else c(v)  # noqa: E731
    return st.number_input(label, value=f(value), min_value=f(lo), max_value=f(hi), key=key, help=help, step=1 if whole else None, format="%d" if whole else "%g", **kw)


def field(f: dict, v, key):
    t, l, h = f.get("t", "text"), f["l"] + (" *" if f.get("req") else ""), f.get("h")
    v = f.get("d") if v is None or v == "" else v
    if t in ("num", "int"):
        return num(l, v, f.get("lo"), f.get("hi"), key, h, t == "int")
    if t == "area":
        return st.text_area(l, v or "", key=key, help=h)
    if t == "date":
        return st.date_input(l, date.fromisoformat(v) if isinstance(v, str) else v, key=key, help=h, format="DD/MM/YYYY")
    if t == "check":
        return st.checkbox(l, bool(v), key=key, help=h)
    if t == "pick":
        o = f["o"]() if callable(f["o"]) else f["o"]
        o = o if isinstance(o, dict) else {x: x for x in o}
        ks = ([] if f.get("req") else [None]) + list(o)
        return st.selectbox(l, ks, index=ks.index(v) if v in ks else 0 if ks else None, key=key, help=h, format_func=lambda x: "None" if x is None else o[x])
    return st.text_input(l, v or "", key=key, help=h)


def form(key: str, fields: list[dict], value: dict | None = None, submit="Save", cols=2):
    """Returns the values once, when the form is submitted and complete; otherwise None."""
    value = value or {}
    with st.form(key):
        out, c = {}, None
        i = 0
        for f in fields:
            if f.get("sec"):
                st.markdown(f"**{f['sec']}**")
                i = 0
            wide = f.get("t") == "area" or f.get("wide")
            if not wide and i % cols == 0:
                c = st.columns(cols)
            with st.container() if wide else c[i % cols]:
                out[f["k"]] = field(f, value.get(f["k"]), f"{key}-{f['k']}")
            i = 0 if wide else i + 1
        if not st.form_submit_button(submit, type="primary"):
            return None
    gaps = [f["l"] for f in fields if f.get("req") and out[f["k"]] in (None, "")]
    if gaps:
        st.error(f"Fill in: {', '.join(gaps)}.")
        return None
    return {k: v.isoformat() if isinstance(v, date) else "" if v is None and next(f for f in fields if f["k"] == k).get("t", "text") in ("text", "area") else v for k, v in out.items()}


def blank_text(fields, v):
    """Pickers over fixed lists store '' when nothing is chosen."""
    return {k: "" if x is None and next(f for f in fields if f["k"] == k).get("blank") else x for k, x in v.items()}


def table(rows, cols: dict, key=None, select=False, download=None):
    """cols: {field or function: heading}. Returns the chosen row when select=True."""
    rows = list(rows)
    d = pd.DataFrame([[c(r) if callable(c) else r.get(c) for c in cols] for r in rows], columns=list(cols.values()))
    show = d.map(lambda v: fmt(v) if isinstance(v, (int, float, bool)) or v is None else str(v)) if len(d) else d
    kw = {"on_select": "rerun", "selection_mode": "single-row"} if select else {}
    ev = st.dataframe(show, hide_index=True, width="stretch", key=key, **kw)
    if download and len(d):
        csv = d.map(lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" and v[:1] else v).to_csv(index=False)
        st.download_button("Download CSV", "\ufeff" + csv, f"{download}.csv", "text/csv", key=f"dl-{key or download}")
    if select:
        s = ev.selection.rows
        return rows[s[0]] if s and s[0] < len(rows) else None


def warn(items):
    items = [i for i in items or [] if i]
    if items:
        st.warning("\n\n".join(f"- {i}" for i in items) if len(items) > 1 else items[0])


def provenance(c: dict):
    with st.expander("How this was calculated"):
        for a in c["assumptions"]:
            st.markdown(f"- {a}")
        st.caption(f"Algorithm {c['algorithm_version']}. Run {c['created_at'][:16].replace('T', ' ')} UTC." + (f" Dataset {c['dataset_version']}, {len(c['measurement_ids'])} measurements." if c["dataset_version"] else "") + f" Record {c['id']}.")


def chart(traces, x="", y="", height=400, key=None, **layout):
    f = go.Figure(traces)
    f.update_layout(height=height, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0), font=dict(size=13), plot_bgcolor="#fff", dragmode=False, **layout)  # dragging must scroll the page on a phone
    f.update_xaxes(title=x or None, gridcolor="#e6ecea", linecolor="#566461", automargin=True)
    f.update_yaxes(title=y or None, gridcolor="#e6ecea", linecolor="#566461", automargin=True)
    st.plotly_chart(f, width="stretch", key=key, config={"displayModeBar": False})


def points(x, y, label, **kw):
    return go.Scatter(x=x, y=y, mode="markers", name=f"{label.capitalize()} data", marker=dict(color=TYPE_COLOR[label], size=9, symbol={"experimental": "circle", "literature": "square", "simulated": "circle-open"}[label], line=dict(width=1.5)), **kw)


def figure_downloads(c):
    with st.popover("Publication figure"):
        for f, m in (("png", "image/png"), ("svg", "image/svg+xml"), ("pdf", "application/pdf")):
            st.download_button(f.upper(), fetch(f"/calculations/{c['id']}/figure", format=f), f"figure.{f}", m, key=f"fig-{c['id']}-{f}")


def ref(path, show=lambda r: r["name"]):
    return lambda: {r["id"]: show(r) for r in get(path)}


def exp_names(measured=False) -> dict:
    return {e["id"]: f"{e['code']} {e['title']}" for e in get("/experiments") if e["n_measurements"] or not measured}


def pick_experiments(key: str, note="") -> list[str]:
    """Tap targets for a short list. A long list uses the searchable box, which resizes when it loses focus."""
    E = exp_names(True)
    if not E:
        st.info("No experiment has measurements yet. Add some in Experimental database, or type the data.")
        return []
    if len(E) <= 15:
        return st.pills("Experiments", list(E), selection_mode="multi", format_func=E.get, key=key, help=note or None) or []
    return st.multiselect("Experiments", list(E), format_func=E.get, key=key, help=note or None)


def pick_type(key):
    """Starts on a type that has data, so a demo or literature project is not greeted by an empty result."""
    n = get("/dashboard")["measurements"]
    first = next((i for i, t in enumerate(TYPES) if n.get(t)), 0)
    return st.selectbox("Data type", TYPES, index=first, key=key, format_func=lambda t: f"{MARK[t]} {t.capitalize()}", help="Types are analysed separately, never mixed")


def past(kind, key):
    """Open an earlier result, or the one just made."""
    old = get("/calculations", kind=kind, limit=30)
    if not old:
        return None
    ids = [c["id"] for c in old]
    i = st.selectbox("Result", ids, key=key, format_func=lambda i: next(f"{c['title']} · {c['created_at'][:16].replace('T', ' ')}" for c in old if c["id"] == i))
    return next(c for c in old if c["id"] == i)


def records(path, one, fields, cols, empty, download=None):
    """List, add, edit and delete for one kind of record."""
    rows = get(f"/{path}")
    if rows:
        r = table(rows, cols, key=f"t-{path}", select=can_edit(), download=download)
    else:
        r = None
        st.info(empty)
    if not can_edit():
        return
    if r:
        st.subheader(f"Edit {one}")
        v = form(f"e-{path}-{r['id']}", fields, r, "Save changes")
        if v:
            with attempt("Saved.", rerun=True):
                post(f"/{path}/{r['id']}", blank_text(fields, v), "PATCH")
        with st.popover("Delete"):
            st.write("This cannot be undone.")
            if st.button("Delete it", key=f"d-{r['id']}"):
                with attempt("Deleted.", rerun=True):
                    post(f"/{path}/{r['id']}", method="DELETE")
    else:
        if rows:
            st.caption("Select a row to edit or delete it.")
        with st.expander(f"Add {one}", expanded=not rows):
            v = form(f"a-{path}-{len(rows)}", fields, submit=f"Add {one}")
            if v:
                with attempt("Added.", rerun=True):
                    post(f"/{path}", blank_text(fields, v))
