"""PDF text and metadata, parameter candidates, search and reference formatting."""
import io
import re

from pypdf import PdfReader
from sqlalchemy import func, select

from ..models import Paper, PaperPage

NUM = r"(\d{1,5}(?:\.\d+)?)"
PATTERNS = {
    "capacity_mg_g": rf"{NUM}\s*(?:±\s*[\d.]+\s*)?mg\s*(?:/\s*g|g\s*[-−–]\s*1|·\s*g\s*[-−–]\s*1)\b",
    "removal_pct": rf"(?:removal|removed|efficiency)[^.%]{{0,60}}?{NUM}\s*%|{NUM}\s*%\s*(?:of\s+)?(?:\w+\s+){{0,3}}?(?:removal|removed)",
    "ph": r"\bpH\s*(?:of|=|was|value of|at|:)?\s*(\d{1,2}(?:\.\d+)?)\b",
    "dosage_g_l": rf"(?:dos(?:e|age)|loading)[^.]{{0,50}}?{NUM}\s*g\s*(?:/\s*L|L\s*[-−–]\s*1)",
    "c0_mg_l": rf"(?:initial|concentration)[^.]{{0,60}}?{NUM}\s*mg\s*(?:/\s*L|L\s*[-−–]\s*1)",
    "contact_time_min": rf"(?:contact time|equilibrium|within|after)[^.]{{0,40}}?{NUM}\s*(min|h)\b",
    "temperature_c": rf"{NUM}\s*°\s*C\b",
}
LIMITS = {"removal_pct": (0, 100), "ph": (0, 14), "temperature_c": (0, 100), "capacity_mg_g": (0, 5000)}
MODEL_WORDS = ["Langmuir", "Freundlich", "Temkin", "Sips", "Redlich", "Toth", "Dubinin"]


def read_pdf(data: bytes) -> tuple[list[str], dict]:
    try:
        r = PdfReader(io.BytesIO(data))
        if r.is_encrypted and not r.decrypt(""):
            raise ValueError("This PDF is password protected.")
        if len(r.pages) > 500:
            raise ValueError("This PDF has more than 500 pages.")
        pages = [(p.extract_text() or "").replace("\x00", "") for p in r.pages]
        meta = r.metadata or {}
    except ValueError:
        raise
    except Exception:
        raise ValueError("This PDF could not be read. It may be damaged.")
    first = "\n".join(pages[:2])
    doi = re.search(r"\b10\.\d{4,9}/[^\s\"<>]+", first)
    year = re.search(r"(?:©|published|accepted|received|copyright)[^\n]{0,60}?\b((?:19|20)\d{2})\b", first, re.I)
    abstract = re.search(r"\babstract\b[\s:.—-]*(.{100,3000}?)(?=\n\s*(?:keywords?|1\.?\s+introduction|introduction)\b|\Z)", first, re.I | re.S)
    title = str(meta.get("/Title") or "").strip()
    if len(title) < 12 or re.search(r"\.(docx?|pdf|indd)$|^microsoft|untitled", title, re.I):
        title = next((l.strip() for l in pages[0].splitlines() if len(l.strip()) > 25), "") if pages else ""
    authors = []
    for a in re.split(r"[;,]| and ", str(meta.get("/Author") or "")):
        w = a.split()
        if len(w) >= 2:
            authors.append({"family": w[-1], "given": " ".join(w[:-1])})
    return pages, {"title": title or "Untitled paper", "authors": authors, "doi": doi.group(0).rstrip(".,;)") if doi else "",
                   "year": int(year.group(1)) if year else None, "abstract": re.sub(r"\s+", " ", abstract.group(1)).strip() if abstract else ""}


def candidates(pages: list[str]) -> list[dict]:
    """One candidate per sentence that reports a capacity or removal. A person confirms each before it is used."""
    out, seen = [], set()
    for n, text in enumerate(pages, 1):
        flat = re.sub(r"\s+", " ", text)
        if re.search(r"\breferences\b", flat[:200], re.I):
            break
        for s in re.split(r"(?<=[a-z\d)%])\.\s+(?=[A-Z])", flat):
            if len(s) > 700:
                continue
            got = {}
            for k, p in PATTERNS.items():
                m = re.search(p, s, re.I)
                if not m:
                    continue
                g = [x for x in m.groups() if x]
                v = float(g[0]) * (60 if k == "contact_time_min" and g[-1].lower() == "h" else 1)
                lo, hi = LIMITS.get(k, (0, 1e6))
                if lo <= v <= hi:
                    got[k] = v
            if ("capacity_mg_g" in got or "removal_pct" in got) and s not in seen:
                seen.add(s)
                got["isotherm_model"] = next((w for w in MODEL_WORDS if w.lower() in s.lower()), "")
                out.append(got | {"page": n, "snippet": s.strip()[:600]})
    return out[:60]


