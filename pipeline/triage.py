"""triage: cheap prefilter over everything, then a cheap-model pass over the top few hundred.

1. Hard filter: short `avoid` phrases (3 words or fewer) matched in title/snippet.
2. TF-IDF similarity to the profile's interests and to liked items (minus skipped), small boosts for
   curator links and followed people. No embeddings, no network.
3. The cheap model (Haiku by default) scores fit 0-10 with a one-line reason, in batches.
4. Shortlist (~40) for the judge, with every section and fresh items represented.

Writes me/triage.json: {date, items: {id: {pre, fit, reason, avoid, occasional}}, shortlist: [ids]}.
"""
from __future__ import annotations

import json
import re

from .common import Ctx, age_days, log, read_json, trim_words, write_json
from .llm import BudgetExceeded, LLMError

BATCH = 50


def profile_text(prof: dict, short=False) -> str:
    i = prof["interests"]
    lines = [f"Persona: {prof.get('persona')}"]
    if i["core"]:
        lines.append("Core interests:\n" + "\n".join(f"- {x}" for x in i["core"]))
    if i["recent"]:
        lines.append("Recent interests:\n" + "\n".join(f"- {x}" for x in i["recent"]))
    if i["occasional"]:
        lines.append("Occasional (only if exceptional):\n" + "\n".join(
            f"- {o.get('topic') if isinstance(o, dict) else o} (bar: {o.get('bar', 'high') if isinstance(o, dict) else 'high'})"
            for o in i["occasional"]))
    if i["avoid"]:
        lines.append("Avoid:\n" + "\n".join(f"- {x}" for x in i["avoid"]))
    secs = []
    for s in prof["sections"]:
        kinds = f"; prefers {', '.join(s['kinds'])}" if s.get("kinds") else ""
        secs.append(f"- {s['id']}: {s['label']} ({s.get('freshness')}{kinds})")
    lines.append("Sections:\n" + "\n".join(secs))
    # Steering from the reader's Tune box (or the agent): applies from the next run, even before an agent
    # folds it into the interests above. Undone entries are dropped; an "Undo: …" entry cancels its change.
    undone = {str(s.get("change", ""))[6:] for s in prof.get("steer_log") or []
              if isinstance(s, dict) and str(s.get("change", "")).startswith("Undo: ")}
    steer = [s for s in prof.get("steer_log") or [] if isinstance(s, dict)
             and s.get("status") not in ("undone", "rejected") and (s.get("change") or s.get("said"))
             and not str(s.get("change", "")).startswith("Undo: ") and s.get("change") not in undone]
    if steer:
        lines.append("Steering from the reader (most recent last; follow it):\n" + "\n".join(
            f"- {s.get('change') or s.get('said')}" for s in steer[-8:]))
    if prof.get("people") and not short:
        lines.append("Follows: " + ", ".join(p.get("name", "") for p in prof["people"][:30] if isinstance(p, dict)))
    ex = read_json(Ctx.cache("examples.json"), {}) or {}
    if ex.get("liked") and not short:
        lines.append("Recently liked (weigh the stated reason and ratings over surface similarity):\n"
                     + "\n".join(example_line(x, "liked for") for x in sorted(ex["liked"], key=lambda x: not x.get("why"))[:8]))
    if ex.get("skipped") and not short:
        lines.append("Recently skipped:\n"
                     + "\n".join(example_line(x, "put off by") for x in sorted(ex["skipped"], key=lambda x: not x.get("why"))[:6]))
    return "\n".join(lines)


def example_line(x: dict, verb: str) -> str:
    bits = [f"{verb} {x['why']}"] if x.get("why") else []
    if x.get("rated"):
        bits.append(f"rated {x['rated']}")
    return f"- {x['title']}" + (f" ({'; '.join(bits)})" if bits else "")


def text_of(it):
    return f"{it.get('title', '')}. {it.get('title', '')}. {it.get('summary', '')[:900]}"


def avoid_hit(it, prof) -> bool:
    t = (it.get("title", "") + " " + it.get("summary", "")[:400]).lower()
    for a in prof["interests"]["avoid"]:
        a = str(a).strip().lower()
        if a and len(a.split()) <= 3 and re.search(r"\b" + re.escape(a) + r"\b", t):
            return True
    return False


