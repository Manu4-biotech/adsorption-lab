"""Training queue. Runs are rows in training_runs; the worker claims one at a time with SKIP LOCKED."""
import hashlib
import io
import time
import traceback

import joblib
from sqlalchemy import func, select

from ..db import SessionLocal
from ..ml import engine
from ..models import MLDataset, MLModel, Notification, TrainingRun, UploadedFile, now
from ..util import clean
from .frames import read_table
from .storage import storage


def load_dataset(db, ds: MLDataset):
    f = db.get(UploadedFile, ds.file_id)
    data = storage().get(f.storage_key)
    if hashlib.sha256(data).hexdigest() != f.sha256:
        raise RuntimeError("The stored dataset file has changed since it was registered.")
    return read_table(data, "." + f.storage_key.rsplit(".", 1)[-1])[0]


def load_bundle(m: MLModel) -> dict:
    data = storage().get(m.storage_key)
    # Only files this server wrote are unpickled, and only if unchanged.
    if hashlib.sha256(data).hexdigest() != m.sha256:
        raise RuntimeError("The stored model file failed its integrity check.")
    return joblib.load(io.BytesIO(data))


def process_one() -> bool:
    with SessionLocal() as db:
        run = db.scalar(select(TrainingRun).where(TrainingRun.status == "queued").order_by(TrainingRun.created_at).limit(1).with_for_update(skip_locked=True))
        if not run:
            return False
        run.status, run.started_at = "running", now()
        db.commit()
        rid = run.id
        try:
            ds = db.get(MLDataset, run.dataset_id)
            res = engine.train(load_dataset(db, ds), run.config)
            for r in res["models"]:
                buf = io.BytesIO()
                joblib.dump(r["bundle"], buf)
                data = buf.getvalue()
                v = db.scalar(select(func.coalesce(func.max(MLModel.version), 0)).where(MLModel.project_id == run.project_id, MLModel.algorithm == r["algorithm"], MLModel.target == run.config["target"]))
                db.add(MLModel(project_id=run.project_id, created_by=run.created_by, run_id=run.id, dataset_id=ds.id, algorithm=r["algorithm"], version=v + 1, target=run.config["target"],
                               features=res["features"], config=clean(r["config"]), metrics=clean(r["metrics"]), diagnostics=clean(r["diagnostics"]), domain=clean(res["domain"]),
                               warnings=res["warnings"] + r["warnings"], storage_key=storage().put(data, ".joblib"), sha256=hashlib.sha256(data).hexdigest()))
                db.flush()
            run.status, run.warnings, msg = "done", res["warnings"], f"Training finished: {len(res['models'])} model(s) for {run.config['target']}."
        except Exception as e:
            db.rollback()
            run = db.get(TrainingRun, rid)
            run.status, run.error = "failed", str(e) if isinstance(e, (ValueError, RuntimeError)) else "Training failed unexpectedly. The worker log has details."
            msg = f"Training failed: {run.error}"
            if not isinstance(e, ValueError):
                traceback.print_exc()
        run.finished_at = now()
        if run.created_by:
            db.add(Notification(user_id=run.created_by, project_id=run.project_id, message=msg[:500], href="/ml-studio"))
        db.commit()
        return True


def recover() -> None:
    """Runs left 'running' by a stopped worker go back to the queue. Safe with one worker."""
    with SessionLocal() as db:
        for r in db.scalars(select(TrainingRun).where(TrainingRun.status == "running")):
            r.status = "queued"
        db.commit()


def main() -> None:
    recover()
    print("Training worker ready.", flush=True)
    while True:
        try:
            busy = process_one()
        except Exception:
            traceback.print_exc()
            busy = False
        if not busy:
            time.sleep(2)


if __name__ == "__main__":
    main()
