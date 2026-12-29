import datetime as dt

import pytest

from pipeline import reading as R
from pipeline.common import Ctx


@pytest.fixture(autouse=True)
def today(monkeypatch):
    monkeypatch.setattr(Ctx, "today", dt.date(2026, 12, 30))   # a Wednesday; its week starts Monday 28 Dec


PROF = {"sections": [{"id": "papers", "media": ["papers"]}, {"id": "field", "media": ["substack"]}], "reading": {"hours": 6}}
SECS = {"a": "papers", "b": "field", "c": "papers", "old1": "papers", "old2": "papers", "old3": "field"}


def op(i, ts): return {"ts": ts, "item_id": i, "action": "open", "note": "reader", "eid": f"o{i}{ts}"}
def se(i, ts, depth, m, eid=None): return {"ts": ts, "item_id": i, "action": "session", "depth": depth, "minutes": m, "eid": eid or f"s{i}{ts}"}


def test_targets_from_hours():
    assert R.targets({"reading": {"hours": 6}}) == {"hours": 6.0, "abstracts": 60, "light": 15, "deep": 4, "slack_minutes": 34}
    t = R.targets({"reading": {"hours": 3.5, "targets": {"deep": 2}}}, {"light": 10, "deep": None})
    assert (t["abstracts"], t["light"], t["deep"]) == (35, 7, 2)


def test_weeks_minutes_and_undo():
    ev = [op("a", "2026-12-28T09:00:00Z"), op("a", "2026-12-29T09:00:00Z"), op("b", "2026-12-29T09:00:00Z"),
          op("c", "2026-12-22T09:00:00Z"),
          se("a", "2026-12-28T09:30:00Z", "light", 10), se("a", "2026-12-29T10:00:00Z", "deep", 45),
          se("b", "2026-12-29T11:00:00Z", "light", 5), se("b", "2026-12-29T12:00:00Z", "deep", 30, eid="x1"),
          {"ts": "2026-12-29T12:01:00Z", "item_id": "b", "action": "session", "undo": "x1", "eid": "u1"},
          se("c", "2026-12-29T12:00:00Z", "deep", 0), se("c", "2026-12-29T12:00:00Z", "nope", 5)]
    s = R.summary(PROF, ev, SECS)
    assert [w["week"] for w in s["weeks"]][-2:] == ["2026-12-21", "2026-12-28"] and len(s["weeks"]) == 8
    assert s["weeks"][-2] == {"week": "2026-12-21", "abstracts": 1, "light": 0, "deep": 0, "minutes": 1,
                              "minutes_papers": 1, "minutes_field": 0}
    assert s["weeks"][-1] == {"week": "2026-12-28", "abstracts": 2, "light": 2, "deep": 1, "minutes": 62,
                              "minutes_papers": 56, "minutes_field": 6}
    assert s["sessions"] == 3 and s["went_on"]["n"] == 0


def test_went_on_counts_only_old_items():
    ev = [op("old1", "2026-11-01T09:00:00Z"), op("old2", "2026-11-02T09:00:00Z"), op("old3", "2026-11-03T09:00:00Z"),
          op("a", "2026-12-20T09:00:00Z"), se("a", "2026-12-20T10:00:00Z", "deep", 40),
          se("old1", "2026-11-05T09:00:00Z", "light", 8), se("old1", "2026-11-20T09:00:00Z", "deep", 40),
          se("old1", "2026-12-01T09:00:00Z", "deep", 50), se("old1", "2026-12-15T09:00:00Z", "deep", 60),
          se("old2", "2026-12-10T09:00:00Z", "light", 6)]
    g = R.summary(PROF, ev, SECS)["went_on"]
    assert g == {"n": 3, "light": 2, "deep": 1, "again": 1, "reference": 1, "min_age_days": 28}
