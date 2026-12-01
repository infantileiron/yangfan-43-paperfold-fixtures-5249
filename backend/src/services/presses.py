from fastapi import HTTPException
from sqlalchemy import or_, select

from src.business.remeasure import recheck
from src.config.settings import Session
from src.constants.workflow import Stage
from src.models.press import Press
from src.models.run import Run
from src.services import datasets
from src.services.audit import record


def _require(db, run_id):
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "计算单不存在。")
    return run


def root_of(db, run):
    """Walk the replan lineage to the shift's original run."""
    if run.root_run_id:
        return run.root_run_id
    seen = set()
    while run.base_run_id:
        if run.id in seen:
            break
        seen.add(run.id)
        parent = db.get(Run, run.base_run_id)
        if parent is None:
            break
        run = parent
    return run.id


def chain(db, root_run_id):
    return db.scalars(
        select(Press).where(Press.root_run_id == root_run_id).order_by(Press.started_at, Press.sample_id)
    ).all()


def snapshot(items):
    return [dict(sample_id=item.sample_id, fixture=item.fixture, presses=item.presses, due=item.due,
                 start=item.start, finish=item.finish, setup=item.setup,
                 origin_run_id=item.run_id, origin_decision=item.origin_decision)
            for item in items]


def _target(run, sample_id):
    return next((row for row in run.result["rows"] if row["sample_id"] == sample_id), None)


def _verify(db, run, body, target):
    """An old ticket may open while new source data lands only if it still fits the new families."""
    dataset = datasets.require(db, body.dataset_id or run.dataset_id)
    measurement = [item.as_values() for item in body.remeasurement]
    if not measurement:
        # A newer schedule in this shift may already carry a remeasurement, queued or finished.
        # Honour the freshest one so an old ticket never opens on stale families.
        newer = db.scalar(
            select(Run).where(Run.id != run.id,
                              or_(Run.root_run_id == root_of(db, run), Run.id == root_of(db, run)),
                              Run.created_at > run.created_at,
                              Run.measurement.isnot(None))
            .order_by(Run.created_at.desc()).limit(1)
        )
        if newer is not None and newer.measurement:
            dataset = datasets.require(db, newer.dataset_id)
            measurement = newer.measurement
    if not measurement:
        return dataset
    fixtures = {row["sample_id"] for row in dataset.rows if row["split"] == "夹具"}
    for item in measurement:
        if item["sample_id"] not in fixtures:
            raise HTTPException(422, f"补测记录 {item['sample_id']} 不是源数据中的夹具。")
    parameter = body.parameter if body.parameter is not None else run.parameter
    try:
        recheck(dataset.rows, measurement, parameter, target["sample_id"], target["fixture"])
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return dataset


def open_(run_id, body, actor):
    with Session.begin() as db:
        run = _require(db, run_id)
        if run.status != Stage.SUCCEEDED.value or run.result is None:
            raise HTTPException(409, "计算成功后才能开压。")
        target = _target(run, body.sample_id)
        if target is None:
            raise HTTPException(422, "工票不属于这次计算。")
        if target["fixture"] is None:
            raise HTTPException(409, f"工票当前排程决定为「{target['decision']}」，没有可开压的夹具。")
        root = root_of(db, run)
        existing = db.scalar(select(Press).where(Press.root_run_id == root, Press.sample_id == body.sample_id))
        if existing is not None:
            raise HTTPException(409, "这张工票已经开压。")
        dataset = _verify(db, run, body, target)
        item = Press(run_id=run.id, root_run_id=root, sample_id=target["sample_id"],
                     fixture=target["fixture"], presses=int(target["presses"]), due=target["due"],
                     start=target["start"], finish=target["finish"], setup=int(target["setup"] or 0),
                     origin_decision=target["decision"], dataset_id=dataset.id,
                     parameter=body.parameter if body.parameter is not None else run.parameter,
                     actor=actor)
        db.add(item)
        record(db, actor, "press_opened", f"{run.id}:{target['sample_id']}")
        db.flush()
        return _view(item)


def _view(item):
    return dict(sample_id=item.sample_id, fixture=item.fixture, presses=item.presses, due=item.due,
                start=item.start, finish=item.finish, setup=item.setup,
                run_id=item.run_id, root_run_id=item.root_run_id, actor=item.actor,
                origin_decision=item.origin_decision, dataset_id=item.dataset_id,
                started_at=item.started_at.isoformat() if item.started_at else None)


def list_presses(run_id=None):
    with Session() as db:
        query = select(Press).order_by(Press.started_at.desc(), Press.sample_id)
        if run_id:
            query = query.where(Press.root_run_id == root_of(db, _require(db, run_id)))
        return [_view(item) for item in db.scalars(query)]
