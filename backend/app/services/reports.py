"""Draft reports from stored records. Every number is read from the database and carries its source."""
import io
import uuid

import numpy as np
from sqlalchemy import select

from ..models import (Adsorbent, CalendarItem, Calculation, Characterization, Experiment, LiteratureValue, MLModel, NotebookEntry, Paper, Pollutant,
                      Prediction, Validation)
from . import figures, frames, literature

KINDS = {"experiment": "Experiment report", "progress": "Research progress report", "literature": "Literature review draft", "methodology": "Methodology draft",
         "results": "Results and discussion draft", "statistics": "Statistical analysis report", "ml": "Model evaluation report", "thesis": "Thesis chapter",
         "poster": "Research poster", "presentation": "Presentation"}
PLAN = {"experiment": ["about", "conditions", "methods", "data", "calc", "fits", "stats", "discussion", "limits"],
        "progress": ["about", "progress", "data", "fits", "notes"], "literature": ["about", "litvalues", "gaps", "refs"],
        "methodology": ["about", "materials", "methods", "calc", "refs"], "results": ["data", "fits", "stats", "charac", "litvalues", "discussion", "limits", "refs"],
        "statistics": ["data", "stats", "limits"], "ml": ["about", "models", "validation", "limits"],
        "thesis": ["about", "materials", "methods", "calc", "data", "fits", "stats", "charac", "models", "validation", "litvalues", "discussion", "conclusions", "limits", "refs"],
        "poster": ["about", "methods", "data", "fits", "conclusions", "refs"], "presentation": ["about", "methods", "data", "fits", "stats", "models", "validation", "conclusions", "limits"]}


def g(v, n=4):
    return "–" if v is None or (isinstance(v, float) and not np.isfinite(v)) else f"{v:.{n}g}" if isinstance(v, (int, float)) else str(v)


