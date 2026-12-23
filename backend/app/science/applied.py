"""Water treatment, cost and multi-criteria comparison."""
import math

VERSION = "applied-1.0"


def treatment(volume_l: float, species: list[dict], unit_cost_per_kg: float | None = None, reuse_cycles: int = 1,
              capacity_retained_pct: float = 100.0) -> dict:
    """Single-stage batch dose. Each species: name, c0, target, and either langmuir (q_m, K_L) or a measured q at the target."""
    if volume_l <= 0:
        raise ValueError("Treatment volume must be greater than zero.")
    if reuse_cycles < 1 or not 0 < capacity_retained_pct <= 100:
        raise ValueError("Use at least one cycle, and a retained capacity above 0 and up to 100%.")
    rows, w = [], []
    for s in species:
        c0, ct = s["c0_mg_l"], s["target_mg_l"]
        if c0 <= 0 or ct < 0 or ct >= c0:
            raise ValueError(f"{s['name']}: the target must be zero or more and below the initial concentration.")
        if s.get("q_m") and s.get("k_l"):
            if ct == 0:
                raise ValueError(f"{s['name']}: Langmuir predicts zero capacity at a target of zero. Enter an achievable target.")
            q, basis = s["q_m"] * s["k_l"] * ct / (1 + s["k_l"] * ct), "Langmuir capacity at the target concentration"
        elif s.get("q_mg_g"):
            q, basis = s["q_mg_g"], "entered working capacity"
        else:
            raise ValueError(f"{s['name']}: enter Langmuir q_m and K_L, or a working capacity.")
        if q <= 0:
            raise ValueError(f"{s['name']}: capacity must be greater than zero.")
        dose = (c0 - ct) / q
        rows.append({"name": s["name"], "c0_mg_l": c0, "target_mg_l": ct, "removal_pct": (c0 - ct) / c0 * 100, "capacity_mg_g": q,
                     "basis": basis, "dose_g_l": dose, "mass_kg": dose * volume_l / 1000, "removed_g": (c0 - ct) * volume_l / 1000})
    lead = max(rows, key=lambda r: r["dose_g_l"])
    if len(rows) > 1:
        w.append("Each pollutant was sized alone. Species that share sites need more adsorbent than the largest single dose; test the mixture.")
    if lead["dose_g_l"] > 20:
        w.append(f"The dose of {lead['dose_g_l']:.0f} g/L is high for a stirred batch and will be hard to separate.")
    eff = sum((capacity_retained_pct / 100) ** i for i in range(reuse_cycles))
    kg = lead["mass_kg"] / eff
    out = {"rows": rows, "controlling": lead["name"], "dose_g_l": lead["dose_g_l"], "first_charge_kg": lead["mass_kg"],
           "fresh_adsorbent_kg": kg, "warnings": w + ["Laboratory-scale estimate. It is not evidence of performance in a treatment plant."],
           "assumptions": ["Single-stage, well-mixed batch that reaches equilibrium.", "Isotherm measured at the pH, temperature and matrix of the water being treated.",
                           f"{reuse_cycles} use(s); each cycle keeps {capacity_retained_pct:g}% of the previous cycle's capacity."]}
    if unit_cost_per_kg is not None:
        out |= {"adsorbent_cost": kg * unit_cost_per_kg, "cost_per_m3": kg * unit_cost_per_kg / (volume_l / 1000)}
    return out


COST_ITEMS = ["biomass", "drying", "grinding", "pyrolysis", "activation", "labour", "other"]


