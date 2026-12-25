"""Topic tags for the reader (Contract 3 `topics`). From profile.topics if set, else made once from the
interests (cheap model, or a keyword heuristic) and cached until the interests change."""
from __future__ import annotations

import hashlib
import json
import re

from .common import Ctx, log, read_json, slug, write_json
from .llm import BudgetExceeded, LLMError

GLYPHS = ["auto", "jobs", "firms", "caps", "policy", "growth", "life", "craft", "bio", "paper", "report",
          "essay", "talk", "book", "sun", "week", "tune", "link", "shelf"]
# (id, glyph, label, pattern): plain labels for the no-model path
KEYWORDS = [("jobs", "jobs", "Jobs & workers", r"labou?r|jobs?\b|worker|employ|wage|hiring"),
            ("caps", "caps", "Capabilities & evals", r"capabilit|eval|benchmark|scal|forecast|agents?\b"),
            ("firms", "firms", "Firms & orgs", r"firms?\b|org|compan|manag|hierarch|team"),
            ("auto", "auto", "Automation & tasks", r"automat|tasks?\b|robot"),
            ("growth", "growth", "Growth & macro", r"growth|macro|productiv|inequal"),
            ("policy", "policy", "Policy & governance", r"policy|govern|regulat|law\b|safety|security"),
            ("bio", "bio", "Bio & health", r"bio|health|medic|pandemic"),
            ("life", "life", "Living well", r"life|psych|wellbeing|meaning|relationship|living"),
            ("craft", "craft", "Thinking & craft", r"writ|think|craft|learn|method|science")]
STOP = {"how", "the", "a", "an", "of", "and", "in", "on", "for", "with", "to", "what", "why", "new", "about"}


def _key(prof):
    i = prof["interests"]
    return hashlib.sha1(json.dumps([i["core"], i["recent"], i["occasional"]], sort_keys=True, default=str).encode()).hexdigest()[:10]


def heuristic(prof) -> dict:
    out = {}
    stmts = [str(x) for x in prof["interests"]["core"] + prof["interests"]["recent"]] + \
            [str(o.get("topic") if isinstance(o, dict) else o) for o in prof["interests"]["occasional"]]
    for s in stmts:
        if len(out) >= 8:
            break
        found = sorted((m.start(), tid, g, lab) for tid, g, lab, rx in KEYWORDS if (m := re.search(rx, s, re.I)))
        hit = next(((tid, g, lab) for _, tid, g, lab in found if tid not in out), None) or \
            (found and (found[0][1], found[0][2], found[0][3])) or None
        if hit:
            tid, g, lab = hit
        else:
            words = [w for w in re.findall(r"[A-Za-z][\w'-]+", s) if w.lower() not in STOP]
            if not words:
                continue
            lab = " ".join(words[:2]).capitalize()
            tid, g = slug(words[0], 12), "craft"
            if tid in out:
                out[tid]["match"] += " " + s
                continue
        out.setdefault(tid, {"label": lab, "glyph": g, "match": ""})
        out[tid]["match"] = (out[tid]["match"] + " " + s).strip()
    out["other"] = {"label": "Other", "glyph": "link", "match": ""}
    return out


def ensure(prof, runner=None) -> dict:
    if prof.get("topics"):
        t = prof["topics"]
        if isinstance(t, list):
            t = {x["id"]: {"label": x.get("label", x["id"]), "glyph": x.get("glyph", "craft")} for x in t}
        return t
    c = read_json(Ctx.cache("topics.json"), {}) or {}
    if c.get("key") == _key(prof) and c.get("topics") and (c.get("by") == "llm" or not (runner and runner.enabled)):
        return c["topics"]
    topics, by = None, "heuristic"
    stmts = prof["interests"]["core"] + prof["interests"]["recent"]
    if runner and runner.enabled and stmts:
        try:
            d = runner.json("topics", "topics", {"interests": "\n".join(f"- {x}" for x in stmts + [
                o.get("topic") if isinstance(o, dict) else o for o in prof["interests"]["occasional"]]),
                "glyphs": ", ".join(GLYPHS)}, max_tokens=800)
            topics = {slug(t["id"], 16): {"label": t["label"][:28], "glyph": t["glyph"] if t.get("glyph") in GLYPHS else "craft"}
                      for t in d["topics"] if t.get("id") and t.get("label")}
            for k in [k for k, v in topics.items() if v["label"].strip().lower() in ("other", "misc", "everything else") and k != "other"]:
                topics.pop(k)
            topics.setdefault("other", {"label": "Other", "glyph": "link"})
            by = "llm"
        except (BudgetExceeded, LLMError, KeyError, TypeError) as ex:
            log(f"topics: {ex}; using keyword topics")
    if not topics:
        topics = heuristic(prof)
    write_json(Ctx.cache("topics.json"), {"key": _key(prof), "topics": topics, "by": by})
    return topics


def nearest(items, topics) -> dict[str, str]:
    """No-model topic assignment by TF-IDF against topic labels and their source statements."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity
    ids = [t for t in topics if t != "other"]
    if not ids or not items:
        return {it["id"]: "other" for it in items}
    q = [f"{topics[t]['label']} {topics[t].get('match', '')}" for t in ids]
    d = [f"{it['title']} {it.get('summary', '')[:600]}" for it in items]
    X = TfidfVectorizer(stop_words="english", sublinear_tf=True).fit_transform(d + q)
    S = cosine_similarity(X[:len(d)], X[len(d):])
    return {it["id"]: (ids[int(S[k].argmax())] if S[k].max() > 0.02 else "other") for k, it in enumerate(items)}