class Builder:
    def __init__(self, db, project, experiment_ids=None):
        self.db, self.p, self.ids, self.sources = db, project, experiment_ids or [], []
        q = select(Experiment).where(Experiment.project_id == project.id, Experiment.is_template.is_(False)).order_by(Experiment.code)
        self.exps = list(db.scalars(q.where(Experiment.id.in_(self.ids)) if self.ids else q))
        self.df = frames.measurements(db, project.id, self.ids or None)
        cq = select(Calculation).where(Calculation.project_id == project.id).order_by(Calculation.created_at.desc())
        self.calcs = [c for c in db.scalars(cq) if not self.ids or set(c.inputs.get("experiment_ids") or []) & {str(i) for i in self.ids}]

    def all(self, model):
        return list(self.db.scalars(select(model).where(model.project_id == self.p.id).order_by(model.created_at)))

    def src(self, kind, ref, what):
        self.sources.append({"kind": kind, "id": str(ref), "description": what})
        return f"[S{len(self.sources)}]"

    def sec(self, heading, body="", tables=(), figs=()):
        return {"id": uuid.uuid4().hex[:8], "heading": heading, "body": body.strip(), "tables": list(tables), "figures": list(figs)}

    def about(self):
        p = self.p
        bits = [("Objective", p.objective), ("Hypothesis", p.hypothesis), ("Background", p.background)]
        return self.sec("Introduction", "\n\n".join(f"{k}. {v}" for k, v in bits if v) or "[Add the objective and background on the project page, or write them here.]")

    def materials(self):
        rows = [[a.name, a.category, a.biomass, g(a.pyrolysis_temp_c), a.activation, g(a.surface_area_m2_g), g(a.pore_volume_cm3_g), a.property_source or "not stated"] for a in self.all(Adsorbent)]
        pol = "; ".join(f"{x.name}{f' ({x.chemical_form})' if x.chemical_form else ''}" for x in self.all(Pollutant))
        return self.sec("Materials", f"Pollutants studied: {pol or '[none recorded]'}.", [{"title": "Adsorbents", "columns": ["Adsorbent", "Type", "Biomass", "Pyrolysis (°C)", "Activation", "S_BET (m²/g)", "Pore vol. (cm³/g)", "Source"], "rows": rows}] if rows else [])

    def conditions(self):
        rows = [[e.code, e.kind.replace("_", " "), g(c.c0_mg_l), g(c.dosage_g_l), g(c.volume_ml), g(c.ph), g(c.contact_time_min), g(c.temperature_c), g(c.agitation_rpm), e.replicates] for e in self.exps for c in [e.conditions]]
        return self.sec("Experimental conditions", "Planned values. Measured values are in the raw data.", [{"title": "Planned conditions", "columns": ["ID", "Type", "C₀ (mg/L)", "Dose (g/L)", "V (mL)", "pH", "t (min)", "T (°C)", "rpm", "n"], "rows": rows}] if rows else [])

    def methods(self):
        out = [self.p.methodology] if self.p.methodology else []
        for e in self.exps[:30]:
            s = self.src("experiment", e.id, f"Experiment {e.code}, version {e.version}")
            t = f"{e.code}: {e.title}. {e.method}".strip()
            out.append(t + (f" Analysis: {e.analytical_technique}." if e.analytical_technique else "") + (f" Controls: {e.controls}." if e.controls else "") + f" {s}")
        return self.sec("Methods", "\n\n".join(out) or "[No experiments recorded.]")

    def calc(self):
        return self.sec("Calculations", "Removal (%) = (C₀ − Cₜ) / C₀ × 100.\n\nqₜ = (C₀ − Cₜ) V / m, with C in mg/L, V in L and m in g, giving mg/g.\n\n"
                        "Isotherm and kinetic models were fitted by unweighted nonlinear least squares. Intervals are 95% Student-t intervals from the linearised covariance. Models were ranked by AICc, or AIC where AICc is undefined.")

    def data(self):
        if not len(self.df):
            return self.sec("Data summary", "[No measurements recorded.]")
        rows = []
        d = self.df.copy()
        d["c0r"] = d["c0_mg_l"].astype(float).round(3)
        for (code, label, c0, ph, t, dose), x in d.groupby(["experiment", "label", "c0r", "ph", "time_min", d["dosage_g_l"].astype(float).round(3)], dropna=False):
            r, q = x["removal_pct"].astype(float), x["q_mg_g"].astype(float)
            rows.append([code, label, g(c0), g(ph), g(t), g(dose), len(x), f"{g(r.mean(), 3)} ± {g(r.std(), 2)}" if len(x) > 1 else g(r.mean(), 3), f"{g(q.mean(), 3)} ± {g(q.std(), 2)}" if len(x) > 1 else g(q.mean(), 3)])
        s = self.src("measurements", frames.dataset_version(self.df), f"{len(self.df)} raw measurements, dataset version {frames.dataset_version(self.df)}")
        extra = f" The first 60 of {len(rows)} condition sets are shown; export the data table for all." if len(rows) > 60 else ""
        return self.sec("Data summary", f"{len(self.df)} usable measurements from {self.df['experiment'].nunique()} experiment(s) {s}. Values are mean ± sample SD.{extra}",
                        [{"title": "Removal and uptake by condition", "columns": ["ID", "Data type", "C₀ (mg/L)", "pH", "t (min)", "Dose (g/L)", "n", "Removal (%)", "q (mg/g)"], "rows": rows[:60]}])

    def _latest(self, *kinds, n=4):
        return [c for c in self.calcs if c.kind in kinds][:n]

    def fits(self):
        body, tabs, figs = [], [], []
        for c in self._latest("isotherm", "kinetics", "thermodynamics"):
            s = self.src("calculation", c.id, f"{c.title or c.kind}, {c.algorithm_version}, dataset {c.dataset_version or 'typed values'}")
            if c.kind == "thermodynamics":
                o = c.outputs
                body.append(f"Van't Hoff analysis gave ΔH° = {g(o['dH_kJ_mol'], 3)} kJ/mol (95% CI {g(o['dH_ci'][0], 3)} to {g(o['dH_ci'][1], 3)}) and ΔS° = {g(o['dS_J_mol_K'], 3)} J/(mol·K) {s}. " + " ".join(c.warnings[:2]))
            else:
                rows = [[f["name"], ", ".join(f"{e['symbol']} = {g(e['value'])} ± {g(e['se'], 2)} {e['unit']}" for e in f["estimates"]), g(f["gof"]["r2"]), g(f["gof"]["adj_r2"]), g(f["gof"]["rmse"], 3), g(f["gof"]["mae"], 3), g(f["gof"]["aicc"] if f["gof"]["aicc"] is not None else f["gof"]["aic"], 4)] for f in c.outputs["fits"] if f.get("ok")]
                tabs.append({"title": f"{c.title or c.kind}: fitted parameters (± standard error)", "columns": ["Model", "Parameters", "R²", "Adj. R²", "RMSE", "MAE", "AICc/AIC"], "rows": rows})
                cmp_ = c.outputs["comparison"]
                if cmp_ and cmp_["rows"] and cmp_["criterion"]:
                    body.append(f"For {c.title or c.kind} ({c.label} data), {cmp_['rows'][0]['name']} had the lowest {cmp_['criterion']} {s}. " + " ".join(cmp_["notes"][:1]) + (" Cautions: " + " ".join(c.warnings[:3]) if c.warnings else ""))
            figs.append({"calculation_id": str(c.id), "title": c.title or c.kind.capitalize()})
        return self.sec("Model fitting", "\n\n".join(body) or "[No isotherm, kinetic or thermodynamic analysis has been run.]", tabs, figs)

    def stats(self):
        body, tabs, figs = [], [], []
        for c in self._latest("statistics", "rsm"):
            o, s = c.outputs, self.src("calculation", c.id, f"{c.title or c.kind}, {c.algorithm_version}")
            if "p" in o:
                body.append(f"{c.title or o.get('test')}: {o.get('test')}, p = {g(o['p'], 3)} {s}. " + " ".join(c.warnings[:2]))
            else:
                body.append(f"{c.title or c.kind} {s}. " + " ".join(c.warnings[:2]))
            if o.get("groups"):
                tabs.append({"title": c.title or "Groups", "columns": ["Group", "n", "Mean", "SD", "95% CI"], "rows": [[x["name"], x["n"], g(x["mean"]), g(x["sd"], 3), f"{g(x['ci'][0])} to {g(x['ci'][1])}"] for x in o["groups"]]})
                figs.append({"calculation_id": str(c.id), "title": c.title or "Group means"})
            if o.get("terms"):
                tabs.append({"title": "Response-surface coefficients (coded units)", "columns": ["Term", "Estimate", "SE", "p"], "rows": [[t["term"], g(t["estimate"]), g(t["se"], 3), g(t["p"], 3)] for t in o["terms"]]})
        return self.sec("Statistical analysis", "\n\n".join(body) or "[No statistical analysis has been run.]", tabs, figs)

    def charac(self):
        ads = {a.id: a.name for a in self.all(Adsorbent)}
        rows = [[ads.get(c.adsorbent_id, ""), c.technique, c.stage, c.quantity, f"{g(c.value)} {c.unit}" if c.value is not None else "–", c.instrument, c.interpretation] for c in self.all(Characterization)]
        return self.sec("Characterization", "Interpretations are the researcher's own notes." if rows else "[No characterization recorded.]", [{"title": "Characterization", "columns": ["Adsorbent", "Technique", "Stage", "Quantity", "Value", "Instrument", "Interpretation"], "rows": rows}] if rows else [])

    def models(self):
        ms, figs, rows = self.all(MLModel)[-8:], [], []
        for m in ms:
            t, cv, s = m.metrics["test"], m.metrics["cv"], self.src("model", m.id, f"{m.algorithm} v{m.version} for {m.target}")
            rows.append([f"{m.algorithm} v{m.version} {s}", m.target, t["n"], g(m.metrics["train"]["rmse"], 3), g(t["rmse"], 3), g(t["mae"], 3), g(t["r2"], 3), f"{g(cv['rmse_mean'], 3)} ± {g(cv['rmse_sd'], 2)}"])
        if ms:
            b = min(ms, key=lambda m: m.metrics["cv"]["rmse_mean"])
            figs = [{"model_id": str(b.id), "title": f"{b.algorithm} v{b.version}: measured against predicted"}]
        return self.sec("Machine learning", ("Scores are on held-out groups never used in training. " + " ".join(dict.fromkeys(w for m in ms for w in m.warnings[:2]))) if ms else "[No model has been trained.]",
                        [{"title": "Model performance", "columns": ["Model", "Target", "Test n", "Train RMSE", "Test RMSE", "Test MAE", "Test R²", "CV RMSE"], "rows": rows}] if rows else [], figs)

    def validation(self):
        pr = {p.id: p for p in self.all(Prediction)}
        rows = [[pr[v.prediction_id].name, pr[v.prediction_id].target, g(pr[v.prediction_id].value), f"{g(v.observed)} (n = {v.n})", g(v.absolute_error, 3), g(v.percentage_error, 3), v.status.replace("_", " ")] for v in self.all(Validation)]
        return self.sec("Experimental validation", "Predictions compared with later measurements." if rows else "[No prediction has been tested in the laboratory.]", [{"title": "Predicted and observed", "columns": ["Prediction", "Target", "Predicted", "Observed", "Abs. error", "Error (%)", "Status"], "rows": rows}] if rows else [])

    def litvalues(self):
        ps = {p.id: p for p in self.all(Paper)}
        rows = []
        for v in self.all(LiteratureValue):
            if v.status == "confirmed":
                p = ps[v.paper_id]
                rows.append([f"{p.authors[0]['family'] if p.authors else p.title[:30]} ({p.year or 'n.d.'}), p. {g(v.page)} {self.src('paper', p.id, p.title)}", v.adsorbent, v.pollutant, g(v.capacity_mg_g), g(v.removal_pct), g(v.ph), g(v.dosage_g_l), g(v.c0_mg_l), g(v.temperature_c)])
        return self.sec("Comparison with literature", "Conditions differ between studies, so capacities are not directly comparable." if rows else "[No confirmed literature values.]",
                        [{"title": "Reported in literature", "columns": ["Source", "Adsorbent", "Pollutant", "q (mg/g)", "Removal (%)", "pH", "Dose (g/L)", "C₀ (mg/L)", "T (°C)"], "rows": rows}] if rows else [])

    def gaps(self):
        v = [x for x in self.all(LiteratureValue) if x.status == "confirmed"]
        miss = [n for k, n in (("ph", "pH"), ("dosage_g_l", "dose"), ("temperature_c", "temperature"), ("c0_mg_l", "initial concentration")) if v and sum(getattr(x, k) is None for x in v) > len(v) / 2]
        return self.sec("Gaps", (f"Among {len(v)} confirmed literature values, more than half do not report {', '.join(miss)}. " if miss else "") + "[Write your assessment of the gaps here.]")

    def progress(self):
        c = self.all(CalendarItem)
        st = {}
        for e in self.exps:
            st[e.status] = st.get(e.status, 0) + 1
        return self.sec("Progress", f"Experiments: {', '.join(f'{v} {k}' for k, v in st.items()) or 'none'}. Tasks and milestones: {sum(x.done for x in c)} of {len(c)} complete.",
                        [{"title": "Tasks and milestones", "columns": ["Item", "Type", "Due", "Done"], "rows": [[x.title, x.kind, x.due_date.isoformat(), "yes" if x.done else "no"] for x in c]}] if c else [])

    def notes(self):
        n = self.all(NotebookEntry)[-10:]
        return self.sec("Recent notebook entries", "\n\n".join(f"{x.entry_date:%d %b %Y}, {x.category}: {x.title}. {x.body[:400]} {self.src('notebook', x.id, x.title)}" for x in n) or "[No entries.]")

    def discussion(self):
        return self.sec("Discussion", "[Write your interpretation here. Good model fit does not establish a mechanism; cite independent evidence for any claim about one.]")

    def conclusions(self):
        return self.sec("Conclusions", self.p.conclusions or "[Write your conclusions here.]")

    def limits(self):
        w = list(dict.fromkeys(x for c in self._latest("isotherm", "kinetics", "thermodynamics", "statistics", "rsm", n=6) for x in c.warnings))[:12]
        return self.sec("Limitations", "\n\n".join(w) or "[State the limitations of the study here.]")

    def refs(self):
        ps = self.all(Paper)
        return self.sec("References", "\n\n".join(literature.reference(p, "apa") for p in sorted(ps, key=lambda p: (p.authors[0]["family"].lower() if p.authors else p.title.lower()))) or "[No papers in the library.]")

    def build(self, kind):
        return [getattr(self, k)() for k in PLAN[kind]]


