"""Adsorption Lab for Streamlit. The tested API in backend/ runs inside this process; this file starts it and draws the menu."""
import streamlit as st

st.set_page_config(page_title="Adsorption Lab", page_icon="frontend/public/icon.svg", layout="wide")

from lab_ui import boot  # noqa: E402

try:
    mode = boot.start()
except Exception as e:  # the cause goes to the log; database addresses hold a password
    print("Start-up failed:", type(e).__name__, flush=True)
    st.error("The app could not reach its database. Check `DATABASE_URL` in the app's secrets, then reboot the app from Manage app.")
    st.stop()

from lab_ui import analyse, apply, core, model, plan, record  # noqa: E402

if "user" not in st.session_state:
    core.sign_in(mode)
    st.stop()

core.sidebar(mode)
if not core.project():
    nav = st.navigation([st.Page(plan.projects, title="Research projects", icon=":material/folder:", default=True), st.Page(apply.settings, title="Settings", icon=":material/settings:")])
else:
    P = st.Page
    nav = st.navigation({
        "": [P(plan.dashboard, title="Dashboard", icon=":material/dashboard:", default=True), P(plan.projects, title="Research projects", icon=":material/folder:")],
        "Plan": [P(plan.literature, title="Literature library", icon=":material/menu_book:"), P(plan.experiments, title="Experiment designer", icon=":material/science:"), P(plan.calendar, title="Research calendar", icon=":material/calendar_month:"), P(plan.inventory, title="Chemical inventory", icon=":material/inventory_2:")],
        "Record": [P(record.data, title="Experimental database", icon=":material/database:"), P(record.notebook, title="Lab notebook", icon=":material/edit_note:"), P(record.characterization, title="Characterization", icon=":material/biotech:")],
        "Analyse": [P(analyse.calculator, title="Adsorption calculator", icon=":material/calculate:"), P(analyse.isotherms, title="Isotherms", icon=":material/show_chart:"), P(analyse.kinetics, title="Kinetics", icon=":material/timer:"), P(analyse.thermodynamics, title="Thermodynamics", icon=":material/thermostat:"), P(analyse.statistics, title="Statistics", icon=":material/functions:")],
        "Model": [P(model.studio, title="Machine learning studio", icon=":material/model_training:"), P(model.prediction, title="Prediction", icon=":material/online_prediction:"), P(model.validation, title="Experimental validation", icon=":material/fact_check:")],
        "Apply": [P(apply.materials, title="Material comparison", icon=":material/balance:"), P(apply.treatment, title="Water treatment", icon=":material/water_drop:"), P(apply.cost, title="Cost and sustainability", icon=":material/payments:")],
        "Write": [P(apply.assistant, title="Research assistant", icon=":material/forum:"), P(apply.reports, title="Reports and thesis", icon=":material/description:"), P(apply.settings, title="Settings", icon=":material/settings:")],
    }, expanded=True)
nav.run()
