"""Fill one account with a demo project. All values are simulated from known equations and labelled so.

    python -m app.seed_demo you@example.org
"""
import sys

import numpy as np
from sqlalchemy import select

from .db import SessionLocal
from .models import (Adsorbent, CalendarItem, Experiment, ExperimentCondition, InventoryItem, Measurement, NotebookEntry, Pollutant, Project, ProjectMember, User, now)


def main(email: str) -> None:
    from datetime import timedelta
    rng = np.random.default_rng(7)
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email.lower()))
        if not u:
            raise SystemExit("Register this account in the app first.")
        p = Project(code="DEMO", title="Demo: Cr(VI) removal by biochar (simulated data)", owner_id=u.id, domain="Environmental biotechnology", principal_investigator="Demo",
                    objective="Explore the app with data generated from known equations. Nothing in this project was measured.", hypothesis="Uptake falls as pH rises.", start_date=now().date() - timedelta(days=30), target_date=now().date() + timedelta(days=120))
        db.add(p)
        db.flush()
        db.add(ProjectMember(project_id=p.id, user_id=u.id, role="owner"))
        s = dict(project_id=p.id, created_by=u.id)
        cr = Pollutant(**s, name="Cr(VI)", chemical_form="as K₂Cr₂O₇", molar_mass_g_mol=51.996)
        ads = [Adsorbent(**s, name=f"Demo biochar {t}", category="Biochar", biomass="Demo biomass", pyrolysis_temp_c=t, surface_area_m2_g=a, property_source="Simulated") for t, a in ((350, 42.0), (450, 118.0), (550, 205.0))]
        db.add_all([cr, *ads])
        db.flush()

        def exp(title, kind, a, status="complete", **c):
            p.experiment_seq += 1
            e = Experiment(**s, code=f"DEMO-{now().year}-{p.experiment_seq:04d}", title=title, kind=kind, status=status, adsorbent_id=a.id, analytical_technique="DPC at 540 nm (simulated)", conditions=ExperimentCondition(pollutant_id=cr.id, volume_ml=50, **c))
            db.add(e)
            db.flush()
            return e

        def add(e, c0, ct, mass=.05, t=None, ph=2.0, temp=25.0, eq=False, rep=1):
            db.add(Measurement(**s, experiment_id=e.id, label="simulated", replicate=rep, c0_mg_l=c0, ct_mg_l=max(ct, 0), volume_l=.05, mass_g=mass, time_min=t, ph=ph, temperature_c=temp, is_equilibrium=eq, original={}, notes="Simulated"))

        for a, qm, kl in zip(ads, (24, 38, 52), (.05, .08, .11)):
            e = exp(f"Isotherm, {a.name}", "initial_concentration", a, ph=2, dosage_g_l=1, temperature_c=25)
            for ce in (.8, 2, 5, 12, 28, 60, 110):
                for r in (1, 2):
                    q = qm * kl * ce / (1 + kl * ce) * (1 + rng.normal(0, .025))
                    add(e, ce + q, ce, eq=True, rep=r)
        e = exp("Contact time", "contact_time", ads[2], ph=2, c0_mg_l=50, dosage_g_l=1, temperature_c=25)
        for t in (0, 2, 5, 10, 20, 40, 60, 90, 120, 180):
            add(e, 50, 50 - 36 * .003 * 36 * t / (1 + .003 * 36 * t) + rng.normal(0, .4 if t else 0), t=t)
        e = exp("Effect of pH", "ph_optimization", ads[2], c0_mg_l=20, dosage_g_l=1, contact_time_min=120, temperature_c=25)
        for ph, r0 in ((2, 94), (3, 83), (4, 69), (6, 44), (8, 27)):
            for r in (1, 2, 3):
                add(e, 20, 20 * (1 - (r0 + rng.normal(0, 1.6)) / 100), t=120, ph=ph, rep=r)
        exp("Reuse over five cycles", "regeneration", ads[2], "planned", ph=2, c0_mg_l=20, dosage_g_l=1)
        d = now().date()
        db.add_all([CalendarItem(**s, title="Order diphenylcarbazide", due_date=d + timedelta(days=3)), CalendarItem(**s, title="Finish isotherm set", kind="milestone", due_date=d + timedelta(days=12)),
                    InventoryItem(**s, name="Potassium dichromate", cas_number="7778-50-9", quantity=85, unit="g", reorder_level=20, location="Oxidiser cabinet", hazards="Toxic, carcinogenic, oxidiser"),
                    InventoryItem(**s, name="1,5-Diphenylcarbazide", cas_number="140-22-7", quantity=4, unit="g", reorder_level=5, location="Refrigerator"),
                    NotebookEntry(**s, entry_date=d, title="Demo entry", body="This project holds simulated data only.", category="activity")])
        db.commit()
        print("Demo project created. Choose the data type 'Simulated' when you analyse it.")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
