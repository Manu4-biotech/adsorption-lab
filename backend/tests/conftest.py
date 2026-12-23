"""Tests run against a real PostgreSQL database, built by the real migrations."""
import os
import tempfile

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://adslab:adslab@localhost:5432/adslab_test")
os.environ["SECRET_KEY"] = "test-key-" + "x" * 40
os.environ["STORAGE_DIR"] = tempfile.mkdtemp()
os.environ["ENVIRONMENT"] = "test"
os.environ["ANTHROPIC_API_KEY"] = ""

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402
from app.security import limiter  # noqa: E402

assert engine.url.database.endswith("_test"), "Refusing to reset a database whose name does not end in _test"
HEAD = {"X-Requested-With": "adsorption-lab"}


@pytest.fixture(scope="session", autouse=True)
def database():
    with engine.begin() as c:
        c.execute(text("drop schema public cascade; create schema public"))
    command.upgrade(Config("alembic.ini"), "head")


@pytest.fixture(autouse=True)
def fresh_limits():
    limiter.hits.clear()


_n = 0


def new_client(name="Asha"):
    global _n
    _n += 1
    c = TestClient(app, headers=HEAD)
    c.email = f"{name.lower()}{_n}@example.org"
    r = c.post("/api/auth/register", json={"email": c.email, "name": name, "password": "long enough password"})
    assert r.status_code == 201, r.text
    return c


@pytest.fixture
def user():
    return new_client()


@pytest.fixture
def project(user):
    r = user.post("/api/projects", json={"title": "Chromium Removal by Biochar", "objective": "Test"})
    assert r.status_code == 201, r.text
    return f"/api/projects/{r.json()['id']}"


@pytest.fixture
def setup(user, project):
    """A project with a pollutant, an adsorbent and one experiment."""
    pol = user.post(project + "/pollutants", json={"name": "Cr(VI)", "molar_mass_g_mol": 51.996}).json()
    ads = user.post(project + "/adsorbents", json={"name": "Agave biochar", "biomass": "Agave"}).json()
    e = user.post(project + "/experiments", json={"title": "Isotherm", "adsorbent_id": ads["id"], "conditions": {"pollutant_id": pol["id"], "volume_ml": 50, "dosage_g_l": 1, "ph": 2, "temperature_c": 25}})
    assert e.status_code == 201, e.text
    return {"pol": pol, "ads": ads, "exp": e.json()}


def ok(r, code=None):
    assert (r.status_code == code) if code else r.status_code < 300, f"{r.status_code} {r.text}"
    return r.json() if r.content else None
