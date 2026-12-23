"""Start-up: settings, database, migrations and the training queue."""
import glob
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
_lock = threading.Lock()


def _secret(name: str) -> str:
    try:
        v = st.secrets.get(name, "")
    except Exception:  # no secrets file at all
        v = ""
    return str(v or os.environ.get(name, "")).strip()


def _temporary_database() -> str:
    """A private PostgreSQL on this machine. It disappears when the app restarts."""
    exe = shutil.which("initdb")
    found = [str(Path(exe).resolve().parent)] if exe else []
    found += sorted(glob.glob("/usr/lib/postgresql/*/bin"), reverse=True)
    bin_ = next((p for p in found if os.path.exists(p + "/pg_ctl") and os.path.exists(p + "/initdb")), None)
    if not bin_:
        raise RuntimeError("PostgreSQL is not installed. Set DATABASE_URL, or add postgresql to packages.txt.")
    d = tempfile.mkdtemp(prefix="lab")
    subprocess.run([f"{bin_}/initdb", "-D", d + "/db", "-U", "lab", "--auth=trust", "-E", "UTF8", "--locale=C"], check=True, capture_output=True)
    # Unix socket only (no network port), with small memory settings.
    subprocess.run([f"{bin_}/pg_ctl", "-D", d + "/db", "-w", "-l", d + "/log", "-o", f"-k {d} -c listen_addresses='' -c shared_buffers=32MB -c max_connections=30 -c fsync=off", "start"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return f"postgresql+psycopg://lab@/postgres?host={d}"


@st.cache_resource(show_spinner="Starting Adsorption Lab. The first start takes about a minute…")
def start() -> str:
    """Returns 'saved' when a permanent database is configured, otherwise 'trial'."""
    url = _secret("DATABASE_URL")
    mode = "saved" if url else "trial"
    os.environ.update(DATABASE_URL=url or _temporary_database(), SECRET_KEY=secrets.token_urlsafe(48), ENVIRONMENT="production", STORAGE="database", MAX_UPLOAD_MB="25",
                      SIGNUP_CODE=_secret("SIGNUP_CODE"), ANTHROPIC_API_KEY=_secret("ANTHROPIC_API_KEY"), ANTHROPIC_MODEL=_secret("ANTHROPIC_MODEL") or "claude-sonnet-5-6", MPLCONFIGDIR=tempfile.mkdtemp())
    if str(ROOT / "backend") not in sys.path:
        sys.path.insert(0, str(ROOT / "backend"))
    from alembic import command
    from alembic.config import Config
    c = Config()
    c.set_main_option("script_location", str(ROOT / "backend" / "migrations"))
    command.upgrade(c, "head")
    from app.services import training
    training.recover()
    train()
    return mode


def train() -> None:
    """Work through queued training runs in the background, one at a time, then stop."""
    def work():
        from app.services import training
        with _lock:
            while training.process_one():
                pass
    threading.Thread(target=work, daemon=True).start()
