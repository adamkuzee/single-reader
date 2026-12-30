// daily-reads worker: serves site/public as static assets and adds a small /api.
//
//   GET  /api/health                 no auth. {ok, service:"daily-reads", storage, auth}
//   POST /api/events                 auth. Body: {events:[...]}, a JSON array, or JSONL. Contract 4 events.
//   GET  /api/events?since=<ts>      auth. Events stored after <ts> (ISO time or epoch ms).
//                                    JSON {events, count, until} by default; JSONL with ?format=jsonl
//                                    or Accept: application/x-ndjson. Pass `until` back as the next `since`.
//   GET  /api/profile                auth. The stored profile (YAML or JSON, as it was PUT).
//   PUT  /api/profile                auth. Store the profile (onboarding sync), max 256 KB.
//   GET  /api/notes                  auth. Every stored note: {notes:[{item_id, text, title, url, source, section, updated}], count}.
//   PUT  /api/notes/<item_id>        auth. Body {text, title, headline?, url, source, section, updated}. Empty text deletes the note.
//   DELETE /api/notes/<item_id>      auth. Delete the note.
//   GET  /api/links                  auth. Saved links, newest first: {links:[{id, url, title, note, section, added, updated}], count}.
//   PUT  /api/links                  auth. Body {url, title?, note?, section?, added?}. Upserts the link whose id is
//                                    the hash of the normalised URL; fields left out keep their stored value,
//                                    "" or null clears them. Returns {ok, created, link}.
//   DELETE /api/links?id=<id>        auth. Remove a saved link (or ?url=<url>).
//
// Auth: "Authorization: Bearer <DR_TOKEN>" (or "X-DR-Token: <DR_TOKEN>"). Set it with
// `wrangler secret put DR_TOKEN`. With no DR_TOKEN set, every route except /api/health is refused.
//
// Storage: KV binding DR_KV (required for /api). If a D1 binding DB is present, events go to D1
// instead (table created on first use); the profile, notes (one key each) and saved links (one "links" key) always live in KV.
// Everything that isn't /api/* is answered by the static assets and never reaches this code.

const ACTIONS = new Set(['open', 'read', 'save', 'skip', 'more', 'peek', 'steer', 'note', 'rate', 'session', 'zotero', 'why']);
const MAX_NOTE = 20000;
const MAX_LINKS = 2000;
const MAX_BODY = 256 * 1024;
const MAX_EVENTS = 1000;
const VERSION = 1;

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith('/api/')) {
      return env.ASSETS ? env.ASSETS.fetch(request) : new Response('Not found', { status: 404 });
    }
    if (request.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors() });
    try {
      const res = await route(request, env, url);
      const h = new Headers(res.headers);
      for (const [k, v] of Object.entries(cors())) h.set(k, v);
      h.set('cache-control', 'no-store');
      return new Response(res.body, { status: res.status, headers: h });
    } catch (err) {
      console.error(JSON.stringify({ msg: 'api error', path: url.pathname, error: String(err && err.stack || err) }));
      return json({ error: 'internal error' }, 500);
    }
  },
};

