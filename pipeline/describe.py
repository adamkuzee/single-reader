"""Plain descriptors used by the judge prompt and the reader: byline, affiliation, uptake signals."""
from __future__ import annotations

import re


def k(n) -> str:
    n = int(n or 0)
    return f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def byline(it: dict, n=3) -> str:
    a = [x for x in (it.get("authors") or []) if x]
    if not a:
        return ""
    if len(a) <= n:
        return ", ".join(a)
    return ", ".join(a[:n]) + f" +{len(a) - n}"


SHORT_INST = [(r"^University of ", ""), (r" University$", ""), (r"^The ", ""), (r" Institute of Technology$", " Tech"),
              (r"Massachusetts Institute of Technology", "MIT"), (r"National Bureau of Economic Research", "NBER")]


def short_inst(s: str) -> str:
    for a, b in SHORT_INST:
        s = re.sub(a, b, s)
    return s.strip()[:40]


def affiliation(it: dict) -> str:
    oa = (it.get("extra") or {}).get("oa") or {}
    for a in oa.get("authors") or []:
        if a.get("inst"):
            return short_inst(a["inst"][0])
    return ""


def signals(it: dict, compact=False) -> str:
    ex = it.get("extra") or {}
    out = []
    ss = ex.get("ss") or {}
    re_ = ss.get("reactions") or ex.get("reactions")
    if re_:
        out.append(f"{k(re_)} likes")
    cm = ss.get("comments") or ex.get("comments")
    if cm:
        out.append(f"{k(cm)} comments")
    cur = ex.get("curators") or []
    if cur:
        out.append("linked by " + ", ".join(cur[:3]))
    oa = ex.get("oa") or {}
    hs = [a.get("h") for a in oa.get("authors") or [] if a.get("h")]
    if hs and not compact:
        out.append(f"top author h-index {max(hs)}")
    if oa.get("cited_by"):
        out.append(f"cited {oa['cited_by']}×")
    if oa.get("venue") and not compact and not re.search(r"arXiv|SSRN|RePEc|NBER|Research Papers in Economics", oa["venue"]):
        out.append(oa["venue"][:50])
    return " · ".join(out)