def cost(batch_costs: dict, energy_kwh: float, energy_price: float, product_kg: float, dose_g_l: float, removed_mg_l: float,
         regeneration_per_kg_cycle: float = 0, disposal_per_kg: float = 0, cycles: int = 1, retained_pct: float = 100, swing_pct: float = 20) -> dict:
    vals = {k: float(batch_costs.get(k) or 0) for k in COST_ITEMS} | {
        "energy_kwh": energy_kwh, "energy_price": energy_price, "product_kg": product_kg, "dose_g_l": dose_g_l, "removed_mg_l": removed_mg_l,
        "regeneration": regeneration_per_kg_cycle, "disposal": disposal_per_kg}
    if any(v < 0 for v in vals.values()):
        raise ValueError("Costs and quantities cannot be negative.")
    for k, n in (("product_kg", "Adsorbent produced"), ("dose_g_l", "Dose"), ("removed_mg_l", "Pollutant removed")):
        if vals[k] <= 0:
            raise ValueError(f"{n} must be greater than zero.")
    if cycles < 1 or not 0 < retained_pct <= 100:
        raise ValueError("Use at least one cycle, and a retained capacity above 0 and up to 100%.")
    uses = sum((retained_pct / 100) ** i for i in range(cycles))

    def model(v):
        prep = (sum(v[k] for k in COST_ITEMS) + v["energy_kwh"] * v["energy_price"]) / v["product_kg"]
        life = prep + v["regeneration"] * (cycles - 1) + v["disposal"]
        litre = life / uses * v["dose_g_l"] / 1000
        return prep, life, litre, litre / (v["removed_mg_l"] / 1000)

    prep, life, litre, gram = model(vals)
    names = {"energy_kwh": "Energy used", "energy_price": "Energy price", "product_kg": "Adsorbent produced", "dose_g_l": "Dose", "removed_mg_l": "Pollutant removed"}
    tornado = []
    for k, v in vals.items():
        if v > 0:
            lo, hi = (model(vals | {k: v * (1 + s * swing_pct / 100)})[3] for s in (-1, 1))
            tornado.append({"input": names.get(k, k.capitalize()), "low": lo, "high": hi, "range": abs(hi - lo)})
    tornado.sort(key=lambda r: -r["range"])
    blank = [k for k in COST_ITEMS if batch_costs.get(k) is None]
    return {"preparation_per_kg": prep, "lifetime_per_kg": life, "per_litre": litre, "per_m3": litre * 1000, "per_gram_removed": gram,
            "energy_per_kg_kwh": energy_kwh / product_kg, "breakdown": {k: vals[k] for k in COST_ITEMS} | {"energy": energy_kwh * energy_price},
            "sensitivity": tornado, "swing_pct": swing_pct,
            "warnings": ([f"Left blank and counted as zero: {', '.join(blank)}."] if blank else []) + ["Bench-scale costs usually overstate unit cost at larger scale and omit capital cost."],
            "assumptions": ["All prices and energy figures are the ones you entered; the app supplies none.",
                            f"{cycles} use(s); each keeps {retained_pct:g}% of the previous cycle's capacity.", "Disposal is charged once per kg of adsorbent."]}


def rank(items: list[dict], criteria: list[dict]) -> dict:
    """Weighted sum of min–max scaled criteria. criteria: [{"key","weight","higher_is_better"}]"""
    total = sum(c["weight"] for c in criteria)
    if total <= 0:
        raise ValueError("Give at least one criterion a weight above zero.")
    used = [c for c in criteria if c["weight"] > 0]
    rows, w = [], []
    for it in items:
        missing = [c["key"] for c in used if it.get(c["key"]) is None]
        parts = {}
        for c in used:
            col = [x[c["key"]] for x in items if x.get(c["key"]) is not None]
            if it.get(c["key"]) is None:
                continue
            span = max(col) - min(col)
            s = 1.0 if span == 0 else (it[c["key"]] - min(col)) / span
            parts[c["key"]] = s if c["higher_is_better"] or span == 0 else 1 - s
        rows.append({"name": it["name"], "label": it.get("label"), "scores": parts, "missing": missing,
                     "score": None if missing else sum(parts[c["key"]] * c["weight"] for c in used) / total})
    if any(r["missing"] for r in rows):
        w.append("Materials with a missing criterion are not scored. The app does not fill gaps with averages.")
    rows.sort(key=lambda r: -math.inf if r["score"] is None else r["score"], reverse=True)
    return {"rows": rows, "warnings": w, "assumptions": ["Scores are relative to this set of materials and change if one is added or removed.", "Weights are your judgement."]}