async function route(request, env, url) {
  const path = url.pathname.replace(/\/+$/, '');
  const m = request.method;

  if (path === '/api/health') {
    if (m !== 'GET' && m !== 'HEAD') return methodNotAllowed('GET');
    return json({ ok: true, service: 'daily-reads', version: VERSION, storage: { kv: !!env.DR_KV, d1: !!env.DB }, auth: !!env.DR_TOKEN, zotero: !!env.ZOTERO_API_KEY });
  }

  const noteM = path.match(/^\/api\/notes(?:\/([^/]+))?$/);
  if (path !== '/api/events' && path !== '/api/profile' && path !== '/api/links' && path !== '/api/zotero' && !noteM) return json({ error: 'not found' }, 404);
  if (!env.DR_TOKEN) return json({ error: 'DR_TOKEN is not set on this worker. Run: wrangler secret put DR_TOKEN' }, 503);
  if (!(await authorized(request, env.DR_TOKEN))) return json({ error: 'unauthorized' }, 401);
  if (!env.DR_KV && !(path === '/api/events' && env.DB)) return json({ error: 'no storage bound: add the DR_KV namespace in wrangler.jsonc' }, 503);

  if (noteM) return notes(request, env, noteM[1]);
  if (path === '/api/links') return links(request, env, url);
  if (path === '/api/zotero') return zotero(request, env);

  if (path === '/api/events') {
    if (m === 'POST') return postEvents(request, env);
    if (m === 'GET') return getEvents(request, env, url);
    return methodNotAllowed('GET, POST');
  }
  if (m === 'GET') {
    const { value, metadata } = await env.DR_KV.getWithMetadata('profile', 'text');
    if (value === null) return json({ error: 'no profile stored yet' }, 404);
    return new Response(value, { headers: { 'content-type': (metadata && metadata.type) || 'text/yaml; charset=utf-8', 'x-updated-at': (metadata && metadata.updated_at) || '' } });
  }
  if (m === 'PUT') {
    const body = await readBody(request);
    if (body === null) return json({ error: `body over ${MAX_BODY} bytes` }, 413);
    if (!body.trim()) return json({ error: 'empty body' }, 400);
    const ct = (request.headers.get('content-type') || '').split(';')[0].trim().toLowerCase();
    let type = ct === 'application/json' ? 'application/json' : 'text/yaml; charset=utf-8';
    if (type === 'application/json') { try { JSON.parse(body); } catch { return json({ error: 'body is not valid JSON' }, 400); } }
    const updated_at = new Date().toISOString();
    await env.DR_KV.put('profile', body, { metadata: { type, updated_at, bytes: body.length } });
    return json({ ok: true, updated_at, bytes: body.length });
  }
  return methodNotAllowed('GET, PUT');
}

/* ---------- Zotero: POST /api/zotero {id, title, url, source, authors, date, type} adds the item to your library ----------
   Needs the secret ZOTERO_API_KEY (a key with write access, from zotero.org/settings/keys). Optional vars:
   ZOTERO_USER_ID (looked up from the key when missing) and ZOTERO_COLLECTION (a collection key to file items in).
   The Zotero item key is remembered in KV under zotero:<id>, so a second tap doesn't add a second copy. */

const ZOTERO = 'https://api.zotero.org';
const ZTYPES = { paper: ['preprint', 'repository', 'author'], report: ['report', 'institution', 'author'], video: ['videoRecording', 'studio', 'director'],
  podcast: ['podcast', 'seriesTitle', 'podcaster'] };
