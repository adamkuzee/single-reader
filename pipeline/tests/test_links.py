import json

import pytest

from pipeline import links as L
from pipeline import sync as S
from pipeline.common import Ctx, link_id, norm_url
from pipeline.llm import BudgetExceeded

PROF = {"persona": "researcher", "interests": {"core": ["AI and labour markets"], "recent": [], "occasional": [], "avoid": []},
        "sections": [{"id": "papers", "label": "Papers & research", "media": ["papers", "research_orgs"], "kinds": ["empirical"]},
                     {"id": "writing", "label": "Good writing", "media": ["substack", "blogs"], "kinds": ["essays", "craft"]}]}


@pytest.fixture
def me(tmp_path, monkeypatch):
    monkeypatch.setattr(Ctx, "me", tmp_path / "me")
    monkeypatch.setattr(Ctx, "profile_path", None)
    monkeypatch.setattr(Ctx, "verbose", False)
    (tmp_path / "me").mkdir()
    return tmp_path / "me"


def rows(p):
    return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]


# The Worker (site/worker/index.js normUrl + SHA-1) must give the same ids; these vectors were checked
# against `wrangler dev` (PUT /api/links returns the id).
VECTORS = [
    ("HTTP://WWW.Example.com/a/b/?utm_source=x&b=2&a=1#frag", "https://example.com/a/b?a=1&b=2", "024ed58b10ac"),
    ("example.com", "https://example.com", "327c3fda87ce"),
    ("https://example.com/", "https://example.com", "327c3fda87ce"),
    ("https://arxiv.org/pdf/2401.12345v2", "https://arxiv.org/abs/2401.12345", "8986ff902f17"),
    ("http://arxiv.org/abs/2401.12345", "https://arxiv.org/abs/2401.12345", "8986ff902f17"),
    ("https://youtu.be/abc?si=zz&t=10", "https://youtu.be/abc?t=10", "46399f70bd23"),
    ("https://x.org:443/é path?q=a b&fbclid=1", "https://x.org/%C3%A9%20path?q=a%20b", "ad11f435de62"),
    ("https://blog.example.org:8080/p/post?ref=hn&UTM_Medium=email", "https://blog.example.org:8080/p/post", None),
]


@pytest.mark.parametrize("raw,norm,lid", VECTORS)
def test_norm_url_and_id(raw, norm, lid):
    assert norm_url(raw) == norm
    assert link_id(raw) == link_id(norm)
    if lid:
        assert link_id(raw) == lid


def test_store_pulled_replaces_and_skips_bad_rows(me):
    L.store_pulled([{"id": "aaaaaaaaaaaa", "url": "https://a.example/x", "title": "A", "added": "2026-12-20T10:00:00Z"}])
    n = L.store_pulled([{"url": "https://b.example/y", "section": "papers", "added": "2026-12-21T10:00:00Z", "note": ""},
                        {"url": "javascript:alert(1)"}, "junk"])
    got = rows(me / "links.jsonl")
    assert n == 1 and len(got) == 1
    assert got[0]["id"] == link_id("https://b.example/y") and got[0]["section"] == "papers" and "note" not in got[0]


class Resp:
    def __init__(self, data):
        self.data, self.text = data, json.dumps(data)

    def json(self):
        return self.data


def test_sync_pulls_links(me, monkeypatch):
    monkeypatch.setattr(S, "load_profile", lambda: {"sync": {"url": "https://reads.example"}})
    monkeypatch.setenv("DAILY_READS_TOKEN", "t0ken")
    seen = []

    def fake_get(url, timeout=30, headers=None, **kw):
        seen.append((url, headers))
        if "/api/events" in url:
            return Resp({"events": [], "count": 0, "until": "2026-12-25T00:00:00Z"})
        if url.endswith("/api/notes"):
            return Resp({"notes": [], "count": 0})
        if url.endswith("/api/links"):
            return Resp({"links": [{"id": link_id("https://a.example/p"), "url": "https://a.example/p", "title": "A post",
                                    "section": "writing", "added": "2026-12-24T09:00:00Z"}], "count": 1})
        raise AssertionError(url)
    monkeypatch.setattr(S, "get", fake_get)
    assert S.main(type("A", (), {"url": None})()) == 0
    got = rows(me / "links.jsonl")
    assert [r["title"] for r in got] == ["A post"]
    assert all(h == {"Authorization": "Bearer t0ken"} for _, h in seen)


def test_sync_keeps_links_when_worker_has_no_links_route(me, monkeypatch):
    (me / "links.jsonl").write_text(json.dumps({"id": "aaaaaaaaaaaa", "url": "https://a.example/x"}) + "\n")
    monkeypatch.setattr(S, "load_profile", lambda: {"sync": {"url": "https://reads.example"}})

    def fake_get(url, **kw):
        if url.endswith("/api/links"):
            return Resp({"error": "not found"})
        return Resp({"events": [], "notes": []})
    monkeypatch.setattr(S, "get", fake_get)
    S.main(type("A", (), {"url": None})())
    assert len(rows(me / "links.jsonl")) == 1


def test_parse_page_meta():
    page = """<html><head><title>Ignored | Site</title>
      <meta property="og:title" content="An essay on attention &amp; craft">
      <meta content="What it argues, briefly." name="description">
      <meta property="og:site_name" content="Example Blog">
      <meta name="author" content="A. Writer"></head></html>"""
    m = L.parse_page(page, "https://blog.example/p/x")
    assert m["title"] == "An essay on attention & craft" and m["summary"] == "What it argues, briefly."
    assert m["source"] == "Example Blog" and m["authors"] == ["A. Writer"] and m["media"] is None
    paper = L.parse_page('<meta name="citation_title" content="Robots and jobs"><meta name="citation_author" content="D. Acemoglu">'
                         '<meta name="citation_publication_date" content="2020/06/01">', "https://journal.example/a")
    assert paper["title"] == "Robots and jobs" and paper["media"] == "papers" and paper["date"] == "2020-06-01"


