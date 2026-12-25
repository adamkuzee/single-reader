"""Shared paths, I/O and HTTP helpers.

Everything personal lives under ME (default <repo>/me, override with --me or DAILY_READS_ME).
Feed and page content is untrusted text: it is stored and shown, never executed or followed.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
import yaml

try:
    import certifi
    VERIFY = certifi.where()
except Exception:  # pragma: no cover
    VERIFY = True

APP = Path(__file__).resolve().parent.parent          # the repo root
PROMPTS = Path(__file__).resolve().parent / "prompts"
CONFIG = APP / "config"
EXAMPLES = APP / "examples"
SITE_PUBLIC = APP / "site" / "public"

# A generic client name only: no personal contact details go out in requests.
UA = {"User-Agent": "Mozilla/5.0 (compatible; daily-reads/1.0; personal feed reader)"}

MEDIA = ["papers", "research_orgs", "substack", "blogs", "news", "youtube", "podcasts"]
COLORS = ["blue", "orange", "green", "violet", "red", "teal", "amber", "pink"]


class Ctx:
    """Where things are for this run. Set once from the CLI."""
    me: Path = Path(os.environ.get("DAILY_READS_ME", APP / "me"))
    profile_path: Path | None = None
    sources_path: Path | None = None
    today: dt.date = dt.date.today()
    verbose: bool = True

    @classmethod
    def cache(cls, *parts) -> Path:
        p = cls.me.joinpath("cache", *parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    @classmethod
    def file(cls, name) -> Path:
        cls.me.mkdir(parents=True, exist_ok=True)
        return cls.me / name


def log(*a):
    if Ctx.verbose:
        print(*a, file=sys.stderr, flush=True)


# ---------- text ----------

def clean(s, n=1200):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s or "", flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(re.sub(r"\s+", " ", s)).strip()
    return s[:n]


def norm_title(t: str) -> str:
    """Normalised title used for dedupe: lowercase, letters and digits only, first 80 chars."""
    t = re.sub(r"\s+--\s+by\s+.*$", "", t or "", flags=re.I)  # NBER appends ' -- by Authors'
    t = html.unescape(t).lower()
    t = re.sub(r"[^\w]+", "", t, flags=re.U).replace("_", "")
    return t[:80]


def item_id(url: str, title: str = "") -> str:
    return hashlib.sha1((url or title or "").encode()).hexdigest()[:12]


def slug(s: str, n=40) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:n] or "x"


def words(s: str) -> int:
    return len((s or "").split())


def trim_words(s: str, n: int) -> str:
    w = (s or "").split()
    return " ".join(w[:n]) + ("…" if len(w) > n else "")


# ---------- dates ----------

def parse_date(s) -> dt.date | None:
    if not s:
        return None
    if isinstance(s, dt.datetime):
        return s.date()
    if isinstance(s, dt.date):
        return s
    s = str(s).strip()
    m = re.match(r"(\d{4})[-/](\d{1,2})(?:[-/](\d{1,2}))?", s)
    if m:
        try:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))
        except ValueError:
            return None
    if re.fullmatch(r"\d{4}", s):
        return dt.date(int(s), 1, 1)
    return None


def age_days(d, today: dt.date | None = None) -> int | None:
    d = parse_date(d)
    if not d:
        return None
    return ((today or Ctx.today) - d).days


# ---------- files ----------

def read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text())
    except Exception:
        return default


def write_json(p: Path, obj, indent=1):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent))
    tmp.replace(p)


def read_jsonl(p: Path):
    out = []
    try:
        for line in Path(p).open():
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    except FileNotFoundError:
        pass
    return out


def write_jsonl(p: Path, rows):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def read_yaml(p: Path, default=None):
    try:
        return yaml.safe_load(Path(p).read_text()) or default
    except FileNotFoundError:
        return default


def write_yaml(p: Path, obj):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(obj, sort_keys=False, allow_unicode=True, width=120))


# ---------- http ----------

_last: dict[str, float] = {}


def get(url, timeout=30, min_gap=0.0, **kw) -> requests.Response:
    """GET with a generic UA. min_gap spaces out requests to the same host (arXiv asks for 3s)."""
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url)
    if min_gap:
        wait = _last.get(host, 0) + min_gap - time.time()
        if wait > 0:
            time.sleep(wait)
    headers = dict(UA)
    headers.update(kw.pop("headers", {}) or {})
    try:
        r = requests.get(url, headers=headers, timeout=timeout, verify=VERIFY, **kw)
    finally:
        _last[host] = time.time()
    r.raise_for_status()
    return r


def host_of(url: str) -> str:
    m = re.match(r"https?://([^/?#]+)", url or "")
    return (m.group(1).lower() if m else "").removeprefix("www.")