function zoteroDoi(u) {
  let m;
  if ((m = /arxiv\.org\/(?:abs|pdf|html)\/(\d{4}\.\d{4,5})/i.exec(u || ''))) return '10.48550/arXiv.' + m[1];
  if ((m = /nber\.org\/papers\/(w\d+)/i.exec(u || ''))) return '10.3386/' + m[1].toLowerCase();
  if ((m = /(?:dx\.)?doi\.org\/(10\.\d{4,9}\/[^\s?#]+)/i.exec(u || ''))) return decodeURIComponent(m[1]);
  return '';
}
function zoteroItem(it, collection) {
  const s = (v, n) => String(v ?? '').trim().slice(0, n);
  const [itemType, sourceField, creatorType] = ZTYPES[it.type] || ['blogPost', 'blogTitle', 'author'];
  const names = (Array.isArray(it.authors) ? it.authors : s(it.authors, 2000).split(/\s*(?:,|;|\band\b|&)\s*/))
    .map(n => s(n, 120)).filter(n => n && !/^et al\.?$/i.test(n)).slice(0, 40);
  const out = { itemType, title: s(it.title, 500), creators: names.map(name => ({ creatorType, name })), url: s(it.url, 2000),
    date: /^\d{4}(-\d{2}){0,2}$/.test(s(it.date, 10)) ? s(it.date, 10) : '', [sourceField]: s(it.source, 200), tags: [{ tag: 'single-reader' }] };
  const doi = zoteroDoi(out.url);
  if (doi) out.DOI = doi;
  if (collection) out.collections = [collection];
  return out;
}
async function zotero(request, env) {
  if (request.method !== 'POST') return methodNotAllowed('POST');
  if (!env.ZOTERO_API_KEY) return json({ error: 'ZOTERO_API_KEY is not set on this worker. Run: wrangler secret put ZOTERO_API_KEY' }, 501);
  let it;
  try { it = JSON.parse(await readBody(request) || ''); } catch { return json({ error: 'body must be JSON' }, 400); }
  if (!it || typeof it !== 'object' || !NOTE_ID.test(String(it.id || '')) || !String(it.title || '').trim()) return json({ error: 'need id and title' }, 400);
  if (it.url && !/^https?:\/\//i.test(String(it.url))) return json({ error: 'url must be http(s)' }, 400);
  const had = await env.DR_KV.get('zotero:' + it.id);
  if (had) return json({ ok: true, key: had, existing: true });
  const hdr = { 'Zotero-API-Key': env.ZOTERO_API_KEY, 'Zotero-API-Version': '3', 'content-type': 'application/json' };
  let user = env.ZOTERO_USER_ID || await env.DR_KV.get('zotero-user');
  if (!user) {
    const k = await fetch(ZOTERO + '/keys/current', { headers: hdr });
    if (!k.ok) return json({ error: 'Zotero did not accept the key', status: k.status }, 502);
    const kj = await k.json();
    user = String(kj.userID || '');
    if (!user) return json({ error: 'Zotero did not say whose key this is' }, 502);
    if (!(kj.access && kj.access.user && kj.access.user.write)) return json({ error: 'the Zotero key has no write access to your library' }, 502);
    await env.DR_KV.put('zotero-user', user);
  }
  const r = await fetch(`${ZOTERO}/users/${encodeURIComponent(user)}/items`, { method: 'POST', headers: hdr, body: JSON.stringify([zoteroItem(it, env.ZOTERO_COLLECTION)]) });
  const j = await r.json().catch(() => null);
  const made = j && j.successful && j.successful['0'];
  if (!r.ok || !made) return json({ error: 'Zotero refused the item', status: r.status, detail: (j && j.failed && j.failed['0'] && j.failed['0'].message) || null }, 502);
  await env.DR_KV.put('zotero:' + it.id, made.key);
  return json({ ok: true, key: made.key, user });
}

/* ---------- notes ---------- */

const NOTE_ID = /^[\w.:-]{1,64}$/;
async function notes(request, env, rawId) {
  const m = request.method;
  if (!rawId) {
    if (m !== 'GET') return methodNotAllowed('GET');
    const names = [];
    let cursor;
    do {
      const page = await env.DR_KV.list({ prefix: 'note:', cursor });
      names.push(...page.keys.map(k => k.name));
      cursor = page.list_complete ? undefined : page.cursor;
    } while (cursor);
    const out = [];
    for (let i = 0; i < names.length; i += 20) {
      const vals = await Promise.all(names.slice(i, i + 20).map(n => env.DR_KV.get(n, 'json')));
      for (const v of vals) if (v && v.item_id && v.text) out.push(v);
    }
    out.sort((a, b) => String(a.updated).localeCompare(String(b.updated)));
    return json({ notes: out, count: out.length });
  }
  let id;
  try { id = decodeURIComponent(rawId); } catch { return json({ error: 'bad item id' }, 400); }
  if (!NOTE_ID.test(id)) return json({ error: 'bad item id' }, 400);
  const key = 'note:' + id;
  if (m === 'GET') {
    const v = await env.DR_KV.get(key, 'json');
    return v ? json(v) : json({ error: 'no note for this item' }, 404);
  }
  if (m === 'DELETE') { await env.DR_KV.delete(key); return json({ ok: true, deleted: id }); }
  if (m !== 'PUT') return methodNotAllowed('GET, PUT, DELETE');
  const body = await readBody(request);
  if (body === null) return json({ error: `body over ${MAX_BODY} bytes` }, 413);
  let b;
  try { b = JSON.parse(body || '{}'); } catch { return json({ error: 'body must be JSON {text, title, url, source, section, updated}' }, 400); }
  if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'body must be a JSON object' }, 400);
  const text = typeof b.text === 'string' ? b.text : '';
  if (!text.trim()) { await env.DR_KV.delete(key); return json({ ok: true, deleted: id }); }
  if (text.length > MAX_NOTE) return json({ error: `note over ${MAX_NOTE} characters` }, 413);
  const str = (v, n) => (typeof v === 'string' && v ? v.slice(0, n) : null);
  const t = Date.parse(b.updated);
  const note = { item_id: id, text, title: str(b.title, 500), headline: str(b.headline, 500), url: str(b.url, 2000), source: str(b.source, 200), section: str(b.section, 64),
    updated: isNaN(t) ? new Date().toISOString() : new Date(t).toISOString(), received_at: new Date().toISOString() };
  await env.DR_KV.put(key, JSON.stringify(note));
  return json({ ok: true, note });
}

/* ---------- saved links ---------- */

// Tracking-only query parameters; same list as TRACKING in pipeline/common.py.
const TRACKING = new Set(['fbclid', 'gclid', 'dclid', 'gbraid', 'wbraid', 'msclkid', 'mc_cid', 'mc_eid', 'igshid', 'igsh',
  '_hsenc', '_hsmi', 'mkt_tok', 'yclid', 'ref', 'ref_src', 'ref_url', 'source', 'si', 'triedredirect']);
// The URL a link is keyed on: https, lowercase host without www., no default port, fragment, tracking
// parameters or trailing slash, other parameters sorted, arXiv abs/pdf/html -> arxiv.org/abs/<id>.
// Mirrors norm_url() in pipeline/common.py. Returns null for anything that isn't an http(s) URL.
function normUrl(raw) {
  let u = String(raw || '').trim();
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(u)) u = 'https://' + u;
  let p;
  try { p = new URL(u); } catch { return null; }
  if (!/^https?:$/.test(p.protocol) || !p.hostname) return null;
  const host = p.hostname.toLowerCase().replace(/^www\./, '');
  const port = p.port && p.port !== '80' && p.port !== '443' ? ':' + p.port : '';
  const path = p.pathname.replace(/\/+$/, '');
  const ax = host === 'arxiv.org' && path.match(/^\/(?:abs|pdf|html)\/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?$/);
  if (ax) return 'https://arxiv.org/abs/' + ax[1];
  const tracking = pair => { let k = pair.split('=')[0]; try { k = decodeURIComponent(k.replace(/\+/g, ' ')); } catch {} k = k.toLowerCase(); return k.startsWith('utm_') || TRACKING.has(k); };
  const keep = p.search.slice(1).split('&').filter(x => x && !tracking(x)).sort();
  return `https://${host}${port}${path}` + (keep.length ? '?' + keep.join('&') : '');
}
async function linkId(norm) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-1', new TextEncoder().encode(norm)));
  return [...d].map(b => b.toString(16).padStart(2, '0')).join('').slice(0, 12);
}

const LINK_ID = /^[0-9a-f]{12}$/;
// All links live in one KV document ("links": {id: link}). KV list() can lag a write by up to a minute,
// so one key per link would make a link saved on the phone vanish from the reader for a while.
async function links(request, env, url) {
  const m = request.method;
  const all = (await env.DR_KV.get('links', 'json')) || {};
  if (m === 'GET') {
    const out = Object.values(all).filter(v => v && v.id && v.url).sort((a, b) => String(b.added).localeCompare(String(a.added)));
    return json({ links: out, count: out.length });
  }
  if (m === 'DELETE') {
    let id = url.searchParams.get('id') || '';
    if (!id && url.searchParams.get('url')) { const n = normUrl(url.searchParams.get('url')); if (n) id = await linkId(n); }
    if (!LINK_ID.test(id)) return json({ error: 'give ?id=<12 hex characters> or ?url=' }, 400);
    if (all[id]) { delete all[id]; await env.DR_KV.put('links', JSON.stringify(all)); }
    return json({ ok: true, deleted: id });
  }
  if (m !== 'PUT' && m !== 'POST') return methodNotAllowed('GET, PUT, DELETE');
  const body = await readBody(request);
  if (body === null) return json({ error: `body over ${MAX_BODY} bytes` }, 413);
  let b;
  try { b = JSON.parse(body || '{}'); } catch { return json({ error: 'body must be JSON {url, title?, note?, section?, added?}' }, 400); }
  if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'body must be a JSON object' }, 400);
  const norm = normUrl(b.url);
  if (!norm || String(b.url).length > 4000) return json({ error: 'url must be an http(s) URL' }, 400);
  const id = await linkId(norm), old = all[id];
  if (!old && Object.keys(all).length >= MAX_LINKS) return json({ error: `at most ${MAX_LINKS} saved links` }, 413);
  if (typeof b.note === 'string' && b.note.length > MAX_NOTE) return json({ error: `note over ${MAX_NOTE} characters` }, 413);
  const now = new Date().toISOString();
  const str = (v, n) => (typeof v === 'string' && v.trim() ? v.trim().slice(0, n) : null);
  const set = (k, n) => (k in b ? str(b[k], n) : old ? old[k] ?? null : null);
  const t = Date.parse(b.added), given = String(b.url).trim();
  const link = { id, url: old ? old.url : /^https?:\/\//i.test(given) ? given : 'https://' + given, title: set('title', 500), note: set('note', MAX_NOTE),
    section: set('section', 64), added: old ? old.added : isNaN(t) ? now : new Date(t).toISOString(), updated: now };
  if (link.section && !/^[\w-]{1,64}$/.test(link.section)) return json({ error: 'section must be a section id' }, 400);
  all[id] = link;
  await env.DR_KV.put('links', JSON.stringify(all));
  return json({ ok: true, created: !old, link });
}

