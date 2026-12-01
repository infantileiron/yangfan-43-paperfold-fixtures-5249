"""Business-level regression tests for mid-shift remeasurement and opened tickets.

Run with: python -m pytest tests -q  (from backend/, with pytest installed).
"""
import os
import sys
import tempfile

os.environ.setdefault("DATABASE_URL", "sqlite:///" + tempfile.mktemp(suffix=".db"))
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:6399/0")
os.environ.setdefault("JWT_SECRET", "t" * 32)
os.environ.setdefault("JWT_ISSUER", "test")
os.environ.setdefault("ARTIFACTS_DIR", tempfile.mkdtemp())
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


from src.business.algorithm import analyze  # noqa: E402
from src.business.demo import demo_rows  # noqa: E402
from src.business.remeasure import overlay, recheck  # noqa: E402


def tickets(result):
    return {row["sample_id"]: row for row in result["rows"]}


def test_opened_ticket_keeps_fixture_and_period_and_press_count():
    rows = demo_rows()
    base = tickets(analyze(rows, 0.52))
    opened = dict(sample_id="CY-P01", fixture="CY-F01", presses=5, due=16,
                  start=0, finish=14, setup=4, origin_run_id="R0", origin_decision="本班走台")
    replanned = tickets(analyze(rows, 0.52, [], [opened]))
    assert replanned["CY-P01"]["fixture"] == "CY-F01"
    assert replanned["CY-P01"]["start"] == 0
    assert replanned["CY-P01"]["finish"] == 14
    assert replanned["CY-P01"]["pressed"] is True
    # Remaining tickets are scheduled from the opened ticket's finish, keeping the fixture reserved.
    assert replanned["CY-P02"]["fixture"] == "CY-F01"
    assert base["CY-P02"]["finish"] == replanned["CY-P02"]["finish"]


def test_remeasurement_replaces_old_profile_before_clustering():
    rows = demo_rows()
    original = tickets(analyze(rows, 0.52))
    changed = [dict(sample_id="CY-F03", thickness=2.6, channel=7.6, depth=1.9, rebound=62.0, offset=1.9)]
    assert overlay(rows, changed) != rows
    assert overlay(rows, changed)[-1] is not rows[-1]
    # CY-F03 moved far away: tickets previously tied to family three should no longer share it.
    replanned = tickets(analyze(rows, 0.52, changed))
    assert replanned["CY-P07"]["fixture"] != "CY-F03" or replanned["CY-P07"]["decision"] == "独立试压"
    assert original["CY-P07"]["fixture"] == "CY-F03"


def test_unopened_tickets_replan_against_new_families():
    rows = demo_rows()
    measurement = [dict(sample_id="CY-F02", thickness=1.14, channel=2.4, depth=0.53, rebound=22.0, offset=0.42)]
    result = tickets(analyze(rows, 0.52, measurement))
    assert result["CY-P04"]["fixture"] == "CY-F02"


def test_recheck_accepts_matching_and_rejects_broken_family():
    rows = demo_rows()
    recheck(rows, [], 0.52, "CY-P02", "CY-F01")
    broken = [dict(sample_id="CY-F01", thickness=2.6, channel=7.5, depth=1.8, rebound=60.0, offset=1.9)]
    try:
        recheck(rows, broken, 0.52, "CY-P02", "CY-F01")
    except ValueError as exc:
        assert "同族" in str(exc) or "允差" in str(exc)
    else:
        raise AssertionError("陈旧工票应在补测复核时被拒绝")


def test_late_press_is_absorbed_by_remeasure_then_reanalysis():
    rows = demo_rows()
    carried = []
    for extra in ([], [dict(sample_id="CY-P02", fixture="CY-F01", presses=4, due=24, start=14, finish=22,
                             setup=0, origin_run_id="R0", origin_decision="本班走台")]):
        carried = carried + extra
        result = tickets(analyze(rows, 0.52, [], carried))
    assert result["CY-P02"]["pressed"] is True
    assert result["CY-P02"]["finish"] == 22
