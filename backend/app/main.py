import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from .config import get_settings
from .db import engine
from .routers import analysis, auth, experiments, files, literature, measurements, ml, projects, records

log = logging.getLogger("adslab")
app = FastAPI(title="Adsorption Lab API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()], allow_credentials=True, allow_methods=["*"], allow_headers=["Content-Type", "X-Requested-With"])


@app.middleware("http")
async def guard(request: Request, call_next):
    # Browsers cannot add this header across sites without CORS approval, which blocks forged requests.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "adsorption-lab":
        return JSONResponse({"detail": "Missing request header X-Requested-With."}, 403)
    try:
        r = await call_next(request)
    except Exception:
        ref = uuid.uuid4().hex[:8]
        log.exception("Unhandled error %s on %s %s", ref, request.method, request.url.path)
        return JSONResponse({"detail": f"Something went wrong on the server. Reference {ref}."}, 500)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "same-origin"
    if not request.url.path.startswith("/api/docs"):
        r.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    return r


@app.exception_handler(RequestValidationError)
async def invalid(_: Request, e: RequestValidationError):
    items = [{"field": ".".join(str(x) for x in i["loc"][1:]), "message": i["msg"].removeprefix("Value error, ")} for i in e.errors()]
    return JSONResponse({"detail": "; ".join(f"{i['field']}: {i['message']}" if i["field"] else i["message"] for i in items), "errors": items}, 422)


@app.exception_handler(ValueError)
async def scientific(_: Request, e: ValueError):
    """Scientific code raises ValueError with a message written for the user."""
    return JSONResponse({"detail": str(e)}, 422)


@app.exception_handler(RuntimeError)
async def upstream(_: Request, e: RuntimeError):
    return JSONResponse({"detail": str(e)}, 502)


@app.get("/api/health", tags=["health"])
def health():
    with engine.connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok"}


for r in [auth.router, projects.router, *records.routers, files.router, experiments.router, measurements.router, measurements.imports, analysis.meta, analysis.router, ml.meta, ml.router, literature.router, *literature.records]:
    app.include_router(r, prefix="/api")
