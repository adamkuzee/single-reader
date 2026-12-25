import datetime as dt

from pipeline.common import norm_title
from pipeline.fetch import dedupe, duration_min, parse_feed

NEP = b"""<?xml version="1.0" encoding="utf-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns:rss="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
<rss:channel rdf:about="http://lists.repec.org/mailman/listinfo/nep-ain"><rss:title>Artificial Intelligence</rss:title>
<rss:link>http://lists.repec.org/mailman/listinfo/nep-ain</rss:link><dc:date>2026-12-21</dc:date></rss:channel>
<rss:item rdf:about="https://d.repec.org/n?u=RePEc:arx:papers:2611.37517&amp;r=ain"><rss:title>Old paper, new issue</rss:title>
<rss:link>https://d.repec.org/n?u=RePEc:arx:papers:2611.37517&amp;r=ain</rss:link><dc:date>2025-01</dc:date>
<dc:creator>A. Author</dc:creator><rss:description>Abstract.</rss:description></rss:item>
</rdf:RDF>"""


def test_norm_title_and_dedupe():
    assert norm_title("Who Benefits? -- by Kyle Meng") == norm_title("who  benefits")
    items = [{"id": "a", "title": "AI and Jobs: New Evidence"}, {"id": "b", "title": "AI and jobs - new evidence!"},
             {"id": "c", "title": "Something else"}, {"id": "c", "title": "Different title, same id"}]
    assert [i["id"] for i in dedupe(items)] == ["a", "c"]


def test_nep_uses_issue_date_not_paper_date():
    src = {"name": "RePEc NEP-AIN", "url": "https://nep.repec.org/rss/nep-ain.rss.xml", "type": "repec_nep",
           "media": "papers", "section": "papers", "group": "papers"}
    cutoff = dt.datetime(2026, 12, 18, tzinfo=dt.timezone.utc)
    items, meta = parse_feed(NEP, src, cutoff, dt.date(2026, 12, 25))
    assert len(items) == 1  # an old paper date does not drop it
    it = items[0]
    assert it["date"] == "2026-12-21" and it["extra"]["paper_date"] == "2025-01-01"
    assert it["extra"]["nep"] == "NEP-AIN" and it["extra"]["arxiv_id"] == "2611.37517"


def test_duration():
    assert duration_min("4246") == 71
    assert duration_min("1:02:40") == 63
    assert duration_min("45:00") == 45
    assert duration_min(None) is None
