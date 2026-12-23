"""Drives the real app in Chromium: register, plan, record, analyse, train, predict, validate, report.

Needs the API, the training worker and the web server running. BASE_URL defaults to http://localhost:3000.
"""
import os
import re
import uuid

import numpy as np
import pandas as pd
import pytest
from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("BASE_URL", "http://localhost:3000")
PAGES = ["/", "/projects", "/literature", "/experiments", "/calendar", "/inventory", "/data", "/notebook", "/characterization", "/calculator", "/isotherms", "/kinetics", "/thermodynamics", "/statistics", "/ml-studio",
         "/prediction", "/validation", "/materials", "/treatment", "/cost", "/assistant", "/reports", "/settings"]


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_context(viewport={"width": 1360, "height": 900}, accept_downloads=True).new_page()
        pg.set_default_timeout(20000)
        pg.errors = []
        pg.on("pageerror", lambda e: pg.errors.append(str(e)))
        pg.on("response", lambda r: pg.errors.append(f"{r.status} {r.url}") if r.status >= 500 else None)
        yield pg
        b.close()


def go(page, path, heading=None):
    page.goto(BASE + path)
    if heading:
        expect(page.get_by_role("heading", level=1, name=heading)).to_be_visible()


def test_01_register_and_create_a_project(page):
    go(page, "/")
    expect(page).to_have_url(re.compile("/login"))
    page.get_by_role("button", name="Create an account").click()
    page.get_by_role("button", name="Create account").click()
    expect(page.get_by_text("Email is required.")).to_be_visible()
    page.get_by_label("Full name").fill("Test Researcher")
    page.get_by_label("Email").fill(f"e2e-{uuid.uuid4().hex[:8]}@example.org")
    page.get_by_label("Password").fill("a long password")
    page.get_by_role("button", name="Create account").click()
    page.get_by_role("link", name="Create a project").click()
    page.get_by_label("Project title").fill("E2E chromium study")
    page.get_by_label("Short code").fill("E2E")
    page.get_by_role("button", name="Create project").click()
    expect(page.get_by_role("heading", level=1, name="E2E chromium study")).to_be_visible()


def test_02_design_an_experiment(page):
    go(page, "/experiments", "Experiment designer")
    page.get_by_role("tab", name="Pollutants and adsorbents").click()
    page.get_by_role("button", name="Add pollutant").click()
    page.get_by_label("Name").fill("Cr(VI)")
    page.get_by_role("dialog").get_by_role("button", name="Add pollutant").click()
    expect(page.get_by_role("cell", name="Cr(VI)")).to_be_visible()
    page.get_by_role("button", name="Add adsorbent").click()
    page.get_by_label("Name").fill("Test biochar")
    page.get_by_role("dialog").get_by_role("button", name="Add adsorbent").click()
    expect(page.get_by_role("cell", name="Test biochar")).to_be_visible()
    page.get_by_role("tab", name="Experiments").click()
    page.get_by_role("button", name="New experiment").click()
    page.get_by_label("Title").fill("Isotherm at pH 2")
    page.get_by_label("Adsorbent", exact=True).select_option(label="Test biochar")
    page.get_by_label("Pollutant", exact=True).select_option(label="Cr(VI)")
    page.get_by_label("pH", exact=True).fill("20")
    page.get_by_role("button", name="Create", exact=True).click()
    expect(page.get_by_text("Must be 14 or less.")).to_be_visible()
    page.get_by_label("pH", exact=True).fill("2")
    page.get_by_label("Adsorbent dose").fill("1")
    page.get_by_label("Solution volume").fill("50")
    page.get_by_role("button", name="Create", exact=True).click()
    expect(page.get_by_text(re.compile(r"E2E-\d{4}-0001"))).to_be_visible()


def test_03_enter_measurements(page):
    go(page, "/data", "Experimental database")
    page.get_by_role("button", name="Enter data").click()
    for i, ce in enumerate((1, 5, 20)):
        page.get_by_label(f"C₀, row {i + 1}").fill(f"{ce + 50 * .08 * ce / (1 + .08 * ce):.4f}")
        page.get_by_label(f"Cₜ or Cₑ, row {i + 1}").fill(str(ce))
    page.get_by_label("These points are at equilibrium").check()
    page.get_by_role("button", name="Save measurements").click()
    expect(page.get_by_role("cell", name="Yes")).to_have_count(3)


def test_04_import_a_file(page, tmp_path):
    ce = np.array([2, 10, 45, 90, 150.0])
    f = tmp_path / "run2.csv"
    pd.DataFrame({"C0 (mg/L)": ce + 50 * .08 * ce / (1 + .08 * ce), "Ce (mg/L)": ce}).to_csv(f, index=False)
    page.get_by_role("tab", name="Import a file").click()
    page.get_by_label("CSV or Excel file").set_input_files(str(f))
    page.get_by_label("These points are at equilibrium").check()
    page.get_by_role("button", name="Check rows").click()
    expect(page.get_by_text("5 of 5 rows are ready to import.")).to_be_visible()
    page.get_by_role("button", name="Import 5 rows").click()
    expect(page.get_by_role("cell", name="Yes")).to_have_count(8)


def test_05_fit_isotherms(page):
    go(page, "/isotherms", "Adsorption isotherms")
    page.get_by_role("checkbox", name=re.compile("Isotherm at pH 2")).check()
    page.get_by_role("button", name="Fit 3 models").click()
    expect(page.get_by_role("heading", name="Model comparison")).to_be_visible()
    row = page.get_by_role("row", name=re.compile(r"Langmuir q_?m"))
    assert abs(float(row.get_by_role("cell").nth(2).inner_text()) - 50) < .1
    expect(page.locator(".js-plotly-plot .scatterlayer .trace").first).to_be_visible()


