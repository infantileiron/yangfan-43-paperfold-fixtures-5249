from datetime import datetime

from sqlalchemy import ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id, utcnow


class Press(Base):
    """An opened work ticket. It belongs to one shift chain and one original run."""

    __tablename__ = "presses"
    __table_args__ = (UniqueConstraint("root_run_id", "sample_id", name="one_press_per_ticket"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    root_run_id: Mapped[str] = mapped_column(ForeignKey("runs.id"), index=True)
    sample_id: Mapped[str] = mapped_column(String(120))
    fixture: Mapped[str] = mapped_column(String(120))
    presses: Mapped[int] = mapped_column(Integer)
    due: Mapped[int | None] = mapped_column(Integer)
    start: Mapped[int | None] = mapped_column(Integer)
    finish: Mapped[int | None] = mapped_column(Integer)
    setup: Mapped[int] = mapped_column(Integer, default=0)
    origin_decision: Mapped[str | None] = mapped_column(String(20))
    dataset_id: Mapped[str | None] = mapped_column(ForeignKey("datasets.id"))
    parameter: Mapped[float]
    actor: Mapped[str] = mapped_column(String(160))
    started_at: Mapped[datetime] = mapped_column(default=utcnow, index=True)
