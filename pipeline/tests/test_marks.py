from pathlib import Path

from pipeline import marks

FX = Path(__file__).parent / "fixtures"


def test_arxiv_primary_from_abs_page():
    assert marks.parse_arxiv_primary((FX / "arxiv_abs.html").read_text()) == ("cs.CV", "Computer Vision and Pattern Recognition")


def test_nber_programs_ignore_nav_menu():
    page = (FX / "nber_w36166.html").read_text()
    progs = marks.parse_nber_programs(page)
    assert progs == ["Economics of Education", "Economic Fluctuations and Growth", "Labor Studies"]
    assert marks.nber_code(progs) == "ED·EFG·LS"
    assert marks.parse_meta(page, "citation_publication_date") == ["2026/12/21"]


def test_ids_and_codes():
    assert marks.arxiv_id("https://arxiv.org/abs/2612.41197v1") == "2612.41197"
    assert marks.arxiv_id("https://d.repec.org/n?u=RePEc:arx:papers:2611.37517&r=&r=ain") == "2611.37517"
    assert marks.nep_code("https://nep.repec.org/rss/nep-ain.rss.xml") == "NEP-AIN"
    assert marks.nber_w("https://www.nber.org/papers/w36147#fromrss") == "w36147"


def test_make_mark():
    m = marks.make_mark({"source": "arXiv econ.GN", "stype": "arxiv_api", "extra": {"arxiv_cat": "econ.GN"}})
    assert m == {"kind": "badge", "text": "econ.GN", "sub": "arXiv", "color": "#b31b1b", "name": "General Economics"}
    m = marks.make_mark({"source": "NBER new working papers", "stype": "nber", "url": "https://www.nber.org/papers/w1",
                         "extra": {"nber_programs": ["Labor Studies"], "nber_w": "w36166"}})
    assert (m["text"], m["sub"]) == ("LS", "NBER")
    m = marks.make_mark({"source": "RePEc NEP-AIN", "stype": "repec_nep", "extra": {"nep": "NEP-AIN"}})
    assert (m["text"], m["name"]) == ("NEP-AIN", "Artificial Intelligence")
    assert marks.make_mark({"source": "METR", "stype": "rss"}, "logos/metr.png") == {"kind": "logo", "logo": "logos/metr.png", "name": "METR"}
