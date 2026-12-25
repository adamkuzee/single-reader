"""Load the profile (Contract 1) and sources (Contract 2), with fallbacks so a fresh clone runs."""
from __future__ import annotations

import re

from .common import CONFIG, EXAMPLES, MEDIA, Ctx, host_of, log, read_yaml

LEGACY_SECTION = {"papers": "papers", "research_orgs": "papers", "field_writing": "field",
                  "good_writing": "writing"}
SOURCE_TYPES = ["rss", "atom", "rss1", "arxiv_api", "substack", "youtube", "podcast", "nber", "repec_nep"]


def personas():
    return (read_yaml(CONFIG / "personas.yaml", {}) or {}).get("personas", [])


def default_profile(persona="researcher"):
    p = next((x for x in personas() if x["id"] == persona), None) or {
        "id": "researcher", "media": ["papers", "research_orgs", "substack", "blogs"], "per_day": 5,
        "fresh_min": 2, "sections": [{"id": "papers", "label": "Papers & research", "color": "blue",
                                      "media": ["papers", "research_orgs"], "per_day": 3, "freshness": "fresh"},
                                     {"id": "writing", "label": "Good writing", "color": "green",
                                      "media": ["substack", "blogs"], "per_day": 2, "freshness": "mixed"}]}
    return {"version": 1, "persona": p["id"], "per_day": p.get("per_day", 5), "sections": p["sections"],
            "media": p.get("media", MEDIA), "interests": {"core": [], "recent": [], "occasional": [], "avoid": []},
            "people": [], "imports": {}, "backlogs": p.get("backlogs", []), "fresh_min": p.get("fresh_min", 2),
            "impact": "support", "budget": {"usd_per_day": 0.5, "runner": "claude-cli"}, "tuning": {"pairs": []},
            "steer_log": []}


_warned: list = []


def load_profile() -> dict:
    for p in [Ctx.profile_path, Ctx.me / "profile.yaml", CONFIG / "profile.example.yaml", EXAMPLES / "profile.yaml"]:
        if p and p.exists():
            prof = read_yaml(p, {}) or {}
            if p != Ctx.me / "profile.yaml" and p != Ctx.profile_path and not _warned:
                log(f"(no me/profile.yaml; using {p.relative_to(p.parents[1])})")
                _warned.append(1)
            break
    else:
        log("(no profile found; using the default researcher persona)")
        prof = default_profile()
    return normalise_profile(prof)


def normalise_profile(prof: dict) -> dict:
    base = default_profile(prof.get("persona") or "researcher")
    if not prof.get("sections"):
        prof["sections"] = base["sections"]
    for k, v in base.items():
        prof.setdefault(k, v)
    ints = prof.get("interests") or {}
    for k in ("core", "recent", "occasional", "avoid"):
        ints[k] = ints.get(k) or []
    prof["interests"] = ints
    prof["budget"] = {**base["budget"], **(prof.get("budget") or {})}
    seen = set()
    for i, s in enumerate(prof["sections"]):
        s.setdefault("label", s["id"].title())
        s.setdefault("color", ["blue", "orange", "green", "violet", "teal", "amber", "red", "pink"][i % 8])
        s.setdefault("media", [])
        s.setdefault("per_day", 1)
        s.setdefault("freshness", "fresh")
        seen.add(s["id"])
    if not prof.get("media"):
        prof["media"] = sorted({m for s in prof["sections"] for m in s["media"]})
    return prof


# ---------- sources ----------

def sources_file():
    for p in [Ctx.sources_path, Ctx.me / "sources.yaml", CONFIG / "sources.example.yaml"]:
        if p and p.exists():
            return p
    return None


def infer_type(src: dict) -> str:
    t = (src.get("type") or src.get("format") or "").lower()
    if t in SOURCE_TYPES:
        return t
    u = src.get("url") or ""
    h = host_of(u)
    if "youtube.com/feeds" in u:
        return "youtube"
    if "arxiv.org" in h or src.get("categories"):
        return "arxiv_api"
    if h.endswith("nber.org"):
        return "nber"
    if h == "nep.repec.org":
        return "repec_nep"
    if h.endswith("substack.com") or src.get("substack"):
        return "substack"
    if t == "podcast" or src.get("podcast"):
        return "podcast"
    return "rss"


def infer_media(src: dict, group: str) -> str:
    if src.get("media") in MEDIA:
        return src["media"]
    t = src["type"]
    if t == "youtube":
        return "youtube"
    if t == "podcast":
        return "podcasts"
    if t in ("arxiv_api", "nber", "repec_nep"):
        return "papers"
    if group in MEDIA:
        return group
    if group in ("research_orgs", "labs", "orgs"):
        return "research_orgs"
    if t == "substack":
        return "substack"
    return "blogs"


def section_for(src: dict, group: str, prof: dict) -> str | None:
    ids = [s["id"] for s in prof["sections"]]
    if src.get("section") in ids:
        return src["section"]
    if LEGACY_SECTION.get(group) in ids:
        return LEGACY_SECTION[group]
    for s in prof["sections"]:
        if src["media"] in s["media"]:
            return s["id"]
    return None


def load_sources(prof: dict, include_off=False) -> list[dict]:
    """Flatten groups into a list of sources with type, media, section and role filled in."""
    p = sources_file()
    if not p:
        log("no sources file (me/sources.yaml or config/sources.example.yaml)")
        return []
    cfg = read_yaml(p, {}) or {}
    out = []
    for group, rows in cfg.items():
        if not isinstance(rows, list):
            continue
        for s in rows:
            if not isinstance(s, dict) or not (s.get("url") or s.get("categories")):
                continue
            s = dict(s)
            s["group"] = group
            s["type"] = infer_type(s)
            s["media"] = infer_media(s, group)
            role = s.get("role") or ("curator" if group == "curators" else "backlog" if group in ("backlog", "backlogs") else "item")
            s["role"] = role
            s["name"] = s.get("name") or host_of(s.get("url", "")) or "source"
            if role == "item":
                if s["media"] not in prof["media"] and not include_off:
                    continue
                s["section"] = section_for(s, group, prof)
                if not s["section"] and not include_off:
                    continue
            out.append(s)
    return out


def short_source(name: str) -> str:
    """'RePEc NEP-AIN (econ WPs on AI, hand-curated weekly)' -> 'RePEc NEP-AIN'."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", name or "").strip()
