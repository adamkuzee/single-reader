import datetime as dt

from pipeline.picks import calibrate, pick_today

TODAY = dt.date(2026, 12, 25)


def d(days):
    return (TODAY - dt.timedelta(days=days)).isoformat()


def prof(**kw):
    p = {"per_day": 4, "fresh_min": 0, "interests": {"occasional": [{"topic": "biosecurity", "bar": "exceptional", "max_per_week": 1}]},
         "sections": [{"id": "papers", "per_day": 2, "freshness": "fresh"},
                      {"id": "writing", "per_day": 2, "freshness": "mixed"}]}
    p.update(kw)
    return p


def c(i, sec, score, age, backlog=False, **kw):
    return {"id": i, "section": sec, "score": score, "date": d(age), "backlog": backlog, **kw}


def test_quotas_and_order():
    cands = [c("p1", "papers", 9, 1), c("p2", "papers", 8, 2), c("p3", "papers", 7, 1),
             c("w1", "writing", 8, 3), c("w2", "writing", 7, 2), c("w3", "writing", 6, 1)]
    assert pick_today(cands, prof(), TODAY) == ["p1", "p2", "w1", "w2"]


def test_avoid_is_hard_and_shown_before_excluded():
    cands = [c("p1", "papers", 10, 1, avoid=True), c("p2", "papers", 8, 1), c("p3", "papers", 7, 1),
             c("p4", "papers", 6, 1)]
    hist = [{"date": d(1), "today": ["p2"]}]
    got = pick_today(cands, prof(per_day=2, sections=[{"id": "papers", "per_day": 2, "freshness": "fresh"}]), TODAY, hist)
    assert got == ["p3", "p4"]


def test_fresh_section_skips_backlog_and_old():
    cands = [c("old", "papers", 10, 60), c("bk", "papers", 10, 900, backlog=True), c("new", "papers", 6, 2)]
    got = pick_today(cands, prof(per_day=1, sections=[{"id": "papers", "per_day": 1, "freshness": "fresh"}]), TODAY)
    assert got == ["new"]


def test_mixed_new_must_clear_bar_backlog_fills():
    sec = [{"id": "writing", "per_day": 1, "freshness": "mixed"}]
    weak_new = [c("n", "writing", 6, 1), c("b", "writing", 7, 800, backlog=True)]
    assert pick_today(weak_new, prof(per_day=1, sections=sec), TODAY) == ["b"]
    # present bias: a new item at 7 beats a backlog item at 7
    tie = [c("n", "writing", 7, 1), c("b", "writing", 7, 800, backlog=True)]
    assert pick_today(tie, prof(per_day=1, sections=sec), TODAY) == ["n"]
    # but not a clearly better backlog piece
    better = [c("n", "writing", 7, 1), c("b", "writing", 9, 800, backlog=True)]
    assert pick_today(better, prof(per_day=1, sections=sec), TODAY) == ["b"]


def test_fresh_min_swaps_in_recent_items():
    sec = [{"id": "writing", "per_day": 3, "freshness": "timeless"}]
    cands = [c("o1", "writing", 10, 30), c("o2", "writing", 9, 40), c("o3", "writing", 8, 50),
             c("f1", "writing", 6, 2), c("f2", "writing", 5, 3), c("f3", "writing", 3, 1)]
    got = pick_today(cands, prof(per_day=3, fresh_min=2, sections=sec), TODAY)
    assert set(got) == {"o1", "f1", "f2"}  # the two lowest stale picks swapped; f3 is below the floor
    # no fresh candidates available: nothing breaks
    got = pick_today(cands[:3], prof(per_day=3, fresh_min=2, sections=sec), TODAY)
    assert set(got) == {"o1", "o2", "o3"}


def test_per_day_total_trims_and_fills():
    cands = [c("p1", "papers", 9, 1), c("p2", "papers", 8, 1), c("w1", "writing", 5, 1, backlog=True),
             c("w2", "writing", 4, 1, backlog=True)]
    assert pick_today(cands, prof(per_day=3), TODAY) == ["p1", "p2", "w1"]
    # quotas sum to 4 but per_day 6: top up from the best remaining
    more = cands + [c("p3", "papers", 7, 1)]
    assert len(pick_today(more, prof(per_day=6), TODAY)) == 5


def test_occasional_bar_and_weekly_cap():
    sec = [{"id": "papers", "per_day": 2, "freshness": "fresh"}]
    cands = [c("bio8", "papers", 8, 1, occasional="biosecurity"), c("p", "papers", 7, 1), c("q", "papers", 6, 1)]
    assert pick_today(cands, prof(per_day=2, sections=sec), TODAY) == ["p", "q"]
    cands[0]["score"] = 9
    assert pick_today(cands, prof(per_day=2, sections=sec), TODAY) == ["bio8", "p"]
    hist = [{"date": d(3), "today": ["x"], "occasional": ["biosecurity"]}]
    assert pick_today(cands, prof(per_day=2, sections=sec), TODAY, hist) == ["p", "q"]


def test_judges_pick_takes_a_slot():
    sec = [{"id": "papers", "per_day": 2, "freshness": "fresh"}]
    cands = [c("a", "papers", 9, 1), c("b", "papers", 8, 1), c("jp", "papers", 8, 2, special="judges_pick")]
    assert set(pick_today(cands, prof(per_day=2, sections=sec), TODAY)) == {"a", "jp"}


def test_swaps_keep_section_quotas():
    # The judge's pick is a paper; it must not take the Good writing slot (4 papers, 0 writing bug).
    p = prof(per_day=4, fresh_min=2, sections=[{"id": "papers", "per_day": 3, "freshness": "fresh"},
                                               {"id": "writing", "per_day": 1, "freshness": "mixed"}])
    cands = [c("p1", "papers", 9, 1), c("p2", "papers", 8, 2), c("p3", "papers", 8, 3),
             c("pj", "papers", 7, 2, special="judges_pick"), c("w1", "writing", 6, 900, backlog=True)]
    got = pick_today(cands, p, TODAY)
    assert "w1" in got and sum(x.startswith("p") for x in got) == 3
    # fresh_min swaps a stale paper for a fresh paper, not the writing slot for a paper
    cands = [c("o1", "papers", 9, 10), c("o2", "papers", 8, 11), c("o3", "papers", 7, 12),
             c("f1", "papers", 6, 2), c("f2", "papers", 6, 3), c("w1", "writing", 5, 900, backlog=True)]
    got = pick_today(cands, p, TODAY)
    assert "w1" in got and {"f1", "f2"} <= set(got)


def test_calibrate_range_and_tens():
    got = calibrate({str(i): 9.8 for i in range(20)})
    assert max(got.values()) == 10 and list(got.values()).count(10) == 1 and min(got.values()) >= 1
    got = calibrate({"a": 9.0, "b": 5.0, "c": 2.0})
    assert got == {"a": 9, "b": 5, "c": 2}
