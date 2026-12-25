"""import_follows: bring in what the user already follows.

  --substack HANDLE      public profile -> subscriptions -> each publication's /feed
                         (https://substack.com/api/v1/user/<handle>/public_profile; only public subscriptions)
  --opml FILE            any feed reader export
  --x "a b c" | --x-file handles.txt   X handles -> names, plus a Substack or blog feed where one is findable
  --x-archive following.js             X data export; holds account ids only. Ids are resolved to handles,
                                       names and websites when X_BEARER_TOKEN is set (X API v2), else listed
                                       for the agent to look up.

Found feeds are verified (discover.normalise) and added to me/sources.yaml with --add (default on);
people go into profile `people` and handles into `imports`. Prints a JSON report for the agent.
"""
from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET

from .common import Ctx, get, log, read_json, read_yaml, write_json, write_yaml
from .config import load_profile
from .discover import add_sources, normalise


def substack_subs(handle: str) -> list[dict]:
    handle = handle.lstrip("@").strip()
    d = get(f"https://substack.com/api/v1/user/{handle}/public_profile", timeout=30).json()
    out = []
    feeds = read_json(Ctx.cache("feeds.json"), {}) or {}
    for s in d.get("subscriptions") or []:
        p = s.get("publication") or {}
        host = p.get("custom_domain") or (f"{p['subdomain']}.substack.com" if p.get("subdomain") else None)
        if not host:
            continue
        name = (p.get("name") or host)[:60]
        out.append({"name": name, "url": f"https://{host}/feed", "type": "substack", "media": "substack", "ok": True,
                    "note": (p.get("hero_text") or "")[:120] or None})
        if p.get("logo_url"):
            feeds.setdefault(name, {}).update({"image": p["logo_url"], "home": f"https://{host}", "type": "substack",
                                               "url": f"https://{host}/feed"})
    write_json(Ctx.cache("feeds.json"), feeds)
    if d.get("subscriptionsTruncated"):
        log("  substack: the public list is truncated; the rest are not visible without login")
    return out


def opml(path: str) -> list[dict]:
    out = []
    for el in ET.parse(path).iter("outline"):
        u = el.get("xmlUrl")
        if u:
            out.append({"input": u, "name": (el.get("title") or el.get("text") or "")[:60], "url": u})
    return out


def x_handles_from(text: str) -> list[str]:
    hs = re.findall(r"(?:x\.com/|twitter\.com/|@)?([A-Za-z0-9_]{1,15})", text or "")
    bad = {"https", "http", "www", "com", "x", "twitter", "intent", "user"}
    return list(dict.fromkeys(h for h in hs if h.lower() not in bad))


def x_archive_ids(path: str) -> list[str]:
    t = open(path).read()
    t = t[t.find("["):]
    try:
        rows = json.loads(t)
    except json.JSONDecodeError:
        return re.findall(r'"accountId"\s*:\s*"(\d+)"', t)
    return [r.get("following", r).get("accountId") for r in rows if isinstance(r, dict)]


def x_api_users(ids=None, handles=None) -> list[dict]:
    tok = os.environ.get("X_BEARER_TOKEN")
    if not tok:
        return []
    out = []
    keys = ids or handles or []
    for k in range(0, len(keys), 100):
        chunk = keys[k:k + 100]
        url = ("https://api.x.com/2/users?ids=" + ",".join(chunk)) if ids else ("https://api.x.com/2/users/by?usernames=" + ",".join(chunk))
        try:
            d = get(url + "&user.fields=name,username,url,description,entities", timeout=30,
                    headers={"Authorization": f"Bearer {tok}"}).json()
        except Exception as ex:
            log(f"  X API: {str(ex)[:100]}")
            break
        for u in d.get("data", []):
            site = None
            for e in ((u.get("entities") or {}).get("url") or {}).get("urls", []):
                site = e.get("expanded_url") or site
            out.append({"handle": u.get("username"), "name": u.get("name"), "site": site,
                        "bio": (u.get("description") or "")[:160]})
    return out


def find_writing(person: dict) -> dict | None:
    """Try the person's website, then <handle>.substack.com. Returns a verified source or None."""
    tries = []
    if person.get("site"):
        tries.append(person["site"])
    for m in re.findall(r"([a-z0-9-]+\.substack\.com)", (person.get("bio") or "").lower()):
        tries.append(f"https://{m}")
    if person.get("handle"):
        tries.append(f"https://{person['handle'].lower().replace('_', '')}.substack.com")
    for t in tries:
        r = normalise(t)
        if r.get("ok") and r.get("media") not in ("youtube",):
            r["person"] = person.get("name") or person.get("handle")
            return r
    return None


def main(a):
    prof = load_profile()
    found, people, report = [], [], {}
    if a.substack:
        subs = substack_subs(a.substack)
        found += subs
        report["substack"] = len(subs)
        log(f"import: {len(subs)} public Substack subscriptions for @{a.substack}")
    if a.opml:
        rows = opml(a.opml)
        ver = [normalise(r["url"]) | ({"name": r["name"]} if r["name"] else {}) for r in rows]
        found += ver
        report["opml"] = {"outlines": len(rows), "verified": sum(r["ok"] for r in ver)}
    handles = []
    if a.x:
        handles += x_handles_from(" ".join(a.x))
    if a.x_file:
        handles += x_handles_from(open(a.x_file).read())
    ids = x_archive_ids(a.x_archive) if a.x_archive else []
    if handles or ids:
        users = x_api_users(ids=ids) if ids else x_api_users(handles=handles)
        if not users:
            users = [{"handle": h} for h in handles]
        if ids and not os.environ.get("X_BEARER_TOKEN"):
            report["x_unresolved_ids"] = ids
            log(f"import: following.js has {len(ids)} account ids and no handles; set X_BEARER_TOKEN to resolve "
                "them, or paste handles with --x")
        n_found = 0
        for u in users[: a.limit or 300]:
            people.append({"name": u.get("name") or u.get("handle"), "url": f"https://x.com/{u['handle']}" if u.get("handle") else None,
                           "note": "follows on X"})
            w = find_writing(u)
            if w:
                found.append(w)
                n_found += 1
        report["x"] = {"people": len(users), "with_feed": n_found}
    report["verified"] = sum(1 for f in found if f.get("ok"))
    print(json.dumps({"report": report, "sources": [{k: f.get(k) for k in ("name", "url", "type", "ok", "person", "error")} for f in found],
                      "people": people}, indent=1, ensure_ascii=False))
    if not a.dry_run:
        n = add_sources(found, a.group)
        p = Ctx.me / "profile.yaml"
        if p.exists() and (people or a.substack or handles):
            raw = read_yaml(p, {}) or {}
            have = {x.get("name") for x in raw.get("people") or [] if isinstance(x, dict)}
            raw["people"] = (raw.get("people") or []) + [x for x in people if x["name"] not in have]
            imp = raw.get("imports") or {}
            if a.substack:
                imp["substack_handle"] = a.substack
            if handles:
                imp["x_handles"] = sorted(set((imp.get("x_handles") or []) + handles))
            if a.opml:
                imp["opml"] = a.opml
            raw["imports"] = imp
            write_yaml(p, raw)
        log(f"import: added {n} sources to me/sources.yaml" + (f", {len(people)} people to the profile" if people else ""))
    return 0
