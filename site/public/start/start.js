/* daily-reads onboarding. Plain JS, no build step, no requests except to the local server (and Google Fonts in the HTML).
 * With onboarding/serve.py running, every step is POSTed to /api/step and the agent panel polls /api/status.
 * Opened statically (file:// or a hosted site), answers stay in localStorage and the last screen offers the
 * profile as YAML to copy or download for an agent. */
(() => {
'use strict';

/* ---------------------------------------------------------------- icons (same stroke set as the reader) */
const P = {
  paper:'<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
  report:'<path d="M9 17v-4M12 17V8M15 17v-6"/><rect x="4" y="3" width="16" height="18" rx="2"/>',
  essay:'<path d="M4 6h16M4 11h16M4 16h10"/>',
  mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  pen:'<path d="M4 20l4-1 11-11-3-3L5 16z"/><path d="M14 7l3 3"/>',
  news:'<rect x="3" y="4" width="15" height="16" rx="2"/><path d="M18 8h3v10a2 2 0 0 1-2 2M7 8h7M7 12h7M7 16h4"/>',
  play:'<rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="M10 9l5 3-5 3z"/>',
  mic:'<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  book:'<path d="M6 3h12v18l-6-4-6 4z"/>',
  caps:'<path d="M4 17l5-5 4 3 7-8"/><path d="M15 7h5v5"/>',
  tool:'<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.5 2.5-2.4-.6-.6-2.4z"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon:'<path d="M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z"/>',
  auto:'<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v17" /><path d="M12 3.5a8.5 8.5 0 0 1 0 17z" fill="currentColor"/>',
  user:'<circle cx="12" cy="7.5" r="3.5"/><path d="M5 20c0-4 3-6.5 7-6.5s7 2.5 7 6.5"/>',
  heart:'<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>',
  grid:'<rect x="3" y="4" width="5" height="16" rx="1.5"/><rect x="10" y="4" width="5" height="16" rx="1.5"/><rect x="17" y="4" width="4" height="16" rx="1.5"/>',
  shelf:'<path d="M4 20h16M6 20V6M10 20V4M14 20l-2-14M18 20V8"/>',
  check:'<path d="M5 12.5l4.5 4.5L19 7"/>',
  x:'<path d="M6 6l12 12M18 6L6 18"/>',
  plus:'<path d="M12 5v14M5 12h14"/>', minus:'<path d="M5 12h14"/>',
  back:'<path d="M15 5l-7 7 7 7"/>', fwd:'<path d="M9 5l7 7-7 7"/>',
  up:'<path d="M12 19V5M6 11l6-6 6 6"/>', down:'<path d="M12 5v14M6 13l6 6 6-6"/>',
  copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  dl:'<path d="M12 4v11M7 10l5 5 5-5M5 20h14"/>',
  up2:'<path d="M12 20V9M7 14l5-5 5 5M5 4h14"/>',
  rss:'<path d="M5 19a1 1 0 1 0 0-.1M5 12a7 7 0 0 1 7 7M5 5a14 14 0 0 1 14 14"/>',
  at:'<circle cx="12" cy="12" r="4"/><path d="M16 12v1.5a2.5 2.5 0 0 0 5 0V12a9 9 0 1 0-3.5 7.1"/>',
  search:'<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.2-4.2"/>',
  spin:'<path d="M12 3a9 9 0 1 1-9 9"/>',
  circle:'<circle cx="12" cy="12" r="7.5"/>',
  tune:'<path d="M4 7h10M18 7h2M4 17h4M12 17h8"/><circle cx="16" cy="7" r="2"/><circle cx="10" cy="17" r="2"/>',
  clock:'<path d="M12 7v5l3 2"/><circle cx="12" cy="12" r="8.5"/>',
  trash:'<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  link:'<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
  out:'<path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>'
};
const g = (k, cls = '') => `<svg class="g ${cls}" viewBox="0 0 24 24" aria-hidden="true">${P[k] || ''}</svg>`;
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const cv = c => `--c:var(--${c}-c);--t:var(--${c}-t);--s:var(--${c}-s)`;
const slug = s => (String(s || '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '').slice(0, 32)) || 'section';
const plural = (n, w, p = w + 's') => `${n} ${n === 1 ? w : p}`;

/* ---------------------------------------------------------------- vocabulary */
const COLORS = ['blue','orange','green','violet','red','teal','amber','pink'];
const MEDIA = [
  {id:'papers',        label:'Papers',              ex:'arXiv, NBER, SSRN, bioRxiv',                 icon:'paper',  min:15, unit:'paper'},
  {id:'research_orgs', label:'Research-org posts',  ex:'METR, Epoch AI, RAND, Our World in Data',    icon:'report', min:12, unit:'report'},
  {id:'substack',      label:'Substacks',           ex:'Noahpinion, Slow Boring, Astral Codex Ten',  icon:'mail',   min:10, unit:'post'},
  {id:'blogs',         label:'Blogs',               ex:'Marginal Revolution, Simon Willison, Paul Graham', icon:'pen', min:8, unit:'post'},
  {id:'news',          label:'News',                ex:'Reuters, AP, The Verge',                     icon:'news',   min:4,  unit:'story', units:'stories'},
  {id:'youtube',       label:'YouTube',             ex:'3Blue1Brown, Dwarkesh Patel, Veritasium',    icon:'play',   min:18, unit:'video'},
  {id:'podcasts',      label:'Podcasts',            ex:'EconTalk, Conversations with Tyler, Hard Fork', icon:'mic', min:45, unit:'episode'}
];
const MB = Object.fromEntries(MEDIA.map(m => [m.id, m]));
const KINDS = {
  papers:['empirical','theory','review','methods','data'],
  research_orgs:['reports','data notes','evals'],
  substack:['analysis','explainers','essays','opinion','roundups'],
  blogs:['analysis','explainers','essays','how-tos'],
  news:['breaking','analysis','investigations'],
  youtube:['lectures','explainers','interviews','demos'],
  podcasts:['interviews','debates','narrative']
};
const FRESH = [['fresh','New'],['mixed','Mix'],['timeless','Timeless']];
const FRESH_HINT = {fresh:'Recent pieces only.', mixed:'New when it clears the bar; older gems fill quiet days.', timeless:'Age doesn’t matter.'};

/* Mirrors config/personas.yaml (the server sends the live file when pyyaml is installed). */
let PERSONAS = [
  {id:'researcher', label:'Researcher', blurb:'New papers and working papers in your field, plus the research-org reports around them.', media:['papers','research_orgs','substack','blogs'], per_day:5, fresh_min:2,
   sections:[{id:'papers',label:'Papers & research',color:'blue',media:['papers','research_orgs'],kinds:['empirical','theory','review','data'],per_day:3,freshness:'fresh'},{id:'field',label:'Field writing',color:'orange',media:['substack','blogs'],per_day:1,freshness:'fresh'},{id:'writing',label:'Good writing',color:'green',media:['substack','blogs'],per_day:1,freshness:'mixed'}],
   backlogs:[{id:'classics',name:'Classic essays',kind:'archive_top',from:[]}]},
  {id:'field_follower', label:'Field follower', blurb:'The best analysis and commentary in a field you track, with the occasional paper that matters.', media:['research_orgs','substack','blogs','papers','podcasts'], per_day:5, fresh_min:3,
   sections:[{id:'field',label:'Analysis & commentary',color:'orange',media:['substack','blogs'],per_day:3,freshness:'fresh'},{id:'papers',label:'Key research',color:'blue',media:['papers','research_orgs'],per_day:1,freshness:'fresh'},{id:'listen',label:'Listen & watch',color:'violet',media:['podcasts','youtube'],per_day:1,freshness:'mixed'}],
   backlogs:[{id:'classics',name:'Classic essays',kind:'archive_top',from:[]}]},
  {id:'news_follower', label:'News follower', blurb:'What happened today that is worth knowing, filtered hard for substance over noise.', media:['news','substack','blogs','podcasts'], per_day:6, fresh_min:5,
   sections:[{id:'news',label:'News',color:'red',media:['news'],per_day:3,freshness:'fresh'},{id:'analysis',label:'Analysis',color:'orange',media:['substack','blogs'],per_day:2,freshness:'fresh'},{id:'listen',label:'Listen',color:'violet',media:['podcasts'],per_day:1,freshness:'fresh'}],
   backlogs:[]},
  {id:'deep_reader', label:'Deep reader', blurb:'Fewer, longer, better pieces. Essays and long-form that still hold up in five years.', media:['substack','blogs','podcasts'], per_day:3, fresh_min:1,
   sections:[{id:'writing',label:'Good writing',color:'green',media:['substack','blogs'],per_day:2,freshness:'timeless'},{id:'listen',label:'Long conversations',color:'violet',media:['podcasts'],per_day:1,freshness:'mixed'}],
   backlogs:[{id:'classics',name:'Classic essays',kind:'archive_top',from:[]}]},
  {id:'builder', label:'Builder', blurb:'Tools, techniques and engineering write-ups you can use this week, plus the talks behind them.', media:['blogs','substack','research_orgs','youtube','papers'], per_day:5, fresh_min:3,
   sections:[{id:'practice',label:'Practice & tools',color:'teal',media:['blogs','substack'],per_day:2,freshness:'fresh'},{id:'papers',label:'Research',color:'blue',media:['papers','research_orgs'],per_day:2,freshness:'fresh'},{id:'talks',label:'Talks & videos',color:'violet',media:['youtube','podcasts'],per_day:1,freshness:'mixed'}],
   backlogs:[]},
  {id:'policy_watcher', label:'Policy watcher', blurb:'What governments, regulators and think tanks are doing in your area, and the analysis that explains it.', media:['research_orgs','news','substack','blogs','papers','podcasts'], per_day:5, fresh_min:3,
   sections:[{id:'policy',label:'Policy & regulation',color:'amber',media:['research_orgs','news'],kinds:['regulation','legislation','reports','hearings'],per_day:2,freshness:'fresh'},{id:'analysis',label:'Analysis',color:'orange',media:['substack','blogs'],per_day:2,freshness:'fresh'},{id:'research',label:'Research',color:'blue',media:['papers','research_orgs'],per_day:1,freshness:'fresh'}],
   backlogs:[]},
  {id:'generalist', label:'Curious generalist', blurb:'A wide, surprising mix across fields. Ideas over news; the best of each medium.', media:['substack','blogs','research_orgs','podcasts','youtube','papers'], per_day:5, fresh_min:2,
   sections:[{id:'ideas',label:'Ideas',color:'green',media:['substack','blogs'],per_day:2,freshness:'mixed'},{id:'research',label:'Research',color:'blue',media:['papers','research_orgs'],per_day:1,freshness:'fresh'},{id:'listen',label:'Listen & watch',color:'violet',media:['podcasts','youtube'],per_day:1,freshness:'mixed'},{id:'wildcard',label:'Tangents',color:'amber',media:['substack','blogs','papers'],per_day:1,freshness:'mixed'}],
   backlogs:[{id:'classics',name:'Classic essays',kind:'archive_top',from:[]}]}
];
/* What the onboarding page adds on top of each persona: wording, examples, suggestions. */
const PX = {
  researcher:{title:'Researcher keeping up with a field', icon:'paper', color:'blue',
    people:['Marginal Revolution','Works in Progress','Our World in Data','Import AI','Noahpinion'],
    core:['New empirical work in my field, with real data','Methods I could use in my own work','Replications, and results that failed to replicate'],
    lists:['classics','field_classics','annual_reviews','zotero','lw_best']},
  field_follower:{title:'Following a field closely', icon:'caps', color:'orange',
    people:['Import AI','Stratechery','Slow Boring','Noahpinion','Transformer'],
    core:['What is actually changing in my field, not the hype','Good arguments from people who disagree','The few papers everyone will end up citing'],
    lists:['classics','field_classics','lw_best','pg']},
  news_follower:{title:'Informed, not flooded', icon:'news', color:'red',
    people:['Reuters','AP News','Semafor','The Economist','Platformer'],
    core:['Major world events, explained','Business and tech news that will still matter in a year','Fewer stories, more context'],
    lists:['owid','longform']},
  deep_reader:{title:'Deep reader of essays', icon:'book', color:'green',
    people:['Henrik Karlsson','The Marginalian','Aeon','Joe Carlsmith','Astral Codex Ten'],
    core:['How to live and work well','Writing and craft','The history of ideas'],
    lists:['classics','pg','lw_best','ssc','gwern','orwell','aeon']},
  builder:{title:'Builder tracking tools and launches', icon:'tool', color:'teal',
    people:['Simon Willison','Latent Space','The Pragmatic Engineer','Interconnects','Julia Evans'],
    core:['New developer tools and how people actually use them','Postmortems and engineering lessons','Open-weight models I can run myself'],
    lists:['danluu','joel','fowler','pg']},
  policy_watcher:{title:'Watching policy and regulation', icon:'report', color:'amber',
    people:['Lawfare','Brookings','Tech Policy Press','GovAI','Federal Register'],
    core:['New rules and bills that will change how my field works','Think-tank reports with real evidence','Hearings, consultations and what came out of them'],
    lists:['owid','longform']},
  generalist:{title:'Curious generalist', icon:'sun', color:'violet',
    people:['Astral Codex Ten','Quanta Magazine','Works in Progress','3Blue1Brown','Dwarkesh Podcast'],
    core:['Science explained well','Big ideas from fields I don’t know','How things actually work'],
    lists:['classics','pg','ssc','wip','gwern','owid']}
};
const PX_DEFAULT = {title:'', icon:'user', color:'blue', people:[], core:[], lists:['classics','pg']};
const AVOID_EX = ['Celebrity news','Crypto prices','Listicles','Partisan outrage','Paywalled sites'];
const OCC_EX = ['Biosecurity','Space','Chess','Architecture'];

/* Well-known lists. These are suggestions: the agent finds each one and checks it exists before adding it. */
const LISTS = [
  {id:'classics', name:'Classic essays', desc:'The best of the archives of writers you follow. Shown in the reader as a Classics tab.', kind:'archive_top', from:[]},
  {id:'field_classics', name:'Classic papers in your field', desc:'Your agent builds it from course syllabi and citation counts.', kind:'list', from:[]},
  {id:'annual_reviews', name:'Annual Reviews in your field', desc:'Survey articles that map a field.', kind:'list', from:['annualreviews.org']},
  {id:'zotero', name:'A Zotero collection', desc:'Your own library. Your agent will ask for an API key; it never goes in the repo.', kind:'zotero', from:[]},
  {id:'lw_best', name:'Best of LessWrong', desc:'Annual review winners, 2018 on.', kind:'list', from:['lesswrong.com']},
  {id:'pg', name:'Paul Graham’s essays', desc:'Startups, work and thinking clearly.', kind:'archive_top', from:['paulgraham.com/articles.html']},
  {id:'ssc', name:'Slate Star Codex: top posts', desc:'Scott Alexander’s most-read essays.', kind:'list', from:['slatestarcodex.com']},
  {id:'gwern', name:'Gwern’s essays', desc:'Long, careful, heavily footnoted.', kind:'archive_top', from:['gwern.net']},
  {id:'orwell', name:'George Orwell’s essays', desc:'“Politics and the English Language” and the rest.', kind:'list', from:['orwellfoundation.com']},
  {id:'aeon', name:'Aeon’s most-read essays', desc:'Philosophy, science and culture.', kind:'list', from:['aeon.co']},
  {id:'wip', name:'Works in Progress back issues', desc:'Progress, science and policy, explained.', kind:'archive_top', from:['worksinprogress.co']},
  {id:'owid', name:'Our World in Data explainers', desc:'Charts and context on the big trends.', kind:'list', from:['ourworldindata.org']},
  {id:'longform', name:'Longform’s best of the year', desc:'Long journalism worth the time.', kind:'list', from:['longform.org']},
  {id:'danluu', name:'Dan Luu’s essays', desc:'Engineering, hardware and how teams work.', kind:'archive_top', from:['danluu.com']},
  {id:'joel', name:'Joel on Software classics', desc:'Software management essays that still hold up.', kind:'list', from:['joelonsoftware.com']},
  {id:'fowler', name:'Martin Fowler’s key articles', desc:'Architecture and refactoring.', kind:'list', from:['martinfowler.com']}
];
const LB = Object.fromEntries(LISTS.map(l => [l.id, l]));

const STEPS = [
  {id:'reader',    label:'Reader',     title:'What kind of reader are you?',     color:'blue',   icon:'user',  secs:30},
  {id:'interests', label:'Interests',  title:'What do you want to read about?',  color:'orange', icon:'heart', secs:60},
  {id:'media',     label:'Media',      title:'What should it include?',          color:'green',  icon:'play',  secs:20},
  {id:'people',    label:'Sources',    title:'People and sources you like',      color:'violet', icon:'rss',   secs:60},
  {id:'page',      label:'Your page',  title:'Your sections and daily count',    color:'teal',   icon:'grid',  secs:60},
  {id:'lists',     label:'Backlog',    title:'Reading lists and backlogs',       color:'pink',   icon:'shelf', secs:30}
];

/* ---------------------------------------------------------------- state */
const KEY = 'dr-onboarding-v1';
const blank = () => ({
  view:'welcome', i:0, personas:[], interests:{core:[],recent:[],occasional:[],avoid:[]}, media:[], people:[],
  imports:{substack_handle:'', x_handles:[], opml_name:'', opml_feeds:[], x_archive_name:'', x_ids:[]},
  sections:[], per_day:5, fresh_min:2, backlogs:[], own:{url:'',paste:''}, budget:{usd_per_day:0.5, runner:'claude-cli'},
  touched:{}, saved:{}, tuning:null, started:null
});
let S = blank();
try { const v = JSON.parse(localStorage.getItem(KEY) || 'null'); if (v && typeof v === 'object') S = Object.assign(blank(), v); } catch (e) {}
const HAD_LOCAL = !!S.updated;
const persist = () => { S.updated = Date.now(); try { localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) {} };

const SERVER = {on:false, checked:false, me:'me'};
let STATUS = null;            // last /api/status
let pendingImports = {};      // file payloads sent with the next save (server mode)

/* ---------------------------------------------------------------- persona defaults */
const pOf = id => PERSONAS.find(p => p.id === id);
const pxOf = id => PX[id] || Object.assign({}, PX_DEFAULT, {title: (pOf(id) || {}).label || id});

function merged() {
  const ps = S.personas.map(pOf).filter(Boolean);
  if (!ps.length) return null;
  const media = [...new Set(ps.flatMap(p => p.media || []))];
  const secs = [], used = new Set();
  const mkey = s => (s.media || []).slice().sort().join('|');
  for (const p of ps) for (const s of p.sections || []) {
    // a blended persona's section is dropped when one with the same id or the same media is already there
    if (secs.some(x => x.id === s.id || (p !== ps[0] && mkey(x) === mkey(s))) || secs.length >= 5) continue;
    let color = s.color; if (used.has(color)) color = COLORS.find(c => !used.has(c)) || color;
    used.add(color); secs.push(JSON.parse(JSON.stringify(Object.assign({}, s, {color}))));
  }
  let per_day = ps[0].per_day || 5;
  if (ps.length > 1) per_day = Math.min(10, Math.round(Math.max(...ps.map(p => p.per_day || 5)) + 0.5 * Math.min(...ps.map(p => p.per_day || 5))));
  const fresh_min = Math.min(per_day, Math.max(...ps.map(p => p.fresh_min ?? 2)));
  const lists = [...new Set(ps.flatMap(p => [...(p.backlogs || []).map(b => b.id), ...(pxOf(p.id).lists || []).slice(0, 2)]))];
  return {media, sections: secs, per_day, fresh_min, lists};
}

function applyPersonas() {
  const m = merged(); if (!m) return;
  if (!S.touched.media) S.media = m.media.slice();
  if (!S.touched.sections) { S.sections = m.sections; allocate(m.per_day); }
  if (!S.touched.count) { S.per_day = S.sections.reduce((a, s) => a + s.per_day, 0) || m.per_day; S.fresh_min = Math.min(m.fresh_min, S.per_day); }
  coverMedia();
  if (!S.touched.lists) S.backlogs = m.lists.filter(id => LB[id] && id !== 'zotero').map(id => listToBacklog(LB[id]));
}

/* every medium that is on should feed at least one section */
const NEAR = {youtube:'podcasts', podcasts:'youtube', substack:'blogs', blogs:'substack', papers:'research_orgs', research_orgs:'papers', news:'substack'};
function coverMedia() {
  if (!S.sections.length) return;
  for (const m of S.media) {
    if (S.sections.some(s => s.media.includes(m))) continue;
    const s = S.sections.find(s => s.media.includes(NEAR[m])) || S.sections[0];
    s.media.push(m);
  }
}

function listToBacklog(l) { const b = {id:l.id, name:l.name, kind:l.kind, from:(l.from || []).slice()}; if (l.kind !== 'zotero') b.suggested = true; return b; }

/* split `total` across sections in proportion to their current counts (largest remainder) */
function allocate(total) {
  const secs = S.sections; if (!secs.length) return;
  const w = secs.map(s => Math.max(0, s.per_day || 0)); let sw = w.reduce((a, b) => a + b, 0);
  if (!sw) { w.fill(1); sw = w.length; }
  const raw = w.map(x => x * total / sw), fl = raw.map(Math.floor);
  let left = total - fl.reduce((a, b) => a + b, 0);
  raw.map((x, i) => [x - fl[i], i]).sort((a, b) => b[0] - a[0]).forEach(([, i]) => { if (left > 0) { fl[i]++; left--; } });
  secs.forEach((s, i) => s.per_day = fl[i]);
  S.per_day = total;
  S.fresh_min = Math.min(S.fresh_min, total);
}

/* ---------------------------------------------------------------- profile (Contract 1) */
function backlogsOut() {
  const out = S.backlogs.map(b => Object.assign({}, b));
  const lines = S.own.paste.split(/\n+/).map(x => x.trim()).filter(Boolean);
  if (S.own.url.trim()) out.push({id:'my_list', name:'My reading list', kind:'url', from:[S.own.url.trim()]});
  if (lines.length) out.push({id:'my_pasted', name:'My pasted list', kind:'list', from:lines.slice(0, 300)});
  return out;
}
const nOpml = () => S.imports.opml_feeds.length || S.imports.opml_n || 0;
const nX = () => S.imports.x_ids.length || S.imports.x_n || 0;
function profile() {
  const media = S.media.length ? S.media : ['papers','research_orgs','substack','blogs'];
  const p = {
    version: 1,
    persona: S.personas[0] || 'generalist',
    ...(S.personas.length > 1 ? {personas: S.personas.slice()} : {}),
    per_day: S.per_day,
    sections: S.sections.map(s => {
      const o = {id:s.id, label:s.label, color:s.color, media:s.media.filter(m => media.includes(m))};
      if (!o.media.length) o.media = s.media.slice(0, 1);
      if (s.kinds && s.kinds.length) o.kinds = s.kinds.slice();
      o.per_day = s.per_day; o.freshness = s.freshness; return o;
    }),
    media,
    interests: {core:S.interests.core.slice(), recent:S.interests.recent.slice(),
      occasional:S.interests.occasional.map(t => ({topic:t, bar:'exceptional', max_per_week:1})), avoid:S.interests.avoid.slice()},
    people: S.people.map(x => x.url ? {name:x.name, url:x.url} : {name:x.name}),
    imports: {substack_handle: S.imports.substack_handle || null, x_handles: S.imports.x_handles.slice(),
      opml: nOpml() ? (SERVER.on ? 'me/imports/subscriptions.opml' : 'me/imports/opml_feeds.json') : null,
      ...(nX() ? {x_archive:'me/imports/x_following.json'} : {})},
    backlogs: backlogsOut(),
    fresh_min: Math.min(S.fresh_min, S.per_day),
    impact: 'support',
    budget: {usd_per_day: S.budget.usd_per_day, runner: S.budget.runner},
    tuning: S.tuning || {pairs: []},
    steer_log: []
  };
  return p;
}

/* small YAML dumper, same rules as serve.py */
const PLAIN = /^[A-Za-z_][A-Za-z0-9_.\-/ ()&+',]*$/, RES = new Set(['y','n','yes','no','on','off','true','false','null','~']);
function ysc(v) {
  if (v === null || v === undefined) return 'null';
  if (typeof v === 'boolean') return v ? 'true' : 'false';
  if (typeof v === 'number') return String(v);
  const s = String(v);
  if (PLAIN.test(s) && !RES.has(s.toLowerCase()) && !s.endsWith(' ') && !s.includes(': ') && !s.includes(' #') && !/^[-?] /.test(s)) return s;
  return JSON.stringify(s);
}
const isSc = v => v === null || v === undefined || ['string','number','boolean'].includes(typeof v);
const yflow = v => Array.isArray(v) ? '[' + v.map(yflow).join(', ') + ']' : (v && typeof v === 'object') ? '{' + Object.entries(v).map(([k, x]) => ysc(k) + ': ' + yflow(x)).join(', ') + '}' : ysc(v);
function flowable(v, w) {
  if (isSc(v)) return true;
  if (Array.isArray(v)) return v.every(isSc) && yflow(v).length <= w;
  return Object.values(v).every(x => isSc(x) || (Array.isArray(x) && x.every(isSc))) && yflow(v).length <= w;
}
function ydump(o, ind = 0) {
  const pad = ' '.repeat(ind), L = [];
  const big = v => v && typeof v === 'object' && (Array.isArray(v) ? v.length : Object.keys(v).length) && !flowable(v, 100 - ind);
  if (Array.isArray(o)) for (const v of o) {
    if (big(v) && !Array.isArray(v)) { const b = ydump(v, ind + 2).split('\n'); L.push(pad + '- ' + b[0].trimStart(), ...b.slice(1)); }
    else if (big(v)) { L.push(pad + '-', ydump(v, ind + 2)); }
    else L.push(pad + '- ' + (v && typeof v === 'object' ? yflow(v) : ysc(v)));
  } else for (const [k, v] of Object.entries(o)) {
    if (big(v)) L.push(pad + ysc(k) + ':', ydump(v, ind + 2));
    else L.push(pad + ysc(k) + ': ' + (v && typeof v === 'object' ? yflow(v) : ysc(v)));
  }
  return L.join('\n');
}
const profileYaml = () => '# Your daily-reads profile. Save as me/profile.yaml in the daily-reads repo.\n' + ydump(profile()) + '\n';

/* ---------------------------------------------------------------- server */
async function api(path, body) {
  const r = await fetch(path, body ? {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)} : {cache:'no-store'});
  if (!r.ok) throw new Error(r.status);
  const ct = r.headers.get('content-type') || '';
  if (!ct.includes('json')) throw new Error('not json');
  return r.json();
}
async function detect() {
  if (location.protocol === 'file:') { SERVER.checked = true; return; }
  try {
    const p = await api('/api/ping');
    if (p && p.ok) { SERVER.on = true; SERVER.me = p.me || 'me'; }
  } catch (e) {}
  SERVER.checked = true;
  if (!SERVER.on) return;
  try { const y = await api('/api/personas'); if (y && Array.isArray(y.personas) && y.personas.every(p => p.id && p.sections)) PERSONAS = y.personas; } catch (e) {}
  try {
    const st = await api('/api/state');
    const srv = st && st.last && st.last.answers && st.last.answers.state;
    if (srv && (!HAD_LOCAL || (srv.updated || 0) > (S.updated || 0))) {
      // the server has newer answers (another browser, or this one was cleared): pick up from there
      const keep = {view: S.view, i: S.view === 'step' ? S.i : srv.i};
      S = Object.assign(blank(), srv, keep, {started: srv.started || S.started}); persist();
    }
    if (st && st.tuning && !S.tuning) S.tuning = st.tuning;
  } catch (e) {}
  poll();
}

let saveSeq = 0;
async function save(stepId) {
  S.saved[stepId] = Date.now(); persist();
  if (!SERVER.on) return;
  const seq = ++saveSeq, imports = pendingImports; pendingImports = {};
  try {
    const im = Object.assign({}, S.imports, {opml_feeds: [], x_ids: [], opml_n: S.imports.opml_feeds.length || S.imports.opml_n || 0, x_n: S.imports.x_ids.length || S.imports.x_n || 0});
    const answers = {state: Object.assign({}, S, {view: undefined, imports: im})};
    const r = await api('/api/step', {step: stepId, answers, profile: profile(), imports});
    if (seq === saveSeq && r && r.new_tasks) toast(`Saved. ${plural(r.new_tasks, 'new search task')} for your agent.`);
    poll(true);
  } catch (e) {
    pendingImports = Object.assign(imports, pendingImports);
    toast('Couldn’t reach the local server. Your answers are kept in this browser.');
  }
}

let pollTimer = null, pollDelay = 2500, lastSig = '';
async function poll(now) {
  clearTimeout(pollTimer);
  if (!SERVER.on) return;
  if (!document.hidden || now) {
    try {
      STATUS = await api('/api/status');
      const sig = JSON.stringify([STATUS.n_sources, STATUS.n_done, STATUS.n_tasks, STATUS.n_items, STATUS.page && STATUS.page.ready, STATUS.agent && STATUS.agent.updated_at]);
      pollDelay = sig === lastSig ? Math.min(10000, pollDelay * 1.3) : 2500; lastSig = sig;
      renderAgent();
      if (S.view === 'done') { const c = $('#readyBox'); if (c) c.outerHTML = readyBox(); }
    } catch (e) { pollDelay = 10000; }
  }
  pollTimer = setTimeout(poll, pollDelay);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) { pollDelay = 2500; poll(true); } });

/* ---------------------------------------------------------------- header */
function secsLeft() {
  if (S.view === 'welcome') return STEPS.reduce((a, s) => a + s.secs, 0);
  if (S.view !== 'step') return 0;
  return STEPS.slice(S.i).reduce((a, s) => a + s.secs, 0);
}
function renderTop() {
  const t = $('#tprog');
  if (S.view === 'tune') { t.innerHTML = `<small>Tune it · 2–3 min</small>`; return; }
  const cur = S.view === 'step' ? S.i : S.view === 'done' ? STEPS.length : -1;
  const segs = STEPS.map((s, i) => `<i class="seg ${i < cur ? 'done' : i === cur ? 'now' : ''}" style="${cv(s.color)}"></i>`).join('');
  const left = secsLeft();
  const lbl = S.view === 'done' ? 'Done · all saved' : S.view === 'welcome' ? `6 short steps · about ${Math.ceil(left / 60)} min`
    : `Step ${S.i + 1} of ${STEPS.length} · ${left <= 60 ? 'about a minute left' : `about ${Math.round(left / 60)} min left`}`;
  const short = S.view === 'done' ? 'Done' : S.view === 'welcome' ? `6 steps · ${Math.ceil(left / 60)} min` : `Step ${S.i + 1}/${STEPS.length} · ${Math.max(1, Math.round(left / 60))} min`;
  t.innerHTML = `<div class="segs" aria-hidden="true">${segs}</div><small><span class="lg">${lbl}</span><span class="sh">${short}</span></small>`;
  t.setAttribute('aria-label', lbl);
}

const THEMES = ['', 'dark', 'light'];
function renderTheme() {
  const t = document.documentElement.dataset.theme || '';
  $('#theme').innerHTML = g(t === 'dark' ? 'moon' : t === 'light' ? 'sun' : 'auto');
  $('#theme').setAttribute('aria-label', `Theme: ${t || 'match system'}. Switch`);
}

/* ---------------------------------------------------------------- views */
function head(st) {
  return `<div class="kick" style="${cv(st.color)}"><span class="ic">${g(st.icon)}</span>Step ${STEPS.indexOf(st) + 1} · ${esc(st.label)}</div>
    <h1 class="h1">${esc(st.title)}</h1>`;
}
function navBar(st, {next = 'Continue', canNext = true} = {}) {
  const saved = S.saved[st.id] ? `<span class="saved">${g('check')}${SERVER.on ? 'Saved' : 'Kept here'}</span>` : '';
  return `<div class="nav"><button class="btn ghost" data-act="back" type="button">${g('back')}Back</button>
    <button class="btn ghost" data-act="skip" type="button">Skip</button>${saved}
    <button class="btn pri" data-act="next" type="button" ${canNext ? '' : 'disabled'}>${esc(next)}${g('fwd')}</button></div>`;
}

function vWelcome() {
  const resume = S.started && S.i > 0;
  const conn = SERVER.on
    ? `<div class="conn"><span class="dot on"></span><div>Connected to your local server. Answers save to <code>${esc(shortMe())}/profile.yaml</code> after every step, and your agent starts searching as soon as you answer the first one.</div></div>`
    : SERVER.checked ? `<div class="conn"><span class="dot off"></span><div>Not connected to a local server, so nothing leaves this browser. At the end you’ll copy your profile for your agent. To let your agent search while you answer, ask it to run <code>python onboarding/serve.py</code> and open the address it prints.</div></div>` : '';
  const demo = [['blue','Papers',3],['orange','Field',1],['green','Writing',1],['violet','Backlog','∞']];
  return `<section class="hero">
    <div class="kick" style="${cv('blue')}"><span class="ic">${g('sun')}</span>Single Reader</div>
    <h1 class="h1">A few things worth reading, every day</h1>
    <p class="lead">Six short questions, about 5 minutes. Skip anything you like; you can change it all later. Your agent looks for sources while you answer, so your first page is ready soon after.</p>
    <div class="tiles" aria-hidden="true">${demo.map(([c, l, n]) => `<div class="tile" style="${cv(c)}"><b>${l}</b><span class="n">${n}</span><small>${n === '∞' ? 'lists' : 'a day'}</small></div>`).join('')}</div>
    ${conn}
    <ol class="steps">${STEPS.map((s, i) => `<li style="${cv(s.color)}"><i>${i + 1}</i>${esc(s.title)}</li>`).join('')}</ol>
    <div class="nav" style="margin-top:6px">
      ${resume ? `<button class="btn ghost" data-act="restart" type="button">Start over</button>` : ''}
      <button class="btn pri" data-act="start" type="button">${resume ? `Continue at step ${S.i + 1}` : 'Start'}${g('fwd')}</button>
    </div></section>`;
}
const shortMe = () => { const m = SERVER.me || 'me'; const i = m.lastIndexOf('/app/'); return i >= 0 ? m.slice(i + 5) : m.split('/').slice(-1)[0]; };

function vReader(st) {
  const cards = PERSONAS.map(p => {
    const x = pxOf(p.id), k = S.personas.indexOf(p.id);
    const day = (p.sections || []).map(s => `<i style="background:var(--${s.color}-c);width:${Math.max(10, s.per_day * 14)}px" title="${esc(s.label)}"></i>`).join('');
    const dayTxt = (p.sections || []).map(s => `${s.per_day} ${s.label.toLowerCase()}`).join(', ');
    return `<button class="pc" type="button" data-act="persona" data-id="${esc(p.id)}" aria-pressed="${k >= 0}" style="${cv(x.color)}">
      ${k >= 0 ? `<span class="num" aria-hidden="true">${k + 1}</span>` : ''}
      <span class="pc-top"><span class="pc-ic">${g(x.icon)}</span><h3>${esc(x.title || p.label)}</h3></span>
      <p>${esc(p.blurb || '')}</p>
      <span class="day" aria-label="A typical day: ${esc(dayTxt)}">${day}<small>${p.per_day} a day</small></span></button>`;
  }).join('');
  return `${head(st)}<p class="lead">Pick one, or two to blend. It sets sensible defaults for what you see, how much and how new; you can adjust all of it in the next steps.</p>
    <div class="body"><div class="pgrid" role="group" aria-label="Reader types">${cards}</div>
    ${S.personas.length === 2 ? `<p class="hint">Blending <b>${esc(pxOf(S.personas[0]).title)}</b> with <b>${esc(pxOf(S.personas[1]).title)}</b>. Tap one to remove it.</p>` : ''}
    </div>${navBar(st, {canNext: true, next: S.personas.length ? 'Continue' : 'Continue without'})}`;
}

function chipBox(key, items, placeholder, cls = '') {
  return `<div class="chips ${cls}" data-chips="${key}">${items.map((t, i) => chipHtml(key, t, i)).join('')}
    <input data-chipin="${key}" placeholder="${esc(items.length ? 'Add another' : placeholder)}" aria-label="${esc(placeholder)}" enterkeyhint="done" autocomplete="off"></div>`;
}
function chipHtml(key, t, i) {
  const label = typeof t === 'string' ? t : t.name;
  const sub = typeof t === 'object' && t.url && host(t.url) !== t.name ? `<small>${esc(host(t.url))}</small>` : '';
  return `<span class="chip"><span>${esc(label)}</span>${sub}<button type="button" data-act="unchip" data-key="${key}" data-i="${i}" aria-label="Remove ${esc(label)}">${g('x')}</button></span>`;
}
const host = u => { try { return new URL(u).host.replace(/^www\./, ''); } catch (e) { return u; } };
function suggs(key, list) {
  const have = new Set(chipList(key).map(x => (typeof x === 'string' ? x : x.name).toLowerCase()));
  const rest = list.filter(x => !have.has(x.toLowerCase()));
  return rest.length ? `<div class="sugg">${rest.map(x => `<button class="sg" type="button" data-act="sugg" data-key="${key}" data-v="${esc(x)}">${g('plus')}${esc(x)}</button>`).join('')}</div>` : '';
}

function vInterests(st) {
  const ex = [...new Set(S.personas.flatMap(id => pxOf(id).core))];
  const ex0 = ex.length ? ex : PX.generalist.core;
  return `${head(st)}<p class="lead">A few plain statements work best. Your agent uses them to find sources now and to rank what it finds every day.</p>
  <div class="body" style="${cv(st.color)}">
    <div class="q"><h2>What you want to read about</h2>${chipBox('core', S.interests.core, 'e.g. ' + ex0[0])}${suggs('core', ex0)}</div>
    <div class="q"><h2>Lately I’m into <small>optional · fades over time</small></h2>${chipBox('recent', S.interests.recent, 'e.g. how cities fund transit')}</div>
    <div class="q"><h2>Now and then, if it’s exceptional <small>optional · at most once a week</small></h2>${chipBox('occasional', S.interests.occasional, 'e.g. ' + OCC_EX[0])}${suggs('occasional', OCC_EX)}</div>
    <div class="q" style="${cv('red')}"><h2>Never show me <small>hard filter</small></h2>${chipBox('avoid', S.interests.avoid, 'e.g. ' + AVOID_EX[0], 'avoid')}${suggs('avoid', AVOID_EX)}
      <p class="hint">Anything matching these is dropped, however good it looks.</p></div>
  </div>${navBar(st)}`;
}

function vMedia(st) {
  const rows = MEDIA.map(m => `<button class="tr" type="button" data-act="media" data-id="${m.id}" aria-pressed="${S.media.includes(m.id)}" style="${cv(st.color)}">
      <span class="ti">${g(m.icon)}</span><span class="tt"><b>${esc(m.label)}</b><small>e.g. ${esc(m.ex)}</small></span><span class="sw" aria-hidden="true"></span></button>`).join('');
  return `${head(st)}<p class="lead">Turn on what you’d actually open. Videos and podcasts come with a summary from their show notes or transcript, so you can decide before you press play.</p>
    <div class="body"><div class="tl" role="group" aria-label="Media">${rows}</div>
    ${S.media.length ? `<p class="hint">${plural(S.media.length, 'kind')} on. Your agent looks for each one.</p>` : `<p class="hint">Nothing on yet. Skip to keep your reader type’s defaults.</p>`}</div>${navBar(st)}`;
}

function vPeople(st) {
  const ex = [...new Set(S.personas.flatMap(id => pxOf(id).people))].slice(0, 6);
  const im = S.imports;
  return `${head(st)}<p class="lead">Names, publications or links, as many as come to mind. Your agent finds their feeds. Imports bring in whole lists at once.</p>
  <div class="body" style="${cv(st.color)}">
    <div class="q"><h2>People and sources</h2>${chipBox('people', S.people, 'e.g. Matt Levine, or a link')}${suggs('people', ex.length ? ex : PX.generalist.people)}
      <p class="hint">Press Enter after each one, or paste a list. Links to a feed, Substack or YouTube channel are added straight away.</p></div>
    <div class="q"><h2>Import what you already follow <small>optional</small></h2>
    <div class="imp">
      <div class="ibox" style="${cv('orange')}"><h3><span class="ti">${g('mail')}</span>Substack</h3>
        <p>Your public profile lists the newsletters you read.</p>
        <div class="pre"><span>substack.com/@</span><input class="in" data-bind="substack" value="${esc(im.substack_handle)}" placeholder="yourname" autocomplete="off" autocapitalize="off" aria-label="Substack handle"></div></div>
      <div class="ibox" style="${cv('pink')}"><h3><span class="ti">${g('at')}</span>X accounts</h3>
        <p>Handles of people you like reading. Your agent finds where they publish; X itself isn’t fetched.</p>
        ${chipBox('xh', im.x_handles, '@handle')}</div>
      <div class="ibox" style="${cv('teal')}"><h3><span class="ti">${g('up2')}</span>X archive</h3>
        <p>Everyone you follow: <b>following.js</b> from your X data download (Settings › Your account › Download an archive).</p>
        ${nX() ? `<span class="ok">${g('check')}${plural(nX(), 'account')} from ${esc(im.x_archive_name)}</span>` : ''}
        <label class="btn sm file">${g('up2')}${nX() ? 'Replace file' : 'Choose following.js'}<input type="file" accept=".js,.json,text/javascript,application/json" data-file="x"></label>
        <span class="err" id="xErr" hidden></span></div>
      <div class="ibox" style="${cv('blue')}"><h3><span class="ti">${g('rss')}</span>OPML</h3>
        <p>Exported from Feedly, Inoreader, NetNewsWire or a podcast app.</p>
        ${nOpml() ? `<span class="ok">${g('check')}${plural(nOpml(), 'feed')} from ${esc(im.opml_name)}</span>` : ''}
        <label class="btn sm file">${g('up2')}${nOpml() ? 'Replace file' : 'Choose .opml'}<input type="file" accept=".opml,.xml,text/xml,text/x-opml" data-file="opml"></label>
        <span class="err" id="opmlErr" hidden></span></div>
    </div></div>
  </div>${navBar(st)}`;
}

function minutesOf(s) { const ms = s.media.filter(m => MB[m]); return ms.length ? ms.reduce((a, m) => a + MB[m].min, 0) / ms.length : 10; }
function unitOf(s, n) {
  const ms = s.media.filter(m => MB[m]); const us = [...new Set(ms.map(m => MB[m].unit))];
  const u = us.length === 1 ? us[0] : 'piece'; const units = us.length === 1 && MB[ms[0]].units ? MB[ms[0]].units : u + 's';
  return n === 1 ? u : units;
}
function dayMeaning() {
  const on = S.sections.filter(s => s.per_day > 0);
  const mins = Math.round(on.reduce((a, s) => a + s.per_day * minutesOf(s), 0) / 5) * 5;
  const parts = on.map(s => `<b>${s.per_day} ${esc(unitOf(s, s.per_day))}</b> from ${esc(s.label)}`);
  const list = parts.length > 1 ? parts.slice(0, -1).join(', ') + ' and ' + parts[parts.length - 1] : parts[0] || 'nothing yet';
  return `Each morning: ${list}. Opening everything takes about <b>${mins} min</b>; skimming the cards takes two. At least <b>${Math.min(S.fresh_min, S.per_day)}</b> will be from the past week when there are any.`;
}
function stackHtml() { return S.sections.filter(s => s.per_day > 0).map(s => `<i style="${cv(s.color)};flex:${s.per_day}" title="${esc(s.label)}: ${s.per_day}"></i>`).join(''); }

function vPage(st) {
  if (!S.sections.length) { const m = merged(); S.sections = m ? m.sections : JSON.parse(JSON.stringify(pOf('generalist').sections)); S.per_day = S.sections.reduce((a, s) => a + s.per_day, 0); }
  const secs = S.sections.map((s, i) => {
    const kopts = [...new Set(s.media.flatMap(m => KINDS[m] || []))];
    const kinds = new Set(s.kinds || []);
    const off = s.media.filter(m => !S.media.includes(m));
    return `<div class="sec" style="${cv(s.color)}">
      <div class="sec-h">
        <button class="sw8" type="button" data-act="palette" data-i="${i}" aria-label="Colour: ${s.color}. Change" aria-expanded="${!!s._pal}"></button>
        <input class="name" value="${esc(s.label)}" data-bind="seclabel" data-i="${i}" aria-label="Section name" maxlength="40">
        <span class="stp" aria-label="Per day"><button type="button" data-act="secn" data-i="${i}" data-d="-1" aria-label="One fewer">${g('minus')}</button><b data-secn="${i}">${s.per_day}</b><button type="button" data-act="secn" data-i="${i}" data-d="1" aria-label="One more">${g('plus')}</button></span>
      </div>
      ${s._pal ? `<div class="pal" role="group" aria-label="Colour">${COLORS.map(c => `<button type="button" data-act="color" data-i="${i}" data-c="${c}" style="${cv(c)}" aria-pressed="${c === s.color}" aria-label="${c}"></button>`).join('')}</div>` : ''}
      <div class="sec-b">
        <span class="lab">How new</span>
        <div><span class="segc" role="group" aria-label="How new">${FRESH.map(([f, l]) => `<button type="button" data-act="fresh" data-i="${i}" data-f="${f}" aria-pressed="${s.freshness === f}">${l}</button>`).join('')}</span>
          <span class="hint" style="margin-left:6px">${FRESH_HINT[s.freshness] || ''}</span></div>
        <span class="lab">From</span>
        <div class="opts">${MEDIA.map(m => `<button type="button" class="op ${S.media.includes(m.id) ? '' : 'off'}" data-act="secmedia" data-i="${i}" data-m="${m.id}" aria-pressed="${s.media.includes(m.id)}">${g(m.icon)}${esc(m.label)}</button>`).join('')}</div>
        ${off.length ? `<p class="warn">${esc(off.map(m => MB[m].label).join(', '))} ${off.length === 1 ? 'is' : 'are'} off in step 3, so ${off.length === 1 ? 'it' : 'they'} won’t be searched.</p>` : ''}
        ${kopts.length ? `<span class="lab">Kinds you like here <span style="font-weight:500">(optional)</span></span>
        <div class="opts">${kopts.map(k => `<button type="button" class="op" data-act="kind" data-i="${i}" data-k="${esc(k)}" aria-pressed="${kinds.has(k)}">${esc(k)}</button>`).join('')}</div>` : ''}
        ${S.sections.length > 1 ? `<button class="btn ghost sm rm" type="button" data-act="secdel" data-i="${i}">${g('trash')}Remove section</button>` : ''}
      </div></div>`;
  }).join('');
  return `${head(st)}<p class="lead">Each section becomes a colour-coded column in your reader, or a list on your phone. Rename, recolour and set how many a day.</p>
  <div class="body">
    <div class="daybox" style="${cv(st.color)}">
      <div class="dayrow"><span class="daynum" id="daynum">${S.per_day}</span><span class="t"><b>a day in total</b><small>${S.sections.length} sections · change any count below</small></span></div>
      <input type="range" min="1" max="15" value="${S.per_day}" data-bind="perday" aria-label="How many a day">
      <div class="stack" id="stack" aria-hidden="true">${stackHtml()}</div>
      <p class="meaning" id="meaning">${dayMeaning()}</p>
      <div class="dayrow" style="gap:10px"><span class="t"><b style="font-size:15px">From the past week, at least</b><small>so new work always shows up next to the backlog</small></span>
        <span class="stp"><button type="button" data-act="freshmin" data-d="-1" aria-label="Fewer">${g('minus')}</button><b id="freshmin">${Math.min(S.fresh_min, S.per_day)}</b><button type="button" data-act="freshmin" data-d="1" aria-label="More">${g('plus')}</button></span></div>
    </div>
    <div class="secs">${secs}</div>
    ${S.sections.length < 8 ? `<button class="addsec" type="button" data-act="secadd">${g('plus')}Add a section</button>` : ''}
    <details class="more"><summary>${g('fwd')}Cost and model</summary>
      <div class="q" style="margin-top:10px"><p class="hint">The daily run uses a cheap model to sort everything and a stronger one only for the few items you’ll see. It stops at the cap.</p>
        <div class="dayrow" style="gap:10px"><span class="t"><b style="font-size:15px">Daily budget cap</b><small>usually well under this</small></span>
          <span class="pre" style="width:120px"><span>$</span><input class="in" type="number" min="0.05" max="5" step="0.05" value="${S.budget.usd_per_day}" data-bind="budget" aria-label="Dollars per day"></span></div>
        <span class="segc" role="group" aria-label="Runs on">${[['claude-cli','Your Claude subscription'],['api','Anthropic API key']].map(([v, l]) => `<button type="button" data-act="runner" data-v="${v}" aria-pressed="${S.budget.runner === v}" style="${cv(st.color)}">${l}</button>`).join('')}</span></div>
    </details>
  </div>${navBar(st)}`;
}

function vLists(st) {
  const ids = [...new Set([...S.personas.flatMap(id => pxOf(id).lists), ...(merged() ? merged().lists : [])])];
  const first = ids.length ? ids : ['classics','pg','lw_best','owid'];
  const rest = LISTS.map(l => l.id).filter(id => !first.includes(id));
  const sel = new Set(S.backlogs.map(b => b.id));
  const syl = S.interests.core.slice(0, 2).map(t => ({id:'syl_' + slug(t), name:`Reading list: ${t}`, desc:'Your agent looks for a good course syllabus or canonical list on this.', kind:'list', from:[]}));
  const row = l => `<button class="lr" type="button" data-act="list" data-id="${esc(l.id)}" aria-pressed="${sel.has(l.id)}" style="${cv(st.color)}">
      <span class="box">${g('check')}</span><span class="tt"><b>${esc(l.name)}</b><small>${esc(l.desc)}</small></span></button>`;
  const more = rest.map(id => LB[id]).filter(Boolean);
  return `${head(st)}<p class="lead">The backlog fills quiet days and sits in its own tab. These are suggestions: your agent finds each list and checks it’s real before adding it.</p>
  <div class="body">
    <div class="q"><h2>Suggested for you</h2><div class="ll">${[...syl, ...first.map(id => LB[id]).filter(Boolean)].map(row).join('')}</div></div>
    ${more.length ? `<details class="more"><summary>${g('fwd')}More lists</summary><div class="ll" style="margin-top:10px">${more.map(row).join('')}</div></details>` : ''}
    <div class="q"><h2>Your own list <small>optional</small></h2>
      <div class="field"><label for="ownUrl">A link to a list</label><input class="in" id="ownUrl" data-bind="ownurl" value="${esc(S.own.url)}" placeholder="https://… (a blog post, Goodreads shelf, syllabus)" inputmode="url" autocomplete="off"></div>
      <div class="field"><label for="ownPaste">Or paste one, a title or link per line</label><textarea class="in" id="ownPaste" data-bind="ownpaste" placeholder="Seeing Like a State&#10;https://…">${esc(S.own.paste)}</textarea></div></div>
  </div>${navBar(st, {next:'Finish'})}`;
}

function vDone() {
  const p = profile();
  const tiles = p.sections.map(s => `<div class="tile" style="${cv(s.color)}"><b>${esc(s.label)}</b><span class="n">${s.per_day}</span><small>a day · ${esc(FRESH.find(f => f[0] === s.freshness)?.[1] || '')}</small></div>`).join('');
  const li = (k, v) => v ? `<div><dt>${k}</dt><dd>${v}</dd></div>` : '';
  const names = p.media.map(m => MB[m] ? MB[m].label : m).join(', ');
  const tuneLine = S.tuning && S.tuning.n_sets ? `<p class="hint">${g('check')} Tuned with ${plural(S.tuning.n_sets, 'set')}.</p>` : '';
  return `<section class="hero">
    <div class="kick" style="${cv('green')}"><span class="ic">${g('check')}</span>All set</div>
    <h1 class="h1">Here’s your daily page</h1>
    <p class="lead">${p.per_day} a day, at least ${p.fresh_min} from the past week. ${SERVER.on ? `Saved to <code>${esc(shortMe())}/profile.yaml</code>.` : 'Copy your profile below and give it to your agent.'}</p>
    <div class="tiles">${tiles}</div>
    ${SERVER.on ? readyBox() : ''}
    <div class="cta" style="${cv('violet')}">
      <h2>${g('tune')}Tune it <small style="font-weight:500;color:var(--ink2);font-size:14px">2–3 min, optional</small></h2>
      <p>Pick the best and worst of four real items, about ten times. Comparing teaches the ranking more than ratings do, and a couple of repeats show how sure to be.</p>
      ${tuneLine}
      <div class="row"><button class="btn pri" type="button" data-act="tune">${S.tuning && S.tuning.n_sets ? 'Tune again' : 'Start tuning'}${g('fwd')}</button></div>
    </div>
    <dl class="sum" style="margin:0">
      ${li('Reader', esc(S.personas.map(id => pxOf(id).title || id).join(' + ') || '—'))}
      ${li('Media', esc(names))}
      ${li('Interests', esc([...p.interests.core, ...p.interests.recent].join(' · ')) || '<span class="hint">none yet</span>')}
      ${li('Avoid', esc(p.interests.avoid.join(' · ')))}
      ${li('Sources', esc([`${plural(p.people.length, 'name')}`, p.imports.substack_handle && 'Substack @' + p.imports.substack_handle, p.imports.x_handles.length && plural(p.imports.x_handles.length, 'X account'), nX() && plural(nX(), 'archived follow'), nOpml() && plural(nOpml(), 'OPML feed')].filter(Boolean).join(' · ')))}
      ${li('Backlog', esc(p.backlogs.map(b => b.name).join(' · ')))}
      ${li('Budget', `$${p.budget.usd_per_day} a day cap · ${p.budget.runner === 'api' ? 'API key' : 'Claude subscription'}`)}
    </dl>
    ${SERVER.on ? '' : staticHandoff()}
    <div class="nav"><button class="btn ghost" type="button" data-act="edit">${g('back')}Change answers</button>
      ${SERVER.on ? `<a class="btn" href="../" style="margin-left:auto">Open reader${g('out')}</a>` : `<button class="btn pri" type="button" data-act="copyAll" style="margin-left:auto">${g('copy')}Copy for my agent</button>`}</div>
  </section>`;
}

function readyBox() {
  const st = STATUS, ready = st && st.page && st.page.ready;
  if (ready) return `<div class="cta" id="readyBox" style="${cv('green')}"><h2>${g('check')}Your first page is ready</h2>
    <p>${plural(st.page.n_items || 0, 'item')} picked from ${plural(st.n_sources, 'source')}. It gets better as you read and skip.</p>
    <div class="row"><a class="btn pri" href="../">See your first page${g('fwd')}</a></div></div>`;
  const n = st ? st.n_sources : 0, started = st && (st.agent || st.n_done || st.n_items);
  return `<div class="cta" id="readyBox" style="${cv('teal')}"><h2>${g('spin', 'spin')}${started ? 'Your agent is building your first page' : 'Waiting for your agent to start'}</h2>
    <p>${n ? `${plural(n, 'source')} found so far. ` : ''}This page shows a link the moment it’s ready, usually a few minutes after the agent starts. Meanwhile, tuning helps it rank.</p></div>`;
}

function agentPrompt() {
  return `Set up daily-reads for me. In the daily-reads repo, follow AGENTS.md. Save the profile below as me/profile.yaml${S.imports.opml_feeds.length || S.imports.x_ids.length ? ' and the imports as the files named' : ''}, run \`python onboarding/serve.py --plan\` to turn it into search tasks (me/agent_tasks.jsonl), work through them, then build my first page.`;
}
function importsBlock() {
  const out = [];
  if (S.imports.opml_feeds.length) out.push(`# me/imports/opml_feeds.json\n${JSON.stringify(S.imports.opml_feeds)}`);
  if (S.imports.x_ids.length) out.push(`# me/imports/x_following.json\n${JSON.stringify({account_ids: S.imports.x_ids})}`);
  return out.join('\n\n');
}
function handoffText() { const ib = importsBlock(); return `${agentPrompt()}\n\n${profileYaml()}${ib ? '\n' + ib + '\n' : ''}`; }
function staticHandoff() {
  return `<div class="cta" style="${cv('blue')}"><h2>${g('copy')}Give this to your agent</h2>
    <p>Paste it into Claude Code (or any coding agent) in the daily-reads repo. It saves the profile, starts the searches and builds your first page.</p>
    <pre class="yaml" tabindex="0">${esc(handoffText())}</pre>
    <div class="row"><button class="btn pri" type="button" data-act="copyAll">${g('copy')}Copy</button>
      <button class="btn" type="button" data-act="dlYaml">${g('dl')}Download profile.yaml</button></div></div>`;
}

/* ---------------------------------------------------------------- tune view */
const TYPES = {paper:'Paper', report:'Report', post:'Post', essay:'Essay', roundup:'Roundup', talk:'Talk', video:'Video', podcast:'Podcast', news:'News'};
let T = null; // {bws, set, ans, t0, basis, secs}
async function startTune() {
  S.view = 'tune'; render();
  let data = null;
  try { data = SERVER.on ? await api('/api/candidates') : await fetch('../data.json', {cache:'no-store'}).then(r => r.json()).then(d => ({basis: d.sample === false ? 'your page' : 'sample', sections: d.sections || [], items: d.items || []})); } catch (e) {}
  const items = ((data && data.items) || []).filter(it => it && it.id && (it.title || it.headline)).map(it => Object.assign({type: it.type || 'post'}, it));
  if (items.length < 8) { T = {empty: true}; render(); return; }
  const secs = {};
  (data.sections || []).forEach(s => secs[s.id] = s);
  S.sections.forEach(s => secs[s.id] = secs[s.id] || s);
  T = {bws: new Tune.BWS(items, {seed: Date.now() & 0xffffffff}), basis: data.basis, secs};
  nextSet(); render();
}
function nextSet() { T.set = T.bws.next(); T.ans = {best:null, worst:null, none:false, why:''}; T.t0 = Date.now(); }
function secColor(id, i) { const s = T.secs[id]; return (s && s.color && COLORS.includes(s.color)) ? s.color : COLORS[Math.abs([...String(id || i)].reduce((a, c) => a + c.charCodeAt(0), 0)) % COLORS.length]; }
function markHtml(it) {
  const m = it.mark || {};
  if (m.kind === 'logo' && m.logo && !/^https?:/i.test(m.logo)) return `<span class="mk logo"><img src="../${esc(m.logo.replace(/^\//, ''))}" alt="" loading="lazy" onerror="this.parentNode.className='mk mono';this.parentNode.textContent='${esc(initials(it.source))}'"></span>`;
  if (m.text) return `<span class="mk" style="--pm:${esc(/^#[0-9a-f]{3,8}$/i.test(m.color || '') ? m.color : '#333')}">${m.sub ? `<small>${esc(m.sub)}</small>` : ''}<b>${esc(m.text)}</b></span>`;
  return `<span class="mk mono">${esc(initials(it.source))}</span>`;
}
const initials = s => (String(s || '?').replace(/[^A-Za-z0-9 ]/g, ' ').trim().split(/\s+/).slice(0, 2).map(w => w[0]).join('') || '?').toUpperCase();
function tcard(id, k) {
  const it = T.bws.byId[id], a = T.ans, c = secColor(it.section, k);
  const sec = T.secs[it.section];
  const kind = it.kind || TYPES[it.type] || 'Piece';
  const by = it.authors ? (Array.isArray(it.authors) ? it.authors.join(', ') : it.authors) : '';
  const head = it.headline || it.title;
  return `<article class="tc ${a.best === id ? 'best' : ''} ${a.worst === id ? 'worst' : ''}" style="${cv(c)}">
    <div class="tc-top">${markHtml(it)}<div class="tc-src"><b>${esc(it.source || '')}</b><span>${esc(by || (it.affiliation || ''))}</span></div></div>
    <div class="meta"><span class="tag c">${esc(kind)}</span>${sec ? `<span class="tag soft">${esc(sec.label)}</span>` : ''}${it.date ? `<span>${esc(fmtDate(it.date))}</span>` : ''}${it.minutes ? `<span>· ${it.minutes} min</span>` : ''}</div>
    <h3>${esc(head)}</h3>
    ${it.title && it.headline && it.title !== it.headline ? `<p class="orig">${esc(it.title)}</p>` : ''}
    ${it.summary ? `<p class="sm" id="sm${k}">${esc(it.summary)}</p>${it.summary.length > 220 ? `<button class="moreb" type="button" data-act="smore" data-k="${k}">More</button>` : ''}` : ''}
    <div class="tc-acts"><button class="b" type="button" data-act="best" data-id="${esc(id)}" aria-pressed="${a.best === id}">${g('up')}Most</button>
      <button class="w" type="button" data-act="worst" data-id="${esc(id)}" aria-pressed="${a.worst === id}">${g('down')}Least</button></div>
  </article>`;
}
function fmtDate(d) { const t = new Date(d + (d.length === 10 ? 'T12:00:00' : '')); if (isNaN(t)) return d; const days = Math.round((Date.now() - t) / 864e5); return days <= 0 ? 'today' : days === 1 ? 'yesterday' : days < 7 ? `${days} days ago` : t.toLocaleDateString(undefined, {month:'short', day:'numeric', year: days > 300 ? 'numeric' : undefined}); }

function vTune() {
  const kick = `<div class="kick" style="${cv('violet')}"><span class="ic">${g('tune')}</span>Tune it</div>`;
  if (!T) return `${kick}<h1 class="h1">Loading items…</h1>`;
  if (T.empty) return `${kick}<h1 class="h1">Not enough items yet</h1><p class="lead">Tuning needs at least 8 real items. Come back once your agent has fetched a first batch; this page will find them.</p>
    <div class="nav"><button class="btn ghost" type="button" data-act="tuneexit">${g('back')}Back</button><button class="btn pri" type="button" data-act="tune">Try again</button></div>`;
  if (T.result) return vTuneResult(kick);
  const b = T.bws, k = b.sets.length, a = T.ans;
  const est = Math.max(k + 1, b.opts.maxSets);
  const segs = Array.from({length: est}, (_, i) => `<i class="seg ${i < k ? 'done' : i === k ? 'now' : ''}" style="${cv('violet')}"></i>`).join('');
  const canNext = a.none || (a.best && a.worst);
  return `${kick}<h1 class="h1">Which would you most want to read?</h1>
  <p class="lead">Tap <b>Most</b> on one and <b>Least</b> on another. Comparing shows what wins when everything is decent; ratings don’t.${T.basis === 'sample' ? ' These are sample items until your own arrive, so this mostly teaches which kinds of piece you prefer.' : ''}</p>
  <div class="body tq">
    <div class="tbar"><div class="segs" aria-hidden="true">${segs}</div><span>Set ${k + 1} of about ${b.opts.maxSets}</span></div>
    <div class="tgrid">${T.set.shown.map((id, i) => tcard(id, i)).join('')}</div>
    <div class="tfoot">
      <input class="in" data-bind="why" value="${esc(a.why)}" maxlength="200" placeholder="Why? (optional, one line)" aria-label="Why, optional">
      <div class="row"><button class="btn ${a.none ? 'pri' : ''}" type="button" data-act="none" aria-pressed="${a.none}">${g('x')}None of these</button>
        ${k >= 4 ? `<button class="btn ghost" type="button" data-act="tunefinish">Finish now</button>` : ''}</div>
    </div>
  </div>
  <div class="nav"><button class="btn ghost" type="button" data-act="${k ? 'tuneundo' : 'tuneexit'}">${g('back')}${k ? 'Undo' : 'Back'}</button>
    <button class="btn pri" type="button" data-act="tunenext" ${canNext ? '' : 'disabled'}>Next${g('fwd')}</button></div>`;
}
function vTuneResult(kick) {
  const r = T.result, top = r.scores.slice(0, 5), bot = r.scores.slice(-3).reverse().filter(x => !top.includes(x));
  const li = x => `<li style="${cv(secColor(x.section))}"><i></i><span>${esc(x.title)}<br><small class="hint">${esc(x.source || '')}</small></span><em>${x.u > 0 ? '+' : ''}${x.u}</em></li>`;
  const c = r.consistency;
  const cons = c.repeats ? (c.rate >= 0.75 ? `You answered the repeats the same way (${c.agree} of ${c.repeats}), so these are firm.` : `Your repeats differed (${c.agree} of ${c.repeats} matched), so your agent will treat these as soft hints. That’s normal when everything is decent.`) : '';
  return `${kick}<h1 class="h1">Thanks, that helps</h1>
  <p class="lead">${plural(r.n_sets, 'set')}, ${plural(r.scores.length, 'item')} compared. ${cons} ${SERVER.on ? 'Saved to your profile.' : 'Added to your profile below.'}</p>
  <div class="body res">
    <div class="q"><h2>You leaned towards</h2><ol>${top.map(li).join('')}</ol></div>
    ${bot.length ? `<div class="q"><h2>And away from</h2><ol>${bot.map(li).join('')}</ol></div>` : ''}
  </div>
  <div class="nav"><button class="btn ghost" type="button" data-act="tune">Tune again</button>
    <button class="btn pri" type="button" data-act="tuneexit">Done${g('fwd')}</button></div>`;
}
async function finishTune() {
  T.result = T.bws.result({basis: T.basis});
  S.tuning = T.result; persist();
  if (SERVER.on) { try { await api('/api/tuning', {tuning: T.result}); } catch (e) { toast('Couldn’t save to the server; kept in this browser.'); } }
  render();
}

/* ---------------------------------------------------------------- agent panel */
function agentHtml() {
  if (!SERVER.on) return `<div class="agent"><div class="ag-h"><span class="dot off"></span><div><b>Your agent isn’t connected</b>
    <small>${SERVER.checked ? 'This page was opened without the local server. Your answers stay in this browser; at the end you’ll copy them for your agent. To let it search while you answer, ask it to run <code>python onboarding/serve.py</code>.' : 'Checking…'}</small></div></div></div>`;
  const st = STATUS || {tasks:[], sources:[], items:[], n_sources:0, n_tasks:0, n_done:0, n_items:0, page:{}};
  const ag = st.agent || {};
  const working = ag.state === 'working' || st.tasks.some(t => t.status === 'working');
  const ready = st.page && st.page.ready;
  let dot = 'wait', title = 'Waiting for your agent', sub = st.n_tasks
    ? `${plural(st.n_tasks, 'search task')} ready in <code>${esc(shortMe())}/agent_tasks.jsonl</code>. If nothing happens, ask your agent to start on them; AGENTS.md has the steps.`
    : 'Answer the first question and search tasks appear here.';
  if (ready) { dot = 'on'; title = 'Your first page is ready'; sub = 'More sources keep arriving; tomorrow’s page uses them.'; }
  else if (working || st.n_sources) { dot = 'on'; title = 'Your agent is finding sources…'; sub = esc(ag.message || (st.n_items ? 'Fetching the first items.' : 'Checking feeds as they’re found.')); }
  else if (ag.state === 'error') { dot = 'off'; title = 'Your agent hit a problem'; sub = esc(ag.message || 'Check its terminal.'); }
  const order = {working:0, open:1, failed:2, done:3, skipped:4};
  const tasks = st.tasks.slice().sort((a, b) => (order[a.status] ?? 1) - (order[b.status] ?? 1) || (a.priority || 2) - (b.priority || 2)).slice(0, 6);
  const ic = s => s === 'done' ? g('check') : s === 'working' ? g('spin', 'spin') : s === 'failed' ? g('x') : s === 'skipped' ? g('minus') : g('circle');
  const secC = id => { const s = S.sections.find(x => x.id === id); return s ? s.color : null; };
  const srcs = st.sources.slice(-8).reverse();
  const items = (st.items || []).slice(0, 4);
  return `<div class="agent">
    <div class="ag-h"><span class="dot ${dot}"></span><div><b>${title}</b><small>${sub}</small></div></div>
    <div class="ag-m"><div><b>${st.n_sources}</b><small>sources</small></div><div><b>${st.n_done}/${st.n_tasks}</b><small>tasks done</small></div><div><b>${st.n_items}</b><small>items</small></div></div>
    ${tasks.length ? `<div class="ag-s"><h3>Searching</h3><ul class="ag-l">${tasks.map(t => `<li class="${esc(t.status)}"><span class="st">${ic(t.status)}</span><span>${esc(t.title)}${t.note ? ` <em>· ${esc(t.note)}</em>` : ''}</span></li>`).join('')}</ul></div>` : ''}
    ${srcs.length ? `<div class="ag-s"><h3>Sources found</h3><ul class="ag-l">${srcs.map(s => { const c = secC(s.section); return `<li><i class="sd" style="${c ? cv(c) : '--c:var(--ink2)'}"></i><span>${esc(s.name || host(s.url))}</span><em>${esc(s.type || '')}</em></li>`; }).join('')}</ul></div>` : ''}
    ${items.length ? `<div class="ag-s"><h3>First items</h3><ul class="ag-l">${items.map(it => { const c = secC(it.section); return `<li><i class="sd" style="${c ? cv(c) : '--c:var(--ink2)'}"></i><span>${esc(it.title)} <em>· ${esc(it.source)}</em></span></li>`; }).join('')}</ul></div>` : ''}
    ${ready ? `<div class="ag-go"><a class="btn pri" href="../">See your first page${g('fwd')}</a></div>` : ''}
  </div>`;
}
function renderAgent() {
  const html = agentHtml();
  $('#aside').innerHTML = html;
  if ($('#sheet').classList.contains('show')) $('#sheetBody').innerHTML = html;
  const st = STATUS, chip = $('#achip');
  const dot = !SERVER.on ? 'off' : st && (st.n_sources || (st.agent && st.agent.state === 'working')) ? 'on' : 'wait';
  chip.querySelector('.dot').className = 'dot ' + dot;
  $('#achipT').textContent = !SERVER.on ? 'Not connected' : st && st.page && st.page.ready ? 'Page ready' : st && st.n_sources ? plural(st.n_sources, 'source') : st && st.n_tasks ? `${st.n_tasks} tasks` : 'Agent';
}
function openSheet(on) {
  $('#sheet').classList.toggle('show', on); $('#scrim').classList.toggle('show', on);
  $('#achip').setAttribute('aria-expanded', on);
  if (on) { $('#sheetBody').innerHTML = agentHtml(); $('#sheetX').focus(); }
}

/* ---------------------------------------------------------------- render + navigation */
function render() {
  const main = $('#main');
  const st = STEPS[S.i];
  main.innerHTML = S.view === 'welcome' ? vWelcome() : S.view === 'done' ? vDone() : S.view === 'tune' ? vTune()
    : ({reader:vReader, interests:vInterests, media:vMedia, people:vPeople, page:vPage, lists:vLists})[st.id](st);
  renderTop(); renderAgent();
  const h = S.view === 'step' ? '#' + st.id : '#' + S.view;
  if (location.hash !== h) history.replaceState(null, '', h);
}
function go(view, i) {
  S.view = view; if (i !== undefined) S.i = Math.max(0, Math.min(STEPS.length - 1, i));
  persist(); render(); window.scrollTo({top: 0});
  const h = $('#main .h1'); if (h) { h.setAttribute('tabindex', '-1'); h.focus({preventScroll: true}); }
}
function commitChipInputs() { $$('[data-chipin]').forEach(inp => { if (inp.value.trim()) addChips(inp.dataset.chipin, inp.value, false); inp.value = ''; }); }
function advance(skip) {
  commitChipInputs();
  const st = STEPS[S.i];
  if (st.id === 'reader' && !S.personas.length) { S.personas = ['generalist']; applyPersonas(); S.personas = []; }
  save(st.id + (skip ? ':skip' : ''));
  if (S.i < STEPS.length - 1) go('step', S.i + 1);
  else { go('done'); save('done'); }
}

/* ---------------------------------------------------------------- chips */
function chipList(key) {
  return key === 'people' ? S.people : key === 'xh' ? S.imports.x_handles : S.interests[key];
}
function parseToken(key, raw) {
  const t = raw.trim().replace(/^[-•*]\s*/, ''); if (!t) return null;
  if (key === 'xh') { const m = t.match(/(?:x|twitter)\.com\/@?([A-Za-z0-9_]{1,15})/i) || t.match(/^@?([A-Za-z0-9_]{1,15})$/); return m ? m[1] : null; }
  if (key === 'people') {
    if (/^@[A-Za-z0-9_]{1,15}$/.test(t)) { addTo('xh', t.slice(1)); setTimeout(() => refreshChips('xh'), 0); toast(`${t} added under X accounts`); return null; }
    if (/^https?:\/\//i.test(t) || /^[a-z0-9-]+(\.[a-z0-9-]+)+(\/\S*)?$/i.test(t)) { const url = /^https?:/i.test(t) ? t : 'https://' + t; return {name: host(url), url}; }
    return {name: t.slice(0, 120)};
  }
  return t.slice(0, 200);
}
function addTo(key, v) {
  const L = chipList(key), name = (typeof v === 'string' ? v : v.name).toLowerCase();
  if (L.some(x => (typeof x === 'string' ? x : x.name).toLowerCase() === name)) return false;
  L.push(v); return true;
}
function addChips(key, text, rerender = true) {
  const parts = key === 'core' || key === 'recent' ? text.split(/\n+/) : text.split(/[\n,;]+/);
  let n = 0; for (const p of parts) { const v = parseToken(key, p); if (v && addTo(key, v)) n++; }
  persist(); if (rerender && n) refreshChips(key);
  return n;
}
function refreshChips(key) {
  const box = $(`[data-chips="${key}"]`); if (!box) return render();
  const inp = box.querySelector('input'); const focus = document.activeElement === inp;
  $$('.chip', box).forEach(c => c.remove());
  inp.insertAdjacentHTML('beforebegin', chipList(key).map((t, i) => chipHtml(key, t, i)).join(''));
  inp.placeholder = chipList(key).length ? 'Add another' : inp.getAttribute('aria-label');
  const sg = box.parentNode.querySelector('.sugg');
  if (sg) { $$('.sg', sg).forEach(b => { if (chipList(key).some(x => (typeof x === 'string' ? x : x.name).toLowerCase() === b.dataset.v.toLowerCase())) b.remove(); }); }
  if (focus) inp.focus();
}

/* ---------------------------------------------------------------- file imports (parsed here; nothing is uploaded anywhere but your local server) */
async function readFile(kind, file) {
  const err = $(kind === 'opml' ? '#opmlErr' : '#xErr');
  try {
    if (file.size > 6e6) throw new Error('That file is over 6 MB.');
    const text = await file.text();
    if (kind === 'opml') {
      const doc = new DOMParser().parseFromString(text, 'text/xml');
      if (doc.querySelector('parsererror')) throw new Error('That doesn’t look like an OPML file.');
      const feeds = $$('outline', doc).map(o => ({title: o.getAttribute('title') || o.getAttribute('text') || '', url: o.getAttribute('xmlUrl') || o.getAttribute('xmlurl') || '', html: o.getAttribute('htmlUrl') || undefined})).filter(f => /^https?:\/\//i.test(f.url));
      if (!feeds.length) throw new Error('No feeds found in that file.');
      S.imports.opml_feeds = feeds.slice(0, 2000); S.imports.opml_name = file.name;
      pendingImports.opml_text = text.slice(0, 6e6); pendingImports.opml_feeds = S.imports.opml_feeds;
    } else {
      const j = JSON.parse(text.slice(text.indexOf('[')));
      const ids = [...new Set(j.map(x => x && (x.following || x.follower || x) && (x.following || x.follower || x).accountId).filter(Boolean).map(String))];
      if (!ids.length) throw new Error('No accounts found. Choose following.js from the archive’s data folder.');
      S.imports.x_ids = ids.slice(0, 20000); S.imports.x_archive_name = file.name;
      pendingImports.x_following_ids = S.imports.x_ids;
    }
    persist(); render(); save('people:import');
  } catch (e) {
    if (err) { err.hidden = false; err.textContent = e instanceof SyntaxError ? 'Couldn’t read that file. Choose following.js from the archive’s data folder.' : e.message; }
  }
}

/* ---------------------------------------------------------------- events */
document.addEventListener('click', e => {
  const a = e.target.closest('[data-act]');
  if (!a) { const box = e.target.closest('.chips'); if (box) box.querySelector('input')?.focus(); return; }
  const d = a.dataset, i = +d.i;
  switch (d.act) {
    case 'start': if (!S.started) S.started = new Date().toISOString(); go('step', S.started && S.i ? S.i : 0); break;
    case 'restart': { const keepT = S.tuning; S = blank(); S.tuning = keepT; S.started = new Date().toISOString(); go('step', 0); break; }
    case 'back': if (S.view === 'step' && S.i > 0) go('step', S.i - 1); else go('welcome'); break;
    case 'next': advance(false); break;
    case 'skip': advance(true); break;
    case 'edit': go('step', 0); break;
    case 'persona': {
      const k = S.personas.indexOf(d.id);
      if (k >= 0) S.personas.splice(k, 1); else { S.personas.push(d.id); if (S.personas.length > 2) S.personas.shift(); }
      applyPersonas(); persist(); render(); break;
    }
    case 'sugg': addChips(d.key, d.v); a.remove(); break;
    case 'unchip': chipList(d.key).splice(i, 1); persist(); refreshChips(d.key); break;
    case 'media': {
      const on = S.media.includes(d.id);
      S.media = on ? S.media.filter(m => m !== d.id) : [...S.media, d.id];
      S.touched.media = true;
      if (!on) coverMedia();
      persist(); render(); break;
    }
    case 'palette': S.sections.forEach((s, j) => s._pal = j === i ? !s._pal : false); render(); break;
    case 'color': S.sections[i].color = d.c; S.sections[i]._pal = false; S.touched.sections = true; persist(); render(); break;
    case 'secn': { const s = S.sections[i]; s.per_day = Math.max(0, Math.min(10, s.per_day + +d.d)); S.per_day = Math.max(1, S.sections.reduce((x, y) => x + y.per_day, 0)); S.fresh_min = Math.min(S.fresh_min, S.per_day); S.touched.sections = S.touched.count = true; persist(); updDay(); break; }
    case 'secdel': if (S.sections.length > 1) { S.sections.splice(i, 1); S.per_day = Math.max(1, S.sections.reduce((x, y) => x + y.per_day, 0)); S.touched.sections = true; persist(); render(); } else toast('Keep at least one section.'); break;
    case 'secadd': { const used = new Set(S.sections.map(s => s.color)); const c = COLORS.find(x => !used.has(x)) || 'blue';
      let id = 'section', n = 2; while (S.sections.some(s => s.id === id)) id = 'section_' + n++;
      S.sections.push({id, label:'New section', color:c, media:S.media.slice(0, 2).length ? S.media.slice(0, 2) : ['blogs'], per_day:1, freshness:'mixed'});
      S.per_day += 1; S.touched.sections = true; persist(); render();
      const ins = $$('input.name'); const last = ins[ins.length - 1]; if (last) { last.focus(); last.select(); } break; }
    case 'fresh': S.sections[i].freshness = d.f; S.touched.sections = true; persist(); render(); break;
    case 'secmedia': { const s = S.sections[i]; s.media = s.media.includes(d.m) ? s.media.filter(m => m !== d.m) : [...s.media, d.m]; if (!s.media.length) s.media = [d.m]; if (!S.media.includes(d.m) && s.media.includes(d.m)) { S.media.push(d.m); S.touched.media = true; }
      const ok = new Set(s.media.flatMap(m => KINDS[m] || [])); if (s.kinds) s.kinds = s.kinds.filter(k => ok.has(k)); S.touched.sections = true; persist(); render(); break; }
    case 'kind': { const s = S.sections[i]; s.kinds = s.kinds || []; s.kinds = s.kinds.includes(d.k) ? s.kinds.filter(k => k !== d.k) : [...s.kinds, d.k]; S.touched.sections = true; persist(); a.setAttribute('aria-pressed', s.kinds.includes(d.k)); break; }
    case 'freshmin': S.fresh_min = Math.max(0, Math.min(S.per_day, Math.min(S.fresh_min, S.per_day) + +d.d)); S.touched.count = true; persist(); updDay(); break;
    case 'runner': S.budget.runner = d.v; persist(); $$('[data-act=runner]').forEach(b => b.setAttribute('aria-pressed', b.dataset.v === d.v)); break;
    case 'list': {
      const k = S.backlogs.findIndex(b => b.id === d.id);
      if (k >= 0) S.backlogs.splice(k, 1);
      else if (LB[d.id]) S.backlogs.push(listToBacklog(LB[d.id]));
      else if (d.id.startsWith('syl_')) { const t = S.interests.core.find(x => 'syl_' + slug(x) === d.id); if (t) S.backlogs.push({id:d.id, name:`Reading list: ${t}`, kind:'list', from:[], suggested:true}); }
      S.touched.lists = true; persist(); a.setAttribute('aria-pressed', k < 0); break;
    }
    case 'tune': T = null; startTune(); break;
    case 'tuneexit': T = null; go('done'); break;
    case 'best': case 'worst': {
      const other = d.act === 'best' ? 'worst' : 'best';
      T.ans[d.act] = T.ans[d.act] === d.id ? null : d.id; if (T.ans[other] === d.id) T.ans[other] = null; T.ans.none = false;
      render(); break;
    }
    case 'none': T.ans.none = !T.ans.none; if (T.ans.none) { T.ans.best = T.ans.worst = null; } render(); break;
    case 'smore': { const p = $('#sm' + d.k); const open = p.classList.toggle('open'); a.textContent = open ? 'Less' : 'More'; break; }
    case 'tunenext': {
      T.bws.record(T.set, Object.assign({}, T.ans, {ms: Date.now() - T.t0}));
      if (T.bws.done()) finishTune(); else { nextSet(); render(); window.scrollTo({top: 0, behavior: 'smooth'}); }
      break;
    }
    case 'tuneundo': { const s = T.bws.undo(); if (s) { T.set = {shown: s.shown, repeat_of: s.repeat_of}; T.ans = {best:s.best, worst:s.worst, none:s.none, why:s.why || ''}; T.t0 = Date.now(); } render(); break; }
    case 'tunefinish': finishTune(); break;
    case 'copyAll': copy(handoffText()); break;
    case 'dlYaml': download('profile.yaml', profileYaml()); break;
  }
});

function updDay() {
  const n = $('#daynum'); if (!n) return;
  n.textContent = S.per_day; $('#stack').innerHTML = stackHtml(); $('#meaning').innerHTML = dayMeaning();
  $('#freshmin').textContent = Math.min(S.fresh_min, S.per_day);
  const r = $('[data-bind=perday]'); if (r && document.activeElement !== r) r.value = S.per_day;
  S.sections.forEach((s, i) => { const b = $(`[data-secn="${i}"]`); if (b) b.textContent = s.per_day; });
}

document.addEventListener('input', e => {
  const el = e.target, b = el.dataset.bind; if (!b) return;
  if (b === 'perday') { allocate(+el.value); S.touched.count = S.touched.sections = true; updDay(); }
  else if (b === 'seclabel') { const s = S.sections[+el.dataset.i]; s.label = el.value.slice(0, 40); S.touched.sections = true; }
  else if (b === 'substack') S.imports.substack_handle = el.value.trim().replace(/^.*substack\.com\/@?/i, '').replace(/^@/, '').replace(/[^A-Za-z0-9_-]/g, '').slice(0, 60);
  else if (b === 'ownurl') S.own.url = el.value;
  else if (b === 'ownpaste') S.own.paste = el.value;
  else if (b === 'budget') { const v = parseFloat(el.value); if (v > 0) S.budget.usd_per_day = Math.min(5, Math.round(v * 100) / 100); }
  else if (b === 'why' && T) T.ans.why = el.value;
  persist();
});
document.addEventListener('change', e => {
  const el = e.target;
  if (el.dataset.bind === 'seclabel') { const s = S.sections[+el.dataset.i]; if (!s.label.trim()) s.label = 'Section'; if (!s._id_fixed) { const nid = slug(s.label); if (!S.sections.some(x => x !== s && x.id === nid)) s.id = nid; } persist(); updDay(); }
  if (el.dataset.file && el.files && el.files[0]) readFile(el.dataset.file, el.files[0]);
});
document.addEventListener('keydown', e => {
  const el = e.target;
  if (el.dataset && el.dataset.chipin) {
    const key = el.dataset.chipin;
    if ((e.key === 'Enter' || (e.key === ',' && key !== 'core' && key !== 'recent')) && el.value.trim()) { e.preventDefault(); addChips(key, el.value); el.value = ''; }
    else if (e.key === 'Enter') e.preventDefault();
    else if (e.key === 'Backspace' && !el.value && chipList(key).length) { chipList(key).pop(); persist(); refreshChips(key); }
    return;
  }
  if (e.key === 'Escape' && $('#sheet').classList.contains('show')) openSheet(false);
});
document.addEventListener('paste', e => {
  const el = e.target; if (!el.dataset || !el.dataset.chipin) return;
  const t = (e.clipboardData || window.clipboardData).getData('text');
  if (/[\n,;]/.test(t)) { e.preventDefault(); addChips(el.dataset.chipin, t); }
});
document.addEventListener('focusout', e => {
  const el = e.target; if (el.dataset && el.dataset.chipin && el.value.trim()) { const v = el.value; el.value = ''; setTimeout(() => addChips(el.dataset.chipin, v), 0); }
});

$('#achip').addEventListener('click', () => openSheet(!$('#sheet').classList.contains('show')));
$('#scrim').addEventListener('click', () => openSheet(false));
$('#sheetX').innerHTML = g('x');
$('#sheetX').addEventListener('click', () => openSheet(false));
$('#theme').addEventListener('click', () => {
  const cur = document.documentElement.dataset.theme || '', nx = THEMES[(THEMES.indexOf(cur) + 1) % THEMES.length];
  if (nx) document.documentElement.dataset.theme = nx; else delete document.documentElement.dataset.theme;
  try { nx ? localStorage.setItem('dr-theme', nx) : localStorage.removeItem('dr-theme'); } catch (e) {}
  renderTheme();
});

/* ---------------------------------------------------------------- utils */
let toastT = null;
function toast(msg) { const t = $('#toast'); t.textContent = msg; t.classList.add('show'); clearTimeout(toastT); toastT = setTimeout(() => t.classList.remove('show'), 2600); }
async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied. Paste it to your agent.'); }
  catch (e) { const ta = document.createElement('textarea'); ta.value = text; document.body.append(ta); ta.select(); try { document.execCommand('copy'); toast('Copied.'); } catch (x) { toast('Select the text and copy it.'); } ta.remove(); }
}
function download(name, text) {
  const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([text], {type:'text/yaml'})); a.download = name; document.body.append(a); a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 500);
}

/* ---------------------------------------------------------------- boot */
function fromHash() {
  const h = location.hash.slice(1); if (!h) return;
  const i = STEPS.findIndex(s => s.id === h);
  if (i >= 0) { S.view = 'step'; S.i = i; if (!S.started) S.started = new Date().toISOString(); }
  else if (h === 'done' || h === 'welcome') S.view = h;
}
const bootHash = location.hash;
fromHash();
if (S.view === 'tune') S.view = 'done';
if (bootHash === '#tune') S.view = 'tune';   // shows "Loading items…" until the server answers
renderTheme(); render();
detect().then(() => {
  fromHash();
  if (bootHash === '#tune') { startTune(); return; }
  render();
});
window.addEventListener('hashchange', () => { fromHash(); if (location.hash === '#tune') startTune(); else render(); });
window.__dr = {S: () => S, profile, profileYaml, status: () => STATUS};
})();