def prefilter(items, prof) -> dict[str, dict]:
    """TF-IDF score per item, plus the interest it is closest to (used as the no-LLM reason)."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    i = prof["interests"]
    queries = [str(x) for x in i["core"] + i["recent"]]
    queries += [str(o.get("topic") if isinstance(o, dict) else o) for o in i["occasional"]]
    for s in prof["sections"]:
        queries += [f"{s['label']} {' '.join(s.get('kinds') or [])}"]
    ex = read_json(Ctx.cache("examples.json"), {}) or {}
    liked = [f"{x['title']}. {x.get('summary', '')}" for x in ex.get("liked", [])]
    skipped = [f"{x['title']}. {x.get('summary', '')}" for x in ex.get("skipped", [])]
    docs = [text_of(it) for it in items]
    if not docs:
        return {}
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True, min_df=1, max_features=60000)
    X = vec.fit_transform(docs + queries + liked + skipped)
    D = X[:len(docs)]
    Q = X[len(docs):len(docs) + len(queries)]
    L = X[len(docs) + len(queries):len(docs) + len(queries) + len(liked)]
    S = X[len(docs) + len(queries) + len(liked):]
    sq = cosine_similarity(D, Q) if Q.shape[0] else None
    sl = cosine_similarity(D, L) if L.shape[0] else None
    ss = cosine_similarity(D, S) if S.shape[0] else None
    people = {str(p.get("name", "")).lower() for p in prof.get("people") or [] if isinstance(p, dict) and p.get("name")}
    out = {}
    nq = len(i["core"]) + len(i["recent"]) + len(i["occasional"])  # interest statements (not section labels)
    for k, it in enumerate(items):
        best = int(sq[k][:nq].argmax()) if sq is not None and nq else -1
        s = 0.65 * (float(sq[k].max()) if sq is not None else 0.0)
        if sl is not None:
            s += 0.30 * float(sl[k].max())
        if ss is not None:
            s -= 0.20 * float(ss[k].max())
        ex_ = it.get("extra") or {}
        s += 0.04 * min(3, len(ex_.get("curators") or []))
        au = " ".join(it.get("authors") or []).lower() + " " + (it.get("source") or "").lower()
        if any(p and p in au for p in people):
            s += 0.08
        a = age_days(it.get("date"))
        if a is not None and a <= 7 and not it.get("backlog"):
            s += 0.01
        if it.get("backlog"):
            s += 0.002 * min(10, (ex_.get("reactions") or 0) / 300)
        near = queries[best] if best >= 0 and float(sq[k][best]) > 0.03 else ""
        out[it["id"]] = {"pre": round(s, 4), "near": near}
    return out


def heuristic_fit(pre: dict) -> dict[str, dict]:
    """Map prefilter scores to a 0-10 fit by rank, with a plain reason."""
    ranked = sorted(pre.items(), key=lambda kv: -kv[1]["pre"])
    n = max(1, len(ranked))
    out = {}
    for r, (iid, v) in enumerate(ranked):
        pct = 1 - r / n
        fit = round(2 + 7 * pct ** 2, 1) if v["pre"] > 0 else 1.0
        if v.get("near") and v["pre"] > 0.02:
            reason = f"Close to: {trim_words(v['near'], 9)}"
        else:
            reason, fit = "Weak match to your interests", min(fit, 4.5)
        out[iid] = {"pre": v["pre"], "fit": fit, "reason": reason, "avoid": False, "occasional": None, "by": "tfidf"}
    return out


def _validate(ids):
    def v(d):
        rows = d.get("items") if isinstance(d, dict) else d
        if not isinstance(rows, list):
            raise ValueError("items missing")
        got = {}
        for r in rows:
            if isinstance(r, dict) and r.get("id") in ids:
                got[r["id"]] = {"fit": max(0.0, min(10.0, float(r.get("fit", 0)))),
                                "reason": str(r.get("reason") or "")[:140], "avoid": bool(r.get("avoid")),
                                "occasional": r.get("occasional") or None}
        if len(got) < 0.6 * len(ids):
            raise ValueError(f"only {len(got)}/{len(ids)} ids")
        return got
    return v


def llm_triage(cands, prof, runner, res):
    ptxt = profile_text(prof)
    sec_label = {s["id"]: s["id"] for s in prof["sections"]}
    n_ok = 0
    for b in range(0, len(cands), BATCH):
        chunk = cands[b:b + BATCH]
        lines = [f"{it['id']} | {sec_label.get(it.get('section'), '')} | {it.get('source', '')[:30]} | "
                 f"{it['title'][:160]} | {trim_words(it.get('summary', ''), 45)}".replace("\n", " ") for it in chunk]
        try:
            got = runner.json("triage", "triage", {"profile": ptxt, "items": "\n".join(lines)},
                              max_tokens=60 * len(chunk) + 400, validate=_validate({it["id"] for it in chunk}))
        except BudgetExceeded as ex:
            log(f"triage: {ex}; the rest use the prefilter")
            break
        except LLMError as ex:
            log(f"triage batch failed: {ex}; prefilter used for it")
            continue
        for iid, v in got.items():
            res[iid].update(v)
            res[iid]["by"] = "llm"
        n_ok += len(got)
    return n_ok


def _age(it) -> int:
    a = age_days(it.get("date"))
    return 999 if a is None else a


def shortlist(items, res, prof, n=40) -> list[str]:
    """Top n by fit, but with each section and fresh items represented, and specials kept."""
    by_id = {it["id"]: it for it in items}
    ok = [i for i in res if not res[i].get("avoid") and i in by_id]
    ranked = sorted(ok, key=lambda i: (-res[i]["fit"], -res[i]["pre"]))
    picked: list[str] = []
    for s in prof["sections"]:
        need = max(6, 3 * int(s.get("per_day", 1)))
        sec = [i for i in ranked if by_id[i].get("section") == s["id"]]
        if s.get("freshness") == "fresh":
            sec = [i for i in sec if not by_id[i].get("backlog")]
        picked += [i for i in sec[:need] if i not in picked]
    fresh = [i for i in ranked if not by_id[i].get("backlog") and _age(by_id[i]) <= 7]
    picked += [i for i in fresh[: 3 * int(prof.get("fresh_min", 2))] if i not in picked]
    picked += [i for i in ranked if res[i].get("occasional") and res[i]["fit"] >= 7 and i not in picked][:3]
    for i in ranked:
        if len(picked) >= n:
            break
        if i not in picked:
            picked.append(i)
    return picked[:max(n, len(prof["sections"]) * 4)]


def run(items, prof, runner, top=200, n_short=40):
    cands = [it for it in items if not avoid_hit(it, prof)]
    slow = {s["id"] for s in prof["sections"] if s.get("freshness") in ("mixed", "timeless")}
    cands = [it for it in cands if not it.get("backlog") or it.get("section") in slow]
    log(f"triage: {len(items)} items, {len(items) - len(cands)} filtered (avoid / backlog for fresh sections)")
    pre = prefilter(cands, prof)
    res = heuristic_fit(pre)
    by_id = {it["id"]: it for it in cands}
    # top few hundred go to the model, with per-section floors so no column starves
    ranked = sorted(res, key=lambda i: -res[i]["pre"])
    send = []
    for s in prof["sections"]:
        send += [i for i in ranked if by_id[i].get("section") == s["id"]][: max(25, top // (2 * len(prof["sections"])))]
    send += [i for i in ranked if i not in send]
    send = list(dict.fromkeys(send))[:top]
    n_llm = 0
    if runner and runner.enabled:
        n_llm = llm_triage([by_id[i] for i in send], prof, runner, res)
        # items the model did not see sit below anything it rated 5+
        for i in res:
            if res[i]["by"] == "tfidf":
                res[i]["fit"] = min(res[i]["fit"], 4.0)
    sl = shortlist(cands, res, prof, n_short)
    write_json(Ctx.file("triage.json"), {"date": Ctx.today.isoformat(), "items": res, "shortlist": sl,
                                         "n_llm": n_llm, "n": len(cands)})
    log(f"triage: {n_llm} scored by model, shortlist {len(sl)}")
    return res, sl


def main(a):
    from .config import load_profile
    from .enrich import load_items
    from .llm import Runner
    prof = load_profile()
    runner = Runner(prof, enabled=not a.no_llm)
    items = load_items()
    if a.limit:
        items = items[: a.limit]
    run(items, prof, runner, top=a.top)
    if runner.calls:
        log(runner.summary())
    return 0