/* ---------- events ---------- */

async function postEvents(request, env) {
  const body = await readBody(request);
  if (body === null) return json({ error: `body over ${MAX_BODY} bytes` }, 413);
  let raw;
  try { raw = parseEvents(body); } catch (e) { return json({ error: 'body must be {events:[...]}, a JSON array, or JSONL' }, 400); }
  if (raw.length > MAX_EVENTS) return json({ error: `at most ${MAX_EVENTS} events per request` }, 413);
  const now = Date.now(), received_at = new Date(now).toISOString();
  const events = [], rejected = [];
  raw.forEach((e, i) => { const c = clean(e, received_at); c ? events.push(c) : rejected.push(i); });
  if (!events.length) return json({ ok: false, stored: 0, rejected }, rejected.length ? 400 : 200);

  if (env.DB) {
    await ensureTable(env.DB);
    const stmt = env.DB.prepare('INSERT OR IGNORE INTO events (eid, received_ms, ts, item_id, action, body) VALUES (?, ?, ?, ?, ?, ?)');
    await env.DB.batch(events.map(e => stmt.bind(e.eid, now, e.ts, e.item_id, e.action, JSON.stringify(e))));
  } else {
    // One KV key per batch; the key starts with the receive time so `since` can skip old batches by name.
    const key = `ev:${String(now).padStart(15, '0')}:${crypto.randomUUID().slice(0, 8)}`;
    await env.DR_KV.put(key, JSON.stringify(events), { metadata: { n: events.length } });
  }
  return json({ ok: true, stored: events.length, rejected, received_at });
}

