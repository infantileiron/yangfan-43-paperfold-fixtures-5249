import json
import logging
import math
from datetime import timedelta

from sqlalchemy import and_, or_, select, update

from src.business.algorithm import analyze
from src.business.profile import PROFILE
from src.config.settings import ARTIFACTS, Session
from src.constants.workflow import Stage
from src.models.base import new_id, utcnow
from src.models.dataset import Dataset
from src.models.run import Run
from src.services import presses
from src.services.audit import record
from src.services.exports import result_keys
from src.utils.csv_data import render_csv

log = logging.getLogger(__name__)
LEASE = timedelta(minutes=10)
MAX_ATTEMPTS = 3
LATE_MESSAGE = "计算期间有新工票开压，请重算本班以纳入已开压工票。"


def claim():
    expired = utcnow() - LEASE
    stale = and_(Run.status == Stage.RUNNING.value, Run.started_at < expired)
    available = or_(Run.status == Stage.QUEUED.value, stale)
    with Session.begin() as db:
        exhausted = db.scalars(select(Run).where(stale, Run.attempts >= MAX_ATTEMPTS).with_for_update(skip_locked=True))
        for run in exhausted:
            run.status = Stage.FAILED.value
            run.error = "后台任务多次中断。请提交新的计算单。"
            run.finished_at = utcnow()
            record(db, "worker", "run_failed", run.id)
        run = db.scalar(
            select(Run).where(available, Run.attempts < MAX_ATTEMPTS)
            .order_by(Run.created_at, Run.id).limit(1).with_for_update(skip_locked=True)
        )
        if run is None:
            return None
        run.status = Stage.RUNNING.value
        run.lease = new_id()
        run.started_at = utcnow()
        run.attempts += 1
        dataset = db.get(Dataset, run.dataset_id)
        carried = {item["sample_id"]: item for item in (run.carried or [])}
        if run.root_run_id:
            # Tickets opened after this run was queued still belong on the recomputed table.
            for item in presses.chain(db, run.root_run_id):
                carried[item.sample_id] = dict(sample_id=item.sample_id, fixture=item.fixture, presses=item.presses,
                                               due=item.due, start=item.start, finish=item.finish, setup=item.setup,
                                               origin_run_id=item.run_id, origin_decision=item.origin_decision)
        return (run.id, run.lease, run.parameter, dataset.rows, run.measurement or [], list(carried.values()),
                run.root_run_id)


def verify_result(result):
    if not result["rows"]:
        raise ValueError("当前参数没有得到可交接的结果。请检查数据并调整参数。")
    samples = set()
    chart = PROFILE["chart"]["key"]
    for row in result["rows"]:
        if not set(result_keys()).issubset(row) or row["sample_id"] in samples:
            raise ValueError("算法结果包含重复样本或缺少导出列。")
        if not isinstance(row[chart], (float, int)) or not math.isfinite(row[chart]):
            raise ValueError("算法结果包含无效的图表数值。")
        samples.add(row["sample_id"])
    json.dumps(result, ensure_ascii=False, allow_nan=False)
    return result


def _late(root_run_id, known, run_id):
    """Tickets opened against this shift that the running schedule has not incorporated yet."""
    if not root_run_id:
        return []
    with Session() as db:
        return [dict(sample_id=item.sample_id, fixture=item.fixture, presses=item.presses,
                     due=item.due, start=item.start, finish=item.finish, setup=item.setup,
                     origin_run_id=item.run_id, origin_decision=item.origin_decision)
                for item in presses.chain(db, root_run_id)
                if item.sample_id not in known and item.run_id != run_id]


def execute(job):
    run_id, lease, parameter, rows, measurement, carried, root_run_id = job
    known = {item["sample_id"] for item in carried}
    artifact = None
    result = None
    error = None
    pending = list(carried)
    budget = MAX_ATTEMPTS + 1
    for _ in range(budget):
        try:
            result = verify_result(analyze(rows, parameter, measurement, pending))
            error = None
        except ValueError as exc:
            result = None
            error = str(exc)
            break
        except Exception:
            log.exception("Run %s failed", run_id)
            result = None
            error = "计算或导出失败。请检查输入并重新提交。"
            break
        late = _late(root_run_id, known, run_id)
        if not late:
            break
        pending = pending + late
        known.update(item["sample_id"] for item in late)
    else:
        result = None
        error = "计算期间工票持续开压，请等本班稳定后重算。"
    if result is not None:
        try:
            artifact = f"{run_id}-{lease}.csv"
            path = ARTIFACTS / artifact
            temporary = path.with_suffix(".tmp")
            temporary.write_text("﻿" + render_csv(result["rows"], result_keys(), protect=True), encoding="utf-8")
            temporary.replace(path)
        except Exception:
            log.exception("Run %s export failed", run_id)
            result = None
            error = "计算或导出失败。请检查输入并重新提交。"
    stage = Stage.FAILED.value if error else Stage.SUCCEEDED.value
    with Session.begin() as db:
        if result is not None and _late(root_run_id, known, run_id):
            result = None
            artifact = None
            error = LATE_MESSAGE
            stage = Stage.FAILED.value
        change = db.execute(update(Run).where(Run.id == run_id, Run.lease == lease, Run.status == Stage.RUNNING.value).values(
            status=stage, result=result, artifact=artifact if result is not None else None,
            error=error, finished_at=utcnow(),
        ))
        if change.rowcount:
            record(db, "worker", f"run_{stage}", run_id)
    if artifact and (result is None or not change.rowcount):
        (ARTIFACTS / artifact).unlink(missing_ok=True)
