import logging

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlalchemy import select

from src.business.profile import PROFILE
from src.business.remeasure import normalize
from src.config.settings import Session, redis
from src.constants.workflow import Stage
from src.models.run import Run
from src.schemas.resources import run_view
from src.services import datasets, presses
from src.services.audit import record

WAKE_KEY = "workbench:wake"
logger = logging.getLogger(__name__)


def require(db, run_id):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "计算单不存在。")
    return run


def list_runs():
    with Session() as db:
        return [run_view(run) for run in db.scalars(select(Run).order_by(Run.created_at.desc(), Run.id.desc()))]


def _measurement(body, dataset):
    """Turn remeasurement items into validated overrides for the given source version."""
    if not body.remeasurement:
        return []
    try:
        return normalize([item.as_values() for item in body.remeasurement], PROFILE["columns"],
                         [row for row in dataset.rows if row["split"] == "夹具"])
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def submit(body, actor):
    control = PROFILE["parameter"]
    if not control["min"] <= body.parameter <= control["max"]:
        raise HTTPException(422, f"「{control['label']}」超出允许范围。")
    with Session.begin() as db:
        dataset = datasets.require(db, body.dataset_id)
        base = None
        root = None
        if body.base_run_id is not None:
            base = require(db, body.base_run_id)
            if base.status != Stage.SUCCEEDED.value or base.result is None:
                raise HTTPException(409, "只能基于已完成的班次重算。")
            root = presses.root_of(db, base)
        measurement = _measurement(body, dataset)
        run = Run(dataset_id=body.dataset_id, label=body.label, parameter=body.parameter, actor=actor,
                  base_run_id=base.id if base else None, root_run_id=root, measurement=measurement)
        db.add(run)
        db.flush()
        if root is not None:
            run.carried = presses.snapshot(presses.chain(db, root))
        record(db, actor, "run_queued", run.id)
        response = run_view(run)
    try:
        with redis.pipeline() as commands:
            commands.lpush(WAKE_KEY, run.id)
            commands.ltrim(WAKE_KEY, 0, 99)
            commands.execute()
    except RedisError:
        logger.warning("Redis wake signal failed for %s. Worker will poll the database.", run.id)
    return response