def test_06_calculator(page):
    go(page, "/calculator", "Adsorption calculator")
    for label, v in (("Initial concentration, C₀", "100"), ("Equilibrium concentration, Cₑ", "20"), ("Solution volume, V", "50"), ("Adsorbent mass, m", "0.1")):
        page.get_by_label(label).fill(v)
    page.get_by_role("button", name="Calculate").click()
    expect(page.get_by_text("40 mg/g")).to_be_visible()
    page.get_by_label("Adsorbent mass, m").fill("0")
    page.get_by_role("button", name="Calculate").click()
    expect(page.get_by_role("main").get_by_role("alert")).to_contain_text("greater than zero")


def test_07_train_predict_validate(page, tmp_path):
    g = np.random.default_rng(1)
    n = 80
    d = pd.DataFrame({"paper": [f"P{i}" for i in g.integers(0, 14, n)], "ph": g.uniform(2, 8, n).round(2), "dosage_g_l": g.uniform(.5, 5, n).round(2), "c0_mg_l": g.uniform(5, 100, n).round(1)})
    d["removal_pct"] = (90 - 8 * (d.ph - 2) + 3 * d.dosage_g_l - .2 * d.c0_mg_l + g.normal(0, 2, n)).clip(0, 100)
    f = tmp_path / "training.csv"
    d.to_csv(f, index=False)
    go(page, "/ml-studio", "Machine learning studio")
    page.get_by_label("Dataset file").set_input_files(str(f))
    page.get_by_role("button", name="Upload dataset").click()
    page.get_by_role("button", name="Approve").click()
    page.get_by_role("tab", name="Train").click()
    page.get_by_role("button", name="Train 3 models").click()
    expect(page.get_by_text("done", exact=True)).to_be_visible(timeout=90000)
    page.get_by_role("tab", name="Models (3)").click()
    page.get_by_role("link", name="Predict", exact=True).click()
    page.get_by_label("pH", exact=True).fill("12")
    expect(page.get_by_text(re.compile("Outside the training range"))).to_be_visible()
    page.get_by_label("pH", exact=True).fill("3")
    page.get_by_label("Dose (g/L)").fill("2")
    page.get_by_label("Initial concentration (mg/L)").fill("40")
    page.get_by_role("button", name="Predict", exact=True).click()
    expect(page.get_by_text(re.compile("90% interval"))).to_be_visible()
    page.get_by_role("button", name="Save predictions").click()
    page.get_by_role("link", name="Go to validation").click()
    page.get_by_role("button", name="Create experiment").click()
    page.get_by_label("Solution volume (mL)").fill("50")
    page.get_by_role("dialog").get_by_role("button", name="Create experiment").click()
    page.get_by_role("button", name="Compare with data").click()
    expect(page.get_by_text(re.compile("no usable experimental measurements"))).to_be_visible()
    go(page, "/data", "Experimental database")
    page.get_by_role("tab", name="Enter data").click()
    sel = page.get_by_role("main").get_by_label("Experiment", exact=True)
    sel.select_option(value=sel.locator("option", has_text="Validation of").get_attribute("value"))
    for i, ct in enumerate((8, 8.5, 7.6)):
        page.get_by_label(f"Cₜ or Cₑ, row {i + 1}").fill(str(ct))
    page.get_by_role("button", name="Save measurements").click()
    expect(page.get_by_role("cell", name="80", exact=True)).to_be_visible()
    go(page, "/validation", "Experimental validation")
    page.get_by_role("button", name="Compare with data").click()
    expect(page.get_by_text("Needs review")).to_be_visible()
    page.get_by_role("button", name="Review", exact=True).click()
    page.get_by_label("Your judgement").select_option("validated")
    page.get_by_label("Reason").fill("Observed value is close to the prediction")
    page.get_by_role("button", name="Save review").click()
    expect(page.get_by_text("Validated", exact=True)).to_be_visible()


def test_08_report_exports(page):
    go(page, "/reports", "Reports and thesis")
    page.get_by_role("main").get_by_label("Title").fill("E2E results")
    page.get_by_role("button", name="Create draft").click()
    expect(page.get_by_text(re.compile("Langmuir")).first).to_be_visible()
    for name, ext in (("Word", "docx"), ("PDF", "pdf"), ("PowerPoint", "pptx"), ("Excel tables", "xlsx")):
        with page.expect_download() as dl:
            page.get_by_role("button", name=name, exact=True).click()
        assert dl.value.suggested_filename.endswith(ext) and os.path.getsize(dl.value.path()) > 3000


@pytest.mark.parametrize("width", [1360, 390])
def test_09_every_page_loads_and_fits_the_screen(page, width):
    page.set_viewport_size({"width": width, "height": 860})
    for path in PAGES:
        go(page, path)
        expect(page.get_by_role("heading", level=1)).to_be_visible()
        page.wait_for_load_state("networkidle")
        over = page.evaluate("document.documentElement.scrollWidth - innerWidth")
        assert over <= 0, f"{path} is {over}px too wide at {width}px"
        assert not page.get_by_text("Try again").count(), path
        if os.environ.get("SHOTS"):
            page.screenshot(path=f"{os.environ['SHOTS']}/{width}{path.replace('/', '_')}.png", full_page=True)


def test_10_mobile_menu_and_sign_out(page):
    go(page, "/")
    page.get_by_role("button", name="Open menu").click()
    page.get_by_role("dialog").get_by_role("link", name="Kinetics").click()
    expect(page.get_by_role("heading", level=1, name="Adsorption kinetics")).to_be_visible()
    go(page, "/settings")
    page.get_by_role("button", name="Sign out").click()
    expect(page).to_have_url(re.compile("/login"))
    assert page.errors == []
