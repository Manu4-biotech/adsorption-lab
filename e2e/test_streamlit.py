"""Drives the Streamlit app at phone size: demo, fit, statistics, raw data, training, prediction, validation, report.

    STREAMLIT_URL=http://localhost:8501 pytest e2e/test_streamlit.py
"""
import os
import re

import numpy as np
import pandas as pd
import pytest
from playwright.sync_api import expect, sync_playwright

URL = os.environ.get("STREAMLIT_URL")
pytestmark = pytest.mark.skipif(not URL, reason="STREAMLIT_URL is not set")
SHOTS = os.environ.get("SHOTS")


@pytest.fixture(scope="module")
def g():
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_context(**p.devices["Pixel 7"], accept_downloads=True).new_page()
        pg.set_default_timeout(45000)
        expect.set_options(timeout=45000)
        yield pg
        b.close()


def settle(g):
    g.wait_for_timeout(500)
    g.get_by_test_id("stStatusWidget").wait_for(state="hidden")
    g.wait_for_timeout(300)
    assert not g.get_by_test_id("stException").count(), g.get_by_test_id("stException").first.inner_text()


def shot(g, n):
    if SHOTS:
        g.screenshot(path=f"{SHOTS}/{n}.png")


def go(g, name):
    link = g.get_by_test_id("stSidebarNav").get_by_role("link", name=name, exact=True)
    box = link.bounding_box()
    if not box or box["x"] < 0:  # on a phone the menu is folded away
        g.get_by_test_id("stExpandSidebarButton").click()
        g.wait_for_timeout(600)
    link.click()
    t = {"Isotherms": "Adsorption isotherms", "Kinetics": "Adsorption kinetics", "Statistics": "Statistical analysis", "Prediction": "Adsorption prediction", "Characterization": "Adsorbent characterization", "Water treatment": "Water treatment analysis"}.get(name, name)
    expect(g.get_by_role("heading", name=t, exact=True).first).to_be_visible()
    settle(g)


def tab(g, name):
    g.get_by_role("tab", name=name).click()
    g.wait_for_timeout(400)


def press(g, name):
    g.get_by_role("button", name=name).first.click()
    settle(g)


def first_row(g):
    """Tap the checkbox of the first row, as a finger would."""
    g.get_by_test_id("stDataFrame").first.locator(".dvn-scroller").first.tap(position={"x": 18, "y": 52})
    settle(g)


def test_demo_and_dashboard(g):
    g.goto(URL)
    g.get_by_role("button", name="Try it with demo data").click()
    expect(g.get_by_role("heading", name=re.compile("Demo: Cr"))).to_be_visible()
    settle(g)
    shot(g, "ph_dash")


def test_isotherm_fit(g):
    go(g, "Adsorption calculator")
    for l, v in (("Initial concentration", "100"), ("Equilibrium concentration", "20"), ("Solution volume", "50"), ("Adsorbent mass", "0.1")):
        g.get_by_role("spinbutton", name=re.compile(l)).fill(v)
    press(g, "Calculate")
    expect(g.get_by_text("40 mg/g")).to_be_visible()
    go(g, "Isotherms")
    press(g, re.compile("biochar 550"))
    press(g, "Fit models")
    expect(g.get_by_role("heading", name="Model comparison")).to_be_visible()
    expect(g.locator(".js-plotly-plot").first).to_be_visible()
    g.wait_for_timeout(1200)
    g.locator(".js-plotly-plot").first.scroll_into_view_if_needed()
    shot(g, "ph_iso")
    assert g.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_kinetics_and_statistics(g):
    go(g, "Kinetics")
    press(g, re.compile("Contact time"))
    press(g, "Fit models")
    expect(g.get_by_role("heading", name="Model comparison")).to_be_visible()
    go(g, "Statistics")
    press(g, re.compile("Effect of pH"))
    press(g, "Run analysis")
    expect(g.get_by_text("Pairwise comparisons")).to_be_visible()
    expect(g.get_by_text("< 0.001").first).to_be_visible()


def test_import_data(g, tmp_path):
    go(g, "Experimental database")
    tab(g, "Import a file")
    f = tmp_path / "run.csv"
    pd.DataFrame({"C0 (mg/L)": [20, 20, 20], "Ct (mg/L)": [2, 2.2, "x"]}).to_csv(f, index=False)
    g.locator('input[type="file"]').last.set_input_files(str(f))
    expect(g.get_by_text("2 of 3 rows are ready to import.")).to_be_visible()
    expect(g.get_by_text("Row 4 will not be imported")).to_be_visible()
    press(g, "Import 2 rows")
    expect(g.get_by_text("Imported 2 rows.")).to_be_visible()


def test_train_predict_validate(g, tmp_path):
    r, n = np.random.default_rng(1), 80
    d = pd.DataFrame({"paper": [f"P{i}" for i in r.integers(0, 14, n)], "ph": r.uniform(2, 8, n).round(2), "dosage_g_l": r.uniform(.5, 5, n).round(2), "c0_mg_l": r.uniform(5, 100, n).round(1)})
    d["removal_pct"] = (90 - 8 * (d.ph - 2) + 3 * d.dosage_g_l - .2 * d.c0_mg_l + r.normal(0, 2, n)).clip(0, 100)
    f = tmp_path / "training.csv"
    d.to_csv(f, index=False)
    go(g, "Machine learning studio")
    g.locator('input[type="file"]').first.set_input_files(str(f))
    expect(g.get_by_text("training.csv").first).to_be_visible()
    settle(g)
    press(g, "Upload dataset")
    expect(g.get_by_text("Dataset uploaded.")).to_be_visible()
    first_row(g)
    press(g, re.compile("^Approve training"))
    expect(g.get_by_text("Approved.")).to_be_visible()
    tab(g, "Train")
    press(g, "Train 3 models")
    tab(g, "Models")
    expect(g.get_by_text("Always guessing the training average")).to_be_visible(timeout=120000)
    go(g, "Prediction")
    for l, v in (("pH", "3"), ("Dose", "2"), ("Initial concentration", "40")):
        g.get_by_role("spinbutton", name=re.compile(l)).fill(v)
        g.keyboard.press("Tab")
        settle(g)
    press(g, "Predict")
    expect(g.get_by_text(re.compile(r"90% interval \d"))).to_be_visible()
    shot(g, "ph_pred")
    press(g, "Save predictions")
    expect(g.get_by_text("Saved. Test them")).to_be_visible()
    go(g, "Experimental validation")
    first_row(g)
    g.get_by_role("spinbutton", name=re.compile("Solution volume")).fill("50")
    press(g, "Create the validation experiment")
    expect(g.get_by_text(re.compile("Created DEMO"))).to_be_visible()


def test_report_download(g):
    go(g, "Reports and thesis")
    g.get_by_label("Title").first.fill("Phone report")
    g.keyboard.press("Tab")
    settle(g)
    press(g, "Create draft")
    expect(g.get_by_text("Export the saved version")).to_be_visible()
    for n in ("Word", "PDF", "PowerPoint"):
        with g.expect_download() as dl:
            g.get_by_role("button", name=n, exact=True).click()
        assert os.path.getsize(dl.value.path()) > 5000


def test_every_page_fits_the_phone(g):
    for n in ("Research projects", "Literature library", "Experiment designer", "Research calendar", "Chemical inventory", "Lab notebook", "Characterization", "Thermodynamics", "Material comparison", "Water treatment", "Cost and sustainability", "Research assistant", "Settings"):
        go(g, n)
        assert g.evaluate("document.documentElement.scrollWidth <= innerWidth"), n
