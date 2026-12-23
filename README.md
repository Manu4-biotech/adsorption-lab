# Adsorption Lab

A research application for adsorption studies: plan experiments, record raw data, fit isotherms and kinetics, run statistics, train and validate models, and draft reports.

- `frontend/`: Next.js, React, TypeScript, Tailwind, Plotly
- `backend/`: FastAPI, SQLAlchemy, SciPy, scikit-learn, XGBoost, CatBoost, SHAP
- `streamlit_app.py`, `lab_ui/`: the Streamlit version, using the same backend
- `e2e/`: browser tests of the whole workflow
- `docs/`: [user guide](docs/USER_GUIDE.md), [equations](docs/EQUATIONS.md), [database](docs/DATABASE.md), [API](docs/API.md), [deployment](docs/DEPLOYMENT.md), [feature checklist](docs/CHECKLIST.md)
- `design/`: images of the main screens. The colours, type and components are in the Figma file *Adsorption Lab – App design*.

## Easiest: Streamlit

Runs free on Streamlit Community Cloud, with nothing to install. See [docs/STREAMLIT.md](docs/STREAMLIT.md).

The sections below are for the full web version in `frontend/`.

## Run with Docker

Needs Docker Desktop, or Docker Engine with Compose.

1. Copy `.env.example` to `.env`. Fill in `SECRET_KEY` (at least 32 characters) and `POSTGRES_PASSWORD` (letters and digits only).
2. Run `docker compose up --build`. The first build downloads a lot and can take several minutes.
3. Open http://localhost:3000 and create an account. **The first account becomes the administrator.**

Optional demo project with simulated data:

```
docker compose exec api python -m app.seed_demo you@example.org
```

The Compose file has been checked for validity, but the images have not been built: the environment this was developed in cannot reach Docker Hub.

## Run without Docker

Needs Python 3.13, Node 22 and PostgreSQL 16. This is the setup the tests ran on.

```
# database
createuser adslab --pwprompt        # password: adslab
createdb adslab -O adslab

# API (terminal 1)
cd backend
python -m venv .venv
source .venv/bin/activate           # Windows: .venv\Scripts\activate
pip install -r requirements.txt
echo "SECRET_KEY=put-at-least-32-random-characters-here" > .env
alembic upgrade head
uvicorn app.main:app --port 8000

# training worker (terminal 2, same folder and environment)
python -m app.services.training

# web (terminal 3)
cd frontend
npm ci
npm run dev
```

Without the worker, training runs stay queued.

## Tests

```
createdb adslab_test -O adslab      # wiped on every run
cd backend && pytest                # science, API, security, data integrity
cd frontend && npm test && npm run typecheck
pip install playwright && playwright install chromium
pytest e2e                          # needs the three processes above
```

## Change the look

Colours and fonts are defined once, at the top of `frontend/src/app/globals.css`.
