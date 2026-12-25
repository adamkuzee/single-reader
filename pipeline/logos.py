"""Source logos: Substack/podcast feed image, else apple-touch-icon, else favicon. Cached in me/cache/logos/.

map.json: {source name: filename | null, "_checked": {source: date}}. Misses are retried after 30 days.
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

from .common import Ctx, get, host_of, log, read_json, slug, write_json

EXT = {"image/png": "png", "image/jpeg": "jpg", "image/jpg": "jpg", "image/webp": "webp", "image/gif": "gif",
       "image/svg+xml": "svg", "image/x-icon": "ico", "image/vnd.microsoft.icon": "ico"}
SKIP_HOSTS = {"export.arxiv.org", "rss.arxiv.org", "arxiv.org", "nep.repec.org", "back.nber.org", "raw.githubusercontent.com"}
KNOWN_HOME = {"raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic": "https://www.anthropic.com"}


def _icons(page: str, base: str) -> list[str]:
    out = []
    links = re.findall(r"<link\b[^>]*>", page or "", re.I)
    for pref in ("apple-touch-icon", "icon"):
        for l in links:
            rel = re.search(r'rel=["\']([^"\']+)["\']', l, re.I)
            href = re.search(r'href=["\']([^"\']+)["\']', l, re.I)
            if rel and href and pref in rel.group(1).lower().split():
                out.append(urllib.parse.urljoin(base, href.group(1)))
    og = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', page or "", re.I)
    if og and "youtube.com" in base:
        return [re.sub(r"=s\d+-", "=s160-", og.group(1))]  # the channel avatar; the page icons are YouTube's own
    return out


def candidates(name: str, meta: dict) -> list[str]:
    url = meta.get("url") or ""
    t = meta.get("type")
    out = []
    if meta.get("image") and (t in ("substack", "podcast") or "substackcdn" in meta["image"]):
        out.append(meta["image"])
    home = meta.get("home") or ""
    for k, v in KNOWN_HOME.items():
        if k in url:
            home = v
    if t == "youtube" or "youtube.com" in url:
        m = re.search(r"channel_id=([\w-]+)", url)
        if m:
            home = f"https://www.youtube.com/channel/{m.group(1)}"
    if not home and url and host_of(url) not in SKIP_HOSTS:
        p = urllib.parse.urlparse(url)
        home = f"{p.scheme}://{p.netloc}/"
    if home and host_of(home) not in SKIP_HOSTS:
        try:
            out += _icons(get(home, timeout=20).text, home)
        except Exception:
            pass
        p = urllib.parse.urlparse(home)
        out.append(f"{p.scheme}://{p.netloc}/favicon.ico")
    if meta.get("image") and meta["image"] not in out:
        out.append(meta["image"])
    return out


def download(url: str, base: str) -> str | None:
    try:
        r = get(url, timeout=20)
    except Exception:
        return None
    ct = (r.headers.get("content-type") or "").split(";")[0].strip().lower()
    ext = EXT.get(ct) or (url.rsplit(".", 1)[-1].lower()[:4] if "." in url.rsplit("/", 1)[-1] else None)
    if ext not in EXT.values() or len(r.content) < 200 or len(r.content) > 600_000:
        return None
    fn = f"{base}.{ext}"
    Ctx.cache("logos", fn).write_bytes(r.content)
    return fn


def ensure(names, prof=None) -> dict:
    mp = read_json(Ctx.cache("logos", "map.json"), {}) or {}
    checked = mp.setdefault("_checked", {})
    feeds = read_json(Ctx.cache("feeds.json"), {}) or {}
    stale = (Ctx.today - dt.timedelta(days=30)).isoformat()
    got = 0
    for n in sorted(names):
        if mp.get(n) and Ctx.cache("logos", mp[n]).exists():
            continue
        if n in mp and checked.get(n, "") > stale:
            continue
        meta = feeds.get(n) or {}
        if not meta and n.startswith(("arXiv", "RePEc", "NBER")):
            continue
        fn = None
        for u in candidates(n, meta):
            fn = download(u, slug(n))
            if fn:
                mp.setdefault("_url", {})[n] = u
                break
        mp[n] = fn
        checked[n] = Ctx.today.isoformat()
        got += bool(fn)
    write_json(Ctx.cache("logos", "map.json"), mp)
    if got:
        log(f"logos: {got} new")
    return mp


def remote_for(name: str) -> str | None:
    u = ((read_json(Ctx.cache("logos", "map.json"), {}) or {}).get("_url") or {}).get(name)
    return u if u and u.startswith("https://") else None


def logo_for(name: str) -> str | None:
    mp = read_json(Ctx.cache("logos", "map.json"), {}) or {}
    fn = mp.get(name)
    return fn if fn and Ctx.cache("logos", fn).exists() else None
