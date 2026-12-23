import hashlib
import json
import math
import uuid
from datetime import date, datetime

import numpy as np
from fastapi import HTTPException
from sqlalchemy import inspect

from .models import AuditLog


def clean(v):
    """Make a value JSON-safe: numpy to Python, NaN and infinity to null."""
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [clean(x) for x in v]
    if isinstance(v, np.ndarray):
        return clean(v.tolist())
    if isinstance(v, np.generic):
        v = v.item()
    if isinstance(v, float) and not math.isfinite(v):
        return None
    if isinstance(v, (uuid.UUID, datetime, date)):
        return v.isoformat() if hasattr(v, "isoformat") else str(v)
    return v


def to_dict(obj, exclude=()) -> dict:
    return {c.key: clean(getattr(obj, c.key)) for c in inspect(obj).mapper.column_attrs if c.key not in exclude}


def audit(db, user, project_id, action: str, entity: str, entity_id="", **detail) -> None:
    db.add(AuditLog(user_id=user.id if user else None, project_id=project_id, action=action, entity=entity,
                    entity_id=str(entity_id), detail=clean(detail)))


def digest(obj) -> str:
    return hashlib.sha256(json.dumps(clean(obj), sort_keys=True).encode()).hexdigest()


def get_scoped(db, model, pid, id_, name="Record"):
    """Fetch a row only if it belongs to this project."""
    obj = db.get(model, id_) if id_ else None
    if not obj or obj.project_id != pid:
        raise HTTPException(404, f"{name} not found in this project.")
    return obj