def test_heuristic_sections():
    pool = [{"title": "Labour market effects of generative AI: evidence from job postings", "section": "papers"},
            {"title": "On writing clearly and the craft of the essay", "section": "writing"}]
    its = [{"id": "p1", "title": "New evidence on AI and labour market job postings", "summary": "", "media": "papers"},
           {"id": "w1", "title": "The craft of a good essay", "summary": "On writing.", "media": "blogs"}]
    assert L.heuristic_sections(its, PROF, pool) == {"p1": "papers", "w1": "writing"}


def _seed(me):
    (me / "links.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"id": link_id("https://arxiv.org/abs/2401.12345"), "url": "https://arxiv.org/abs/2401.12345", "title": "arXiv tab title",
         "added": "2026-12-20T10:00:00Z"},
        {"id": link_id("https://blog.example/craft"), "url": "https://blog.example/craft", "title": "craft",
         "section": "writing", "note": "for the weekend", "added": "2026-12-22T10:00:00Z"}]) + "\n")


def _lookup(url):
    if "arxiv" in url:
        return {"title": "AI exposure and the labour market", "summary": "We measure exposure of jobs to AI.",
                "source": "arXiv", "authors": ["A. One", "B. Two"], "media": "papers", "type_hint": "paper",
                "extra": {"arxiv_id": "2401.12345", "arxiv_cat": "econ.GN", "arxiv_name": "General Economics"}}
    return {"title": "On the craft of essays", "summary": "Why drafts matter.", "source": "Example Blog", "authors": []}


def test_run_without_model(me, monkeypatch):
    _seed(me)
    monkeypatch.setattr(L, "lookup", _lookup)
    out = L.run(PROF, None)
    by = {r["url"]: r for r in out}
    assert [r["url"] for r in out] == ["https://blog.example/craft", "https://arxiv.org/abs/2401.12345"]   # newest first
    p = by["https://arxiv.org/abs/2401.12345"]
    assert p["title"] == "AI exposure and the labour market"          # the enriched title wins over the tab title
    assert p["section"] == "papers" and p["section_guessed"] is True
    assert p["mark"]["text"] == "econ.GN" and p["summary_basis"] == "abstract"
    w = by["https://blog.example/craft"]
    assert w["section"] == "writing" and "section_guessed" not in w and w["note"] == "for the weekend"
    # cached: no second lookup
    monkeypatch.setattr(L, "lookup", lambda u: (_ for _ in ()).throw(AssertionError("looked up again")))
    assert L.run(PROF, None) == out
    assert L.build_rows(prof=PROF) == out


class FakeRunner:
    enabled = True

    def __init__(self, budget_left=True):
        self.calls, self.budget_left = [], budget_left

    def json(self, stage, prompt, vars, max_tokens=0, validate=None, effort=None):
        self.calls.append((stage, prompt))
        if not self.budget_left:
            raise BudgetExceeded("no budget")
        ids = [l.split(" | ")[0] for l in vars["items"].splitlines()] if prompt == "links" else \
            [json.loads(b)["id"] for b in vars["items"].split("\n\n")]
        if prompt == "links":
            return validate({"items": [{"id": i, "section": "writing"} for i in ids]})
        return validate({"items": [{"id": i, "headline": "Plain headline", "summary": "Plain summary.", "type": "paper",
                                    "kind": "Empirical paper", "topic": "other", "minutes": 20, "basis": "abstract"} for i in ids]})


def test_run_with_model_and_budget_fallback(me, monkeypatch):
    _seed(me)
    monkeypatch.setattr(L, "lookup", _lookup)
    monkeypatch.setattr(L.fulltext, "get_text", lambda it, full=True: (it.get("summary") or "", "abstract"))
    r = FakeRunner()
    out = L.run(PROF, r, tops={"other": {"label": "Other"}})
    assert ("triage", "links") in r.calls and ("cards", "cards") in r.calls
    p = next(x for x in out if "arxiv" in x["url"])
    assert p["section"] == "writing" and p["headline"] == "Plain headline" and p["minutes"] == 20
    # a run without budget keeps what was written and falls back for new links
    (me / "links.jsonl").write_text((me / "links.jsonl").read_text() + json.dumps(
        {"id": link_id("https://c.example/labour-market-paper"), "url": "https://c.example/labour-market-paper", "added": "2026-12-23T10:00:00Z"}) + "\n")
    out2 = L.run(PROF, FakeRunner(budget_left=False), tops={"other": {"label": "Other"}})
    assert next(x for x in out2 if "arxiv" in x["url"])["headline"] == "Plain headline"
    c = next(x for x in out2 if "c.example" in x["url"])
    assert c["section"] in ("papers", "writing") and "headline" not in c


def test_saved_link_is_a_strong_positive(me, monkeypatch):
    _seed(me)
    monkeypatch.setattr(L, "lookup", _lookup)
    L.run(PROF, None)
    from pipeline import feedback
    feedback.fold()
    ex = json.loads((me / "cache" / "examples.json").read_text())
    assert "AI exposure and the labour market" in [x["title"] for x in ex["liked"]]
