"""Initial schema for a fresh Compose volume."""
from sqlalchemy import inspect, text

from src.models.account import Account
from src.models.audit import Event
from src.models.dataset import Dataset
from src.models.press import Press
from src.models.review import Review
from src.models.run import Run

SCHEMA = (Account, Dataset, Run, Review, Event, Press)

# Columns added after the first deployment; kept idempotent for existing volumes.
ADDED_COLUMNS = (
    ("runs", "base_run_id", "VARCHAR(36)"),
    ("runs", "root_run_id", "VARCHAR(36)"),
    ("runs", "measurement", "JSON"),
    ("runs", "carried", "JSON"),
)


def migrate(engine):
    tables = [model.__table__ for model in SCHEMA]
    Account.metadata.create_all(engine, tables=tables)
    existing = {table: {column["name"] for column in inspect(engine).get_columns(table)} for table in {name for name, _, _ in ADDED_COLUMNS}}
    with engine.begin() as connection:
        for table, column, kind in ADDED_COLUMNS:
            if column not in existing.get(table, set()):
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {kind}"))