async function getEvents(request, env, url) {
  const sinceMs = parseSince(url.searchParams.get('since'));
  if (sinceMs === undefined) return json({ error: 'since must be an ISO time or epoch milliseconds' }, 400);
  const limit = Math.min(Math.max(parseInt(url.searchParams.get('limit') || '5000', 10) || 5000, 1), 20000);
  let out = [], until = sinceMs;

  if (env.DB) {
    await ensureTable(env.DB);
    const { results } = await env.DB.prepare('SELECT received_ms, body FROM events WHERE received_ms > ? ORDER BY received_ms, rowid LIMIT ?').bind(sinceMs, limit).all();
    for (const r of results) { out.push(JSON.parse(r.body)); until = Math.max(until, r.received_ms); }
  } else {
    const keys = [];
    let cursor;
    do {
      const page = await env.DR_KV.list({ prefix: 'ev:', cursor });
      for (const k of page.keys) { const ms = parseInt(k.name.split(':')[1], 10); if (ms > sinceMs) keys.push({ name: k.name, ms }); }
      cursor = page.list_complete ? undefined : page.cursor;
    } while (cursor);
    keys.sort((a, b) => a.ms - b.ms || a.name.localeCompare(b.name));
    for (let i = 0; i < keys.length && out.length < limit; i += 20) {
      const chunk = keys.slice(i, i + 20);
      const vals = await Promise.all(chunk.map(k => env.DR_KV.get(k.name, 'json')));
      vals.forEach((v, j) => { if (Array.isArray(v) && out.length < limit) { out.push(...v); until = Math.max(until, chunk[j].ms); } });
    }
  }
  // Clients resend after a dropped response; the eid makes that harmless.
  const seen = new Set();
  out = out.filter(e => !e.eid || (seen.has(e.eid) ? false : (seen.add(e.eid), true)));
  const untilIso = new Date(until || 0).toISOString();
  const wantsJsonl = url.searchParams.get('format') === 'jsonl' || /application\/x-ndjson|application\/jsonl/.test(request.headers.get('accept') || '');
  if (wantsJsonl) {
    return new Response(out.map(e => JSON.stringify(e)).join('\n') + (out.length ? '\n' : ''), { headers: { 'content-type': 'application/x-ndjson; charset=utf-8', 'x-until': untilIso, 'x-count': String(out.length) } });
  }
  return json({ events: out, count: out.length, until: untilIso });
}

