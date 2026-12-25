"""Paper marks: say where a paper sits, not who hosts it.

arXiv -> primary category (econ.GN), NBER -> program codes (LS·EFG), RePEc -> NEP list (NEP-AIN).
Everything else gets its source logo. Pure functions; the fetching lives in enrich.py.
"""
from __future__ import annotations

import html
import re

ARXIV_COLOR, NBER_COLOR, NEP_COLOR = "#b31b1b", "#1d4f91", "#25507f"

ARXIV_NAMES = {
    "econ.GN": "General Economics", "econ.TH": "Theoretical Economics", "econ.EM": "Econometrics",
    "cs.AI": "Artificial Intelligence", "cs.CL": "Computation and Language", "cs.CY": "Computers and Society",
    "cs.LG": "Machine Learning", "cs.SE": "Software Engineering", "cs.HC": "Human-Computer Interaction",
    "cs.MA": "Multiagent Systems", "cs.CR": "Cryptography and Security", "cs.CV": "Computer Vision",
    "cs.RO": "Robotics", "cs.GT": "Computer Science and Game Theory", "cs.SI": "Social and Information Networks",
    "cs.IR": "Information Retrieval", "cs.DL": "Digital Libraries", "cs.NE": "Neural and Evolutionary Computing",
    "stat.ML": "Machine Learning (stat)", "stat.ME": "Methodology", "stat.AP": "Applications",
    "q-fin.GN": "General Finance", "q-fin.EC": "Economics (q-fin)", "q-bio.QM": "Quantitative Methods",
    "physics.soc-ph": "Physics and Society", "math.OC": "Optimization and Control",
}

# NBER program names (as on paper pages) -> official short codes.
NBER_PROGRAMS = {
    "Economics of Aging": "AG", "Asset Pricing": "AP", "Children and Families": "CH", "Corporate Finance": "CF",
    "Development Economics": "DEV", "Development of the American Economy": "DAE",
    "Economic Fluctuations and Growth": "EFG", "Economics of Education": "ED", "Economics of Health": "EH",
    "Health Care": "HC", "Health Economics": "HE", "Environment and Energy Economics": "EEE",
    "Industrial Organization": "IO", "International Finance and Macroeconomics": "IFM",
    "International Trade and Investment": "ITI", "Labor Studies": "LS", "Law and Economics": "LE",
    "Monetary Economics": "ME", "Political Economy": "POL", "Productivity, Innovation, and Entrepreneurship": "PR",
    "Public Economics": "PE",
}

NEP_NAMES = {"NEP-AIN": "Artificial Intelligence", "NEP-LAB": "Labour Economics", "NEP-HRM": "Human Capital and Human Resource Management",
             "NEP-TID": "Technology and Industrial Dynamics", "NEP-INO": "Innovation", "NEP-MAC": "Macroeconomics",
             "NEP-BIG": "Big Data", "NEP-CMP": "Computational Economics", "NEP-EXP": "Experimental Economics",
             "NEP-GRO": "Economic Growth", "NEP-IND": "Industrial Organization", "NEP-ORE": "Operations Research",
             "NEP-CSE": "Economics of Strategic Management", "NEP-PAY": "Payment Systems and Financial Technology"}


def arxiv_id(url: str) -> str | None:
    """arXiv id from an abs/pdf/html URL or a RePEc 'RePEc:arx:papers:2611.37517' handle."""
    u = url or ""
    m = re.search(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})", u) or \
        re.search(r"RePEc:arx:papers:(\d{4}\.\d{4,5})", u)
    return m.group(1) if m else None


def parse_arxiv_primary(page: str) -> tuple[str, str] | None:
    """From an arXiv abs page: ('econ.GN', 'General Economics')."""
    m = re.search(r'class="primary-subject">\s*([^<(]+?)\s*\(([a-z\-]+(?:\.[A-Za-z\-]+)?)\)', page or "")
    if not m:
        return None
    return m.group(2), html.unescape(m.group(1)).strip()


def nep_code(url: str) -> str | None:
    """'https://nep.repec.org/rss/nep-ain.rss.xml' or a d.repec.org link with r=ain -> 'NEP-AIN'."""
    m = re.search(r"nep-([a-z]{3})", url or "", re.I) or re.search(r"[?&]r=([a-z]{3})(?:&|$)", url or "")
    return f"NEP-{m.group(1).upper()}" if m else None


def parse_nber_programs(page: str) -> list[str]:
    """Program names from the 'Programs' info-grid block of an NBER paper page (not the nav menu)."""
    m = re.search(r'info-grid__item-title">\s*Programs\s*</h3>(.*?)</div>\s*</div>', page or "", re.S)
    if not m:
        return []
    return [html.unescape(x).strip() for x in re.findall(r'<a [^>]*href="/programs-projects/[^"]*"[^>]*>([^<]+)</a>', m.group(1))]


def nber_code(programs: list[str]) -> str | None:
    codes = [NBER_PROGRAMS.get(p) or "".join(w[0] for w in p.split() if w[0].isupper()) for p in programs]
    codes = [c for c in codes if c]
    return "·".join(codes[:3]) if codes else None


def parse_meta(page: str, name: str) -> list[str]:
    return [html.unescape(x) for x in re.findall(rf'<meta name="{re.escape(name)}" content="([^"]*)"', page or "")]


def nber_w(url: str) -> str | None:
    m = re.search(r"\b(w\d{4,6})\b", url or "")
    return m.group(1) if m else None


def make_mark(it: dict, logo: str | None = None) -> dict:
    """Mark per Contract 3. Badge for papers whose home tells you their field; logo otherwise."""
    ex = it.get("extra") or {}
    src = it.get("source") or ""
    if ex.get("arxiv_cat") and (it.get("stype") == "arxiv_api" or src.startswith("arXiv")):
        c = ex["arxiv_cat"]
        return {"kind": "badge", "text": c, "sub": "arXiv", "color": ARXIV_COLOR,
                "name": ex.get("arxiv_name") or ARXIV_NAMES.get(c, c)}
    if it.get("stype") == "repec_nep" or src.startswith("RePEc"):
        c = ex.get("nep") or nep_code(it.get("feed_url") or it.get("url")) or "NEP"
        return {"kind": "badge", "text": c, "sub": "RePEc", "color": NEP_COLOR,
                "name": ex.get("nep_name") or NEP_NAMES.get(c, c)}
    if it.get("stype") == "nber" or src.startswith("NBER"):
        progs = ex.get("nber_programs") or []
        w = ex.get("nber_w") or nber_w(it.get("url")) or "NBER"
        code = nber_code(progs)
        return {"kind": "badge", "text": code or w, "sub": "NBER", "color": NBER_COLOR,
                "name": ("; ".join(progs) + " · " + w) if progs else f"Working paper {w}"}
    return {"kind": "logo", "logo": logo, "name": src}  # no logo: the reader draws a monogram
