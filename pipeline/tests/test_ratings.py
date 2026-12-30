import json

import pytest

from pipeline import feedback as F
from pipeline import notes as N
from pipeline.common import Ctx, read_json, read_jsonl


@pytest.fixture
def me(tmp_path, monkeypatch):
    monkeypatch.setattr(Ctx, "me", tmp_path / "me")
    monkeypatch.setattr(Ctx, "verbose", False)
    monkeypatch.setattr(Ctx, "profile_path", None, raising=False)
    monkeypatch.setattr(N, "SITE_PUBLIC", tmp_path / "public")   # never read the real site/public/data.json
    (tmp_path / "me").mkdir()
    return tmp_path / "me"


def ev(action, item, ts, **kw):
    return {"ts": ts, "item_id": item, "action": action, "eid": f"{action}-{item}-{ts}", **kw}


def setup(me, events, weight=None):
    items = [{"id": i, "title": f"Title {i}", "summary": f"Summary {i}", "url": f"https://example.org/{i}",
              "source": "Example Blog", "section": "papers", "date": "2026-12-20"} for i in "abcdef"]
    (me / "items.jsonl").write_text("\n".join(json.dumps(x) for x in items) + "\n")
    (me / "judge.json").write_text(json.dumps({"items": {"a": {"score": 9}}, "today": ["a"]}))
    (me / "feedback.jsonl").write_text("\n".join(json.dumps(x) for x in events) + "\n")
    prof = "version: 1\npersona: researcher\n" + (f"ratings: {{weight: {weight}}}\n" if weight is not None else "")
    (me / "profile.yaml").write_text(prof)


def test_scales_default_and_custom():
    assert [s["id"] for s in F.rating_scales({})] == ["overall", "fit", "quality"]
    got = F.rating_scales({"ratings": {"scales": [{"id": "Useful", "label": "Useful to me"}, "depth", {"id": "bad id!"},
                                                  {"id": "depth"}, {"id": "c"}, {"id": "d"}]}})
    assert got == [{"id": "useful", "label": "Useful to me"}, {"id": "depth", "label": "Depth"}, {"id": "c", "label": "C"}]


def test_latest_rating_wins_and_clear_removes():
    r = F.current_ratings([
        ev("rate", "a", "2026-12-20T10:00:00Z", scores={"overall": 4}),
        ev("rate", "a", "2026-12-21T10:00:00Z", scores={"overall": 8, "fit": 11, "quality": "7", "x": None}),
        ev("rate", "b", "2026-12-20T10:00:00Z", scores={"overall": 6}),
        ev("rate", "b", "2026-12-22T10:00:00Z", scores={}),
    ])
    assert r == {"a": {"ts": "2026-12-21T10:00:00Z", "scores": {"overall": 8, "quality": 7}}}


def test_ratings_file_keeps_item_details(me):
    setup(me, [ev("rate", "a", "2026-12-21T10:00:00Z", scores={"overall": 8, "fit": 6})])
    F.fold()
    rows = read_jsonl(me / "ratings.jsonl")
    assert rows == [{"item_id": "a", "rated_at": "2026-12-21T10:00:00Z", "scores": {"overall": 8, "fit": 6},
                     "title": "Title a", "url": "https://example.org/a", "source": "Example Blog",
                     "section": "papers", "date": "2026-12-20", "judge_score": 9}]
    (me / "items.jsonl").write_text("")          # the item rotates out: the row keeps what it knew
    F.fold()
    assert read_jsonl(me / "ratings.jsonl") == rows


def test_rating_alone_never_makes_an_example(me):
    setup(me, [ev("rate", "a", "2026-12-21T10:00:00Z", scores={"overall": 10}),
               ev("rate", "b", "2026-12-21T10:00:00Z", scores={"overall": 1})])
    F.fold()
    ex = read_json(me / "cache" / "examples.json")
    assert ex == {"liked": [], "skipped": []}


def test_rating_reorders_and_tips_the_edge(me):
    setup(me, [ev("read", "a", "2026-12-21T10:00:00Z"), ev("read", "b", "2026-12-21T10:00:01Z"),
               ev("read", "c", "2026-12-21T10:00:02Z"),
               ev("rate", "b", "2026-12-21T11:00:00Z", scores={"overall": 10}),   # 1 + 0.75: first
               ev("rate", "c", "2026-12-21T11:00:00Z", scores={"overall": 2}),    # 1 - 0.58: drops out
               ev("rate", "a", "2026-12-21T11:00:00Z", scores={"fit": 1}),        # not the overall scale: ignored
               ev("skip", "d", "2026-12-21T10:00:00Z"),
               ev("rate", "d", "2026-12-21T11:00:00Z", scores={"overall": 10})])  # -3 + 0.75: still skipped
    F.fold()
    ex = read_json(me / "cache" / "examples.json")
    assert [x["id"] for x in ex["liked"]] == ["b", "a"]
    assert [x["id"] for x in ex["skipped"]] == ["d"]


def test_weight_zero_and_full(me):
    evs = [ev("rate", "a", "2026-12-21T10:00:00Z", scores={"overall": 10}), ev("read", "b", "2026-12-21T10:00:00Z"),
           ev("rate", "b", "2026-12-21T11:00:00Z", scores={"overall": 1})]
    setup(me, evs, weight=0)
    F.fold()
    assert [x["id"] for x in read_json(me / "cache" / "examples.json")["liked"]] == ["b"]
    setup(me, evs, weight=1)
    F.fold()
    ex = read_json(me / "cache" / "examples.json")
    assert [x["id"] for x in ex["liked"]] == ["a"] and [x["id"] for x in ex["skipped"]] == ["b"]


def test_why_and_ratings_reach_the_triage_prompt(me):
    from pipeline import triage as T
    from pipeline.config import load_profile
    setup(me, [ev("more", "a", "2026-12-21T10:00:00Z"), ev("read", "b", "2026-12-21T10:00:00Z"),
               ev("why", "a", "2026-12-21T10:01:00Z", reasons=["topic"]),
               ev("why", "a", "2026-12-21T10:02:00Z", reasons=["method", "author", "bogus"], note="uses  job-posting data"),
               ev("why", "b", "2026-12-21T10:02:00Z", reasons=["topic"]), ev("why", "b", "2026-12-21T10:03:00Z", reasons=[]),
               ev("why", "c", "2026-12-21T10:02:00Z", reasons=["topic"]),          # no like: not an example
               ev("rate", "a", "2026-12-21T11:00:00Z", scores={"overall": 9, "fit": 6}),
               ev("skip", "d", "2026-12-21T10:00:00Z"), ev("why", "d", "2026-12-21T10:01:00Z", note="pure forecasting")])
    F.fold()
    ex = read_json(me / "cache" / "examples.json")
    a = next(x for x in ex["liked"] if x["id"] == "a")
    assert a["why"] == "the method or data, the author: uses job-posting data"
    assert a["rated"] == "Worth my time 9/10, On my interests 6/10"
    assert "why" not in next(x for x in ex["liked"] if x["id"] == "b") and all(x["id"] != "c" for x in ex["liked"])
    assert T.example_line(a, "liked for") == ("- Title a (liked for the method or data, the author: uses job-posting data; "
                                              "rated Worth my time 9/10, On my interests 6/10)")
    assert T.example_line(ex["skipped"][0], "put off by") == "- Title d (put off by pure forecasting)"
    assert T.example_line({"title": "Plain"}, "liked for") == "- Plain"
