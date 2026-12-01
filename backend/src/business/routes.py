from fastapi import APIRouter, HTTPException

from src.business.handoff import project_handoff
from src.config.settings import Session
from src.constants.workflow import Decision, Stage
from src.services import presses
from src.services.reviews import lookup
from src.services.runs import require

router = APIRouter()


def _linked(db, run, opened):
    """Original tickets behind every opened press in this shift chain."""
    return [
        dict(sample_id=item.sample_id, fixture=item.fixture, presses=item.presses, due=item.due,
             start=item.start, finish=item.finish, setup=item.setup,
             origin_run_id=item.run_id, origin_decision=item.origin_decision,
             opened_run_id=item.run_id, opened_at=item.started_at.isoformat() if item.started_at else None,
             dataset_id=item.dataset_id)
        for item in opened
    ]


@router.get("/domain/crease-press-board/{run_id}", summary="换模与走台班次表")
def get_handoff(run_id: str):
    with Session() as db:
        run = require(db, run_id)
        if run.status != Stage.SUCCEEDED.value or run.result is None:
            raise HTTPException(409, "实算完成后才能查询业务交接单。")
        review = lookup(db, run_id)
        approved = set(review.samples) if review and review.decision == Decision.APPROVE.value else set()
        root = presses.root_of(db, run)
        opened = presses.chain(db, root)
        payload = {
            "run_id": run.id,
            **project_handoff(run.result, approved, {item.sample_id for item in opened}),
            "linked": _linked(db, run, opened),
        }
        if run.base_run_id:
            payload["base_run_id"] = run.base_run_id
            payload["root_run_id"] = root
        return payload
