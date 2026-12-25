/* Tune it: adaptive best-worst scaling over real candidate items.
 *
 * Each set shows 4 items; the person taps the one they most want to read and the one they least
 * want. That gives 5 implied comparisons (best > the other 3, the middle 2 > worst). "None of these"
 * says all 4 lose to a virtual outside option, which anchors the scale absolutely.
 *
 * Utilities come from a Bradley-Terry fit with a weak Gaussian prior; the curvature gives a rough
 * standard error per item. Sets are chosen to (1) keep the comparison graph connected (every new set
 * shares an item with what came before), (2) target items that are uncertain or not yet seen,
 * (3) cover sections and kinds not yet shown, and (4) put close-scoring items together. Sets 5 and 9
 * repeat an earlier set in a new order, to measure how noisy the answers are. It stops at 12 sets,
 * or from set 8 once the top of the ranking has settled.
 *
 * Pure logic, no DOM: window.Tune in the browser, module.exports in node.
 */
(function (root) {
  const NONE = '__none__';
  const SIGMA2 = 1.5 * 1.5;

  function rng(seed) { // mulberry32
    let a = seed >>> 0;
    return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  }

  function pickPool(items, size, rand) {
    // round-robin across sections, preferring a new source each time, so the pool is diverse
    const bySec = new Map();
    for (const it of items) {
      if (!it || !it.id) continue;
      const k = it.section || '_';
      if (!bySec.has(k)) bySec.set(k, []);
      bySec.get(k).push(it);
    }
    for (const arr of bySec.values()) arr.sort(() => rand() - 0.5);
    const out = [], srcSeen = new Set(), keys = [...bySec.keys()];
    let guard = 0;
    while (out.length < size && guard++ < 1000) {
      let added = false;
      for (const k of keys) {
        const arr = bySec.get(k);
        if (!arr.length || out.length >= size) continue;
        let j = arr.findIndex(x => !srcSeen.has(x.source));
        if (j < 0) j = 0;
        const [it] = arr.splice(j, 1);
        out.push(it); srcSeen.add(it.source); added = true;
      }
      if (!added) break;
    }
    return out;
  }

  class BWS {
    constructor(items, opts = {}) {
      this.opts = Object.assign({ setSize: 4, pool: 18, minSets: 8, maxSets: 12, repeatsAt: [4, 8], seed: Date.now() }, opts);
      this.rand = rng(this.opts.seed);
      this.pool = pickPool(items, this.opts.pool, this.rand);
      this.byId = Object.fromEntries(this.pool.map(it => [it.id, it]));
      this.sets = [];
      this.topHistory = [];
      this.fit();
    }

    get ids() { return this.pool.map(x => x.id); }

    pairs() {
      const out = [];
      for (const s of this.sets) {
        if (s.none) { for (const id of s.shown) out.push([NONE, id]); continue; }
        for (const id of s.shown) {
          if (s.best && id !== s.best) out.push([s.best, id]);
          if (s.worst && id !== s.worst && id !== s.best) out.push([id, s.worst]);
        }
      }
      return out;
    }

    fit() {
      const ids = [...this.ids, NONE];
      const u = Object.fromEntries(ids.map(i => [i, 0]));
      const P = this.pairs();
      let h = {};
      for (let iter = 0; iter < 60; iter++) {
        const g = {}; h = {};
        for (const i of ids) { g[i] = -u[i] / SIGMA2; h[i] = 1 / SIGMA2; }
        for (const [w, l] of P) {
          const p = 1 / (1 + Math.exp(-(u[w] - u[l])));
          g[w] += 1 - p; g[l] -= 1 - p;
          const v = p * (1 - p); h[w] += v; h[l] += v;
        }
        let moved = 0;
        for (const i of ids) { const d = 0.8 * g[i] / h[i]; u[i] += d; moved = Math.max(moved, Math.abs(d)); }
        if (moved < 1e-4) break;
      }
      this.u = u;
      this.se = Object.fromEntries(ids.map(i => [i, 1 / Math.sqrt(h[i])]));
      this.n = Object.fromEntries(this.ids.map(i => [i, 0]));
      for (const s of this.sets) for (const id of s.shown) this.n[id]++;
      return u;
    }

    ranking() { return this.ids.slice().sort((a, b) => this.u[b] - this.u[a]); }

    next() {
      const k = this.sets.length, size = Math.min(this.opts.setSize, this.pool.length);
      if (size < 2) return null;
      // planned repeat: an earlier, ordinary set, shown again in a new order
      if (this.opts.repeatsAt.includes(k)) {
        const done = new Set(this.sets.filter(s => s.repeat_of != null).map(s => s.repeat_of));
        const j = this.sets.findIndex((s, i) => s.repeat_of == null && !done.has(i) && i <= k - 3 && (s.best || s.worst || s.none));
        if (j >= 0) return { shown: this.shuffle(this.sets[j].shown.slice()), repeat_of: j };
      }
      const last = new Set(k ? this.sets[k - 1].shown : []);
      const secSeen = {}, typeSeen = {};
      for (const s of this.sets) for (const id of s.shown) {
        const it = this.byId[id]; secSeen[it.section] = (secSeen[it.section] || 0) + 1; typeSeen[it.type] = (typeSeen[it.type] || 0) + 1;
      }
      const base = {};
      for (const id of this.ids) {
        const it = this.byId[id];
        base[id] = this.se[id] + (this.n[id] === 0 ? 0.8 : 0) + (secSeen[it.section] ? 0 : 0.5) + (typeSeen[it.type] ? 0 : 0.3)
          - (last.has(id) ? 1 : 0) - 0.15 * this.n[id] + 0.05 * this.rand();
      }
      const chosen = [];
      const bridges = this.ids.filter(id => this.n[id] > 0);
      if (bridges.length) chosen.push(bridges.sort((a, b) => base[b] - base[a])[0]);
      while (chosen.length < size) {
        const mu = chosen.length ? chosen.reduce((a, id) => a + this.u[id], 0) / chosen.length : 0;
        const srcs = new Set(chosen.map(id => this.byId[id].source));
        const secs = new Set(chosen.map(id => this.byId[id].section));
        let best = null, bs = -Infinity;
        for (const id of this.ids) {
          if (chosen.includes(id)) continue;
          const it = this.byId[id];
          const s = base[id] - 0.35 * Math.abs(this.u[id] - mu) - (srcs.has(it.source) ? 0.6 : 0) + (secs.has(it.section) ? 0 : 0.2);
          if (s > bs) { bs = s; best = id; }
        }
        if (!best) break;
        chosen.push(best);
      }
      // never show exactly the same four again unless it is a planned repeat
      const key = ids => ids.slice().sort().join('|');
      const seen = new Set(this.sets.map(s => key(s.shown)));
      if (seen.has(key(chosen))) {
        const alt = this.ids.filter(id => !chosen.includes(id)).sort((a, b) => base[b] - base[a])[0];
        if (alt) chosen[chosen.length - 1] = alt;
      }
      return { shown: this.shuffle(chosen), repeat_of: null };
    }

    record(set, ans) {
      const s = { shown: set.shown.slice(), best: ans.none ? null : (ans.best || null), worst: ans.none ? null : (ans.worst || null),
        none: !!ans.none, why: (ans.why || '').trim().slice(0, 200) || undefined, repeat_of: set.repeat_of, ms: ans.ms || undefined };
      this.sets.push(s);
      this.fit();
      this.topHistory.push(this.ranking().slice(0, 5).join('|'));
      return s;
    }

    undo() {
      if (!this.sets.length) return null;
      const s = this.sets.pop(); this.topHistory.pop(); this.fit();
      return s;
    }

    meanSe() {
      const shown = this.ids.filter(id => this.n[id] > 0);
      return shown.length ? shown.reduce((a, id) => a + this.se[id], 0) / shown.length : Infinity;
    }

    settled() {
      const h = this.topHistory;
      return h.length >= 3 && h[h.length - 1] === h[h.length - 2] && h[h.length - 2] === h[h.length - 3] && this.meanSe() < 0.95;
    }

    done() {
      const k = this.sets.length;
      return k >= this.opts.maxSets || (k >= this.opts.minSets && this.settled()) || k >= this.pool.length * 2;
    }

    connected() {
      const parent = {}; const f = x => parent[x] === x ? x : (parent[x] = f(parent[x]));
      const shown = this.ids.filter(id => this.n[id] > 0);
      for (const id of shown) parent[id] = id;
      for (const s of this.sets) for (let i = 1; i < s.shown.length; i++) parent[f(s.shown[i])] = f(s.shown[0]);
      return new Set(shown.map(f)).size <= 1;
    }

    consistency() {
      let repeats = 0, agree = 0;
      for (const s of this.sets) {
        if (s.repeat_of == null) continue;
        const o = this.sets[s.repeat_of]; repeats++;
        if (s.none || o.none) agree += (s.none && o.none) ? 1 : 0;
        else agree += (s.best === o.best ? 0.5 : 0) + (s.worst === o.worst ? 0.5 : 0);
      }
      return { repeats, agree, rate: repeats ? +(agree / repeats).toFixed(2) : null };
    }

    shuffle(a) { for (let i = a.length - 1; i > 0; i--) { const j = Math.floor(this.rand() * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; }

    result(meta = {}) {
      const r2 = x => Math.round(x * 100) / 100;
      const scores = this.ranking().filter(id => this.n[id] > 0).map(id => {
        const it = this.byId[id];
        return { id, title: it.headline || it.title, source: it.source, section: it.section, type: it.type || null,
          u: r2(this.u[id]), se: r2(this.se[id]), n: this.n[id] };
      });
      return Object.assign({
        method: 'best_worst', version: 1, done_at: new Date().toISOString().replace(/\.\d+Z$/, 'Z'),
        n_sets: this.sets.length, none_u: r2(this.u[NONE]),
        consistency: this.consistency(), connected: this.connected(),
        sets: this.sets.map(s => Object.fromEntries(Object.entries(s).filter(([, v]) => v !== undefined))),
        pairs: this.pairs().filter(([w]) => w !== NONE),
        scores
      }, meta);
    }
  }

  const api = { BWS, NONE, pickPool };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.Tune = api;
})(typeof window !== 'undefined' ? window : globalThis);