# ---- export ----------------------------------------------------------------
def _figs(db, report, sec):
    from ..models import Calculation as C, MLModel as M
    for f in sec.get("figures", []):
        o = db.get(C if f.get("calculation_id") else M, uuid.UUID(f.get("calculation_id") or f["model_id"]))
        if o and o.project_id == report.project_id:
            png = figures.calculation(o) if f.get("calculation_id") else figures.model(o)
            if png:
                yield f["title"], png


def _source_lines(r):
    return [f"[S{i}] {s['kind']}: {s['description']} (record {s['id']})" for i, s in enumerate(r.sources, 1)]


def docx(db, r, project) -> bytes:
    from docx import Document
    from docx.shared import Inches, Pt
    d = Document()
    d.styles["Normal"].font.name, d.styles["Normal"].font.size = "Calibri", Pt(11)
    d.add_heading(r.title, 0)
    d.add_paragraph(f"{project.title} · {KINDS[r.kind]} · {r.updated_at:%d %B %Y}")
    nt = nf = 0
    for s in r.sections:
        d.add_heading(s["heading"], 1)
        for p in s["body"].split("\n\n"):
            if p.strip():
                d.add_paragraph(p)
        for t in s["tables"]:
            nt += 1
            d.add_paragraph(f"Table {nt}. {t['title']}", style="Caption").paragraph_format.keep_with_next = True
            tb = d.add_table(rows=1, cols=len(t["columns"]), style="Light Grid Accent 1")
            for c, h in zip(tb.rows[0].cells, t["columns"]):
                c.text = str(h)
            for row in t["rows"]:
                for c, v in zip(tb.add_row().cells, row):
                    c.text = str(v)
            for row in tb.rows:
                for c in row.cells:
                    for p in c.paragraphs:
                        for run in p.runs:
                            run.font.size = Pt(8.5)
            d.add_paragraph()
        for title, png in _figs(db, r, s):
            nf += 1
            d.add_picture(io.BytesIO(png), width=Inches(4.8))
            d.add_paragraph(f"Figure {nf}. {title}", style="Caption")
    if r.sources:
        d.add_heading("Data sources", 1)
        for l in _source_lines(r):
            d.add_paragraph(l)
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _font():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    import matplotlib
    root = matplotlib.get_data_path() + "/fonts/ttf/"
    pdfmetrics.registerFont(TTFont("DV", root + "DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("DVB", root + "DejaVuSans-Bold.ttf"))


def pdf(db, r, project) -> bytes:
    from xml.sax.saxutils import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle as PS
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    _font()
    body, small = PS("b", fontName="DV", fontSize=9.5, leading=14, spaceAfter=6), PS("s", fontName="DV", fontSize=7, leading=9)
    head, h1, cap = PS("h", parent=small, fontName="DVB"), PS("h1", fontName="DVB", fontSize=13, leading=17, spaceBefore=12, spaceAfter=6), PS("c", parent=body, fontName="DVB", fontSize=8, spaceBefore=4)
    st = [Paragraph(escape(r.title), PS("t", fontName="DVB", fontSize=18, leading=23, spaceAfter=4)), Paragraph(escape(f"{project.title} · {KINDS[r.kind]} · {r.updated_at:%d %B %Y}"), body)]
    nt = nf = 0
    W = A4[0] - 100
    for s in r.sections:
        st.append(Paragraph(escape(s["heading"]), h1))
        st += [Paragraph(escape(p).replace("\n", "<br/>"), body) for p in s["body"].split("\n\n") if p.strip()]
        for t in s["tables"]:
            nt += 1
            st.append(Paragraph(escape(f"Table {nt}. {t['title']}"), cap))
            lens = [max([len(str(h))] + [min(len(str(x[i])), 60) for x in t["rows"]]) + 2 for i, h in enumerate(t["columns"])]
            tb = Table([[Paragraph(escape(str(h)), head) for h in t["columns"]]] + [[Paragraph(escape(str(v)), small) for v in row] for row in t["rows"]], colWidths=[W * x / sum(lens) for x in lens], repeatRows=1)
            tb.setStyle(TableStyle([("LINEABOVE", (0, 0), (-1, 0), .8, colors.black), ("LINEBELOW", (0, 0), (-1, 0), .5, colors.black), ("LINEBELOW", (0, -1), (-1, -1), .8, colors.black), ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
            st += [tb, Spacer(1, 10)]
        for title, png in _figs(db, r, s):
            nf += 1
            im = Image(io.BytesIO(png))
            k = 330 / im.imageWidth
            im.drawWidth, im.drawHeight = 330, im.imageHeight * k
            st += [im, Paragraph(escape(f"Figure {nf}. {title}"), cap)]
    if r.sources:
        st.append(Paragraph("Data sources", h1))
        st += [Paragraph(escape(l), small) for l in _source_lines(r)]
    b = io.BytesIO()
    SimpleDocTemplate(b, pagesize=A4, leftMargin=50, rightMargin=50, topMargin=50, bottomMargin=50, title=r.title).build(
        st, onLaterPages=lambda c, d: (c.setFont("DV", 8), c.drawRightString(A4[0] - 50, 28, str(d.page))))
    return b.getvalue()


def pptx(db, r, project, poster=False) -> bytes:
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Inches, Pt
    pr = Presentation()
    ink, acc = RGBColor(0x1B, 0x25, 0x23), RGBColor(0x0B, 0x6E, 0x69)

    def text(sl, x, y, w, h, paras, size, bold=False, color=ink):
        tf = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h)).text_frame
        tf.word_wrap, tf.vertical_anchor = True, MSO_ANCHOR.TOP
        for i, p in enumerate(paras):
            q = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            run = q.add_run()
            run.text, run.font.size, run.font.bold, run.font.color.rgb, run.font.name = p, Pt(size), bold, color, "Calibri"
            q.space_after = Pt(size * .4)

    def cut(b, n):
        b = b.strip()
        return b if len(b) <= n else b[:n].rsplit(" ", 1)[0] + " …"
    if poster:
        pr.slide_width, pr.slide_height = Inches(33.1), Inches(46.8)  # A0 portrait
        sl = pr.slides.add_slide(pr.slide_layouts[6])
        text(sl, 1.5, 1.2, 30, 3.4, [r.title], 80, True, acc)
        text(sl, 1.5, 4.7, 30, 1.2, [project.principal_investigator or project.title], 36)
        col, y = 0, [6.6, 6.6]
        for s in r.sections:
            imgs = list(_figs(db, r, s))[:2]
            body = cut(s["body"], 900)
            h = 1.3 + (len(body) / 62 + body.count("\n") + 1) * .52 + len(imgs) * 9.6
            col = 0 if y[0] <= y[1] else 1
            if y[col] + h > 45.6:
                continue
            x = 1.5 + col * 15.4
            text(sl, x, y[col], 14.4, 1, [s["heading"]], 40, True, acc)
            text(sl, x, y[col] + 1.1, 14.4, h - 1.1 - len(imgs) * 9.6, [p for p in body.split("\n\n") if p], 26)
            yy = y[col] + h - len(imgs) * 9.6
            for _, png in imgs:
                sl.shapes.add_picture(io.BytesIO(png), Inches(x), Inches(yy), height=Inches(9))
                yy += 9.6
            y[col] += h + .5
    else:
        pr.slide_width, pr.slide_height = Inches(13.333), Inches(7.5)
        sl = pr.slides.add_slide(pr.slide_layouts[6])
        text(sl, .9, 2.4, 11.5, 2, [r.title], 40, True, acc)
        text(sl, .9, 4.7, 11.5, 1, [project.title, project.principal_investigator], 20)
        for s in r.sections:
            imgs = list(_figs(db, r, s))
            sl = pr.slides.add_slide(pr.slide_layouts[6])
            text(sl, .7, .45, 12, .8, [s["heading"]], 30, True, acc)
            paras = [cut(p, 260) for p in s["body"].split("\n\n") if p.strip()][:4]
            text(sl, .7, 1.5, 5.4 if imgs else 11.9, 5.4, paras, 16)
            if imgs:
                sl.shapes.add_picture(io.BytesIO(imgs[0][1]), Inches(6.5), Inches(1.6), width=Inches(6.2))
                text(sl, 6.5, 6.3, 6.2, .5, [imgs[0][0]], 12)
            for title, png in imgs[1:]:
                sl = pr.slides.add_slide(pr.slide_layouts[6])
                text(sl, .7, .45, 12, .8, [title], 28, True, acc)
                sl.shapes.add_picture(io.BytesIO(png), Inches(2.6), Inches(1.4), height=Inches(5.5))
            for t in s["tables"][:3]:
                rows = t["rows"][:10]
                if not rows:
                    continue
                sl = pr.slides.add_slide(pr.slide_layouts[6])
                text(sl, .7, .45, 12, .8, [t["title"]], 24, True, acc)
                tb = sl.shapes.add_table(len(rows) + 1, len(t["columns"]), Inches(.7), Inches(1.4), Inches(11.9), Inches(.4 * (len(rows) + 1))).table
                for i, row in enumerate([t["columns"], *rows]):
                    for j, v in enumerate(row):
                        c = tb.cell(i, j)
                        c.text = cut(str(v), 90)
                        for p in c.text_frame.paragraphs:
                            for run in p.runs:
                                run.font.size = Pt(11)
                        if i == 0:
                            c.fill.solid()
                            c.fill.fore_color.rgb = acc
                if len(t["rows"]) > 10:
                    text(sl, .7, 6.7, 11.9, .5, [f"First 10 of {len(t['rows'])} rows."], 12)
    b = io.BytesIO()
    pr.save(b)
    return b.getvalue()


def _cell(v):
    """Stop spreadsheet programs from running text that starts like a formula."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") and not v.lstrip("+-").replace(".", "", 1).isdigit() and v != "–" else v


def xlsx(sheets: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    wb.remove(wb.active)
    used = set()
    for name, (cols, rows) in sheets.items():
        base = "".join(ch for ch in name if ch not in "[]:*?/\\'")[:26] or "Sheet"
        n, i = base, 2
        while n.lower() in used:
            n, i = f"{base} {i}", i + 1
        used.add(n.lower())
        ws = wb.create_sheet(n)
        ws.append([_cell(c) for c in cols])
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([_cell(v if isinstance(v, (int, float, str, bool)) or v is None else str(v)) for v in r])
        ws.freeze_panes = "A2"
        for i, c in enumerate(cols, 1):
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(45, max(12, len(str(c)) + 2))
    if not wb.sheetnames:
        wb.create_sheet("Empty")
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()