def search(db, pid, text: str, limit=8) -> list[dict]:
    """Full-text search over pages. Falls back to matching any word when no page has them all."""
    vec = func.to_tsvector("english", PaperPage.text)
    words = re.findall(r"[A-Za-z0-9]{2,}", text)[:30]
    if not words:
        return []
    for q in (func.websearch_to_tsquery("english", text), func.to_tsquery("english", " | ".join(words))):
        rank = func.ts_rank_cd(vec, q, 1)
        rows = db.execute(select(Paper, PaperPage, rank.label("r"), func.ts_headline("english", PaperPage.text, q, "StartSel=[[,StopSel=]],MaxWords=70,MinWords=30,MaxFragments=1"))
                          .join(Paper, Paper.id == PaperPage.paper_id).where(Paper.project_id == pid, vec.op("@@")(q)).order_by(rank.desc()).limit(limit)).all()
        if rows:
            return [{"paper_id": str(p.id), "title": p.title, "year": p.year, "authors": p.authors, "page": g.page, "text": g.text, "passage": re.sub(r"\s+", " ", h), "rank": float(r)} for p, g, r, h in rows]
    return []


def _ini(given: str, dot=".", sep=" ") -> str:
    return sep.join(w[0].upper() + dot for w in re.split(r"[\s.\-]+", given) if w)


def reference(p: Paper, style: str, n: int = 1) -> str:
    a, y = p.authors or [], p.year or "n.d."
    doi = f" https://doi.org/{p.doi}" if p.doi else ""
    title = p.title.rstrip(".")
    if style == "apa":
        names = [f"{x['family']}, {_ini(x.get('given', ''))}".rstrip(", ") for x in a]
        if len(names) > 20:
            names = names[:19] + ["…"] + names[-1:]
            who = ", ".join(names[:-2]) + ", … " + names[-1]
        else:
            who = names[0] if len(names) == 1 else ", ".join(names[:-1]) + ", & " + names[-1] if names else ""
        vol = f", {p.volume}" + (f"({p.issue})" if p.issue else "") if p.volume else ""
        src = f" {p.journal}{vol}{', ' + p.pages if p.pages else ''}." if p.journal else ""
        return f"{who} ({y}). {title}.{src}{doi}".strip() if who else f"{title}. ({y}).{src}{doi}"
    if style == "vancouver":
        names = [f"{x['family']} {_ini(x.get('given', ''), '', '')}".strip() for x in a]
        who = ", ".join(names[:6]) + (", et al" if len(names) > 6 else "")
        tail = f"{y}" + (f";{p.volume}" + (f"({p.issue})" if p.issue else "") if p.volume else "") + (f":{p.pages}" if p.pages else "")
        return f"{n}. {who + '. ' if who else ''}{title}. {p.journal + '. ' if p.journal else ''}{tail}." + (f" doi:{p.doi}" if p.doi else "")
    if style == "ieee":
        names = [f"{_ini(x.get('given', ''))} {x['family']}".strip() for x in a]
        who = names[0] + " et al." if len(names) > 6 else (" and ".join(names) if len(names) < 3 else ", ".join(names[:-1]) + ", and " + names[-1])
        bits = [p.journal, f"vol. {p.volume}" if p.volume else "", f"no. {p.issue}" if p.issue else "", f"pp. {p.pages}" if p.pages else "", str(y), f"doi: {p.doi}" if p.doi else ""]
        return f"[{n}] {who + ', ' if who else ''}“{title},” " + ", ".join(b for b in bits if b) + "."
    if style == "bibtex":
        key = (a[0]["family"].lower() if a else "paper") + str(p.year or "") + str(n)
        f = {"title": title, "author": " and ".join(f"{x['family']}, {x.get('given', '')}" for x in a), "journal": p.journal, "year": p.year, "volume": p.volume, "number": p.issue, "pages": p.pages.replace("–", "--"), "doi": p.doi}
        return f"@article{{{re.sub(r'[^a-z0-9]', '', key)},\n" + ",\n".join(f"  {k} = {{{v}}}" for k, v in f.items() if v) + "\n}"
    raise ValueError("Style must be apa, vancouver, ieee or bibtex.")


def incomplete(p: Paper) -> list[str]:
    return [n for n, v in (("authors", p.authors), ("year", p.year), ("journal", p.journal)) if not v]