function parseEvents(body) {
  const t = body.trim();
  if (!t) return [];
  if (t[0] === '[') return JSON.parse(t);
  if (t[0] === '{') {
    try { const o = JSON.parse(t); if (Array.isArray(o.events)) return o.events; return [o]; }
    catch { /* fall through: JSONL whose lines are objects */ }
  }
  return t.split('\n').map(l => l.trim()).filter(Boolean).map(l => JSON.parse(l));
}

function clean(e, received_at) {
  if (!e || typeof e !== 'object' || !ACTIONS.has(e.action)) return null;
  const str = (v, n) => (v === undefined || v === null ? null : String(v).slice(0, n));
  const ts = typeof e.ts === 'string' && !isNaN(Date.parse(e.ts)) ? new Date(Date.parse(e.ts)).toISOString()
    : typeof e.ts === 'number' ? new Date(e.ts < 1e12 ? e.ts * 1000 : e.ts).toISOString() : received_at;
  const out = { ts, item_id: str(e.item_id, 64), action: e.action };
  if (e.note !== undefined && e.note !== null && e.note !== '') out.note = str(e.note, e.action === 'note' ? MAX_NOTE : 2000);
  if (e.said !== undefined) out.said = str(e.said, 2000);
  if (e.change !== undefined) out.change = str(e.change, 2000);
  if (e.action === 'rate') {   // scores: up to three scales, each a whole number 1-10; none left means "cleared"
    out.scores = {};
    for (const [k, v] of Object.entries(e.scores && typeof e.scores === 'object' ? e.scores : {}).slice(0, 3)) {
      const n = Math.round(Number(v));
      if (/^[a-z0-9_]{1,24}$/.test(k) && n >= 1 && n <= 10) out.scores[k] = n;
    }
  }
  if (e.action === 'why') out.reasons = (Array.isArray(e.reasons) ? e.reasons : []).filter(k => /^[a-z_]{1,16}$/.test(k)).slice(0, 6);   // what about it; free text is in note
  if (e.action === 'session') {   // one sitting with the original: depth light|deep and minutes; `undo` names the eid it takes back
    if (e.undo) out.undo = str(e.undo, 40);
    else {
      const m = Math.round(Number(e.minutes) * 10) / 10;
      if (!['light', 'deep'].includes(e.depth) || !(m > 0 && m <= 600)) return null;
      out.depth = e.depth; out.minutes = m;
    }
  }
  out.eid = str(e.eid, 40) || crypto.randomUUID();
  out.received_at = received_at;
  return out;
}

function parseSince(s) {
  if (s === null || s === '') return 0;
  if (/^\d+$/.test(s)) { const n = parseInt(s, 10); return n < 1e12 ? n * 1000 : n; }
  const t = Date.parse(s);
  return isNaN(t) ? undefined : t;
}

let tableReady = false;
async function ensureTable(db) {
  if (tableReady) return;
  await db.batch([
    db.prepare('CREATE TABLE IF NOT EXISTS events (rowid INTEGER PRIMARY KEY, eid TEXT UNIQUE, received_ms INTEGER NOT NULL, ts TEXT, item_id TEXT, action TEXT NOT NULL, body TEXT NOT NULL)'),
    db.prepare('CREATE INDEX IF NOT EXISTS events_received ON events (received_ms)'),
  ]);
  tableReady = true;
}

/* ---------- helpers ---------- */

async function authorized(request, secret) {
  const h = request.headers.get('authorization') || '';
  const given = h.toLowerCase().startsWith('bearer ') ? h.slice(7).trim() : (request.headers.get('x-dr-token') || '').trim();
  if (!given) return false;
  // Compare digests so the check takes the same time whatever the input.
  const enc = new TextEncoder();
  const [a, b] = await Promise.all([crypto.subtle.digest('SHA-256', enc.encode(given)), crypto.subtle.digest('SHA-256', enc.encode(secret))]);
  return crypto.subtle.timingSafeEqual ? crypto.subtle.timingSafeEqual(a, b) : equalBytes(new Uint8Array(a), new Uint8Array(b));
}
function equalBytes(a, b) { let d = a.length ^ b.length; for (let i = 0; i < a.length && i < b.length; i++) d |= a[i] ^ b[i]; return d === 0; }

async function readBody(request) {
  const len = parseInt(request.headers.get('content-length') || '0', 10);
  if (len > MAX_BODY) return null;
  const text = await request.text();
  return text.length > MAX_BODY ? null : text;
}

// Token-based (no cookies), so any origin may call; the onboarding app can run on localhost.
function cors() {
  return {
    'access-control-allow-origin': '*',
    'access-control-allow-methods': 'GET, POST, PUT, DELETE, OPTIONS',
    'access-control-allow-headers': 'authorization, content-type, x-dr-token',
    'access-control-max-age': '86400',
  };
}
function json(obj, status = 200) {
  return new Response(JSON.stringify(obj), { status, headers: { 'content-type': 'application/json; charset=utf-8' } });
}
function methodNotAllowed(allow) { return new Response(JSON.stringify({ error: 'method not allowed' }), { status: 405, headers: { allow, 'content-type': 'application/json' } }); }
