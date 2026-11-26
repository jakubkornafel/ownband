// OwnBand: router + views. No dependencies. UI strings live in js/i18n.js.
import { BRAND, storeKey } from './brand.js';
import * as F from './format.js';
import * as C from './charts.js';
import * as R from './recovery.js';
import { t, getLang, setLang, LANG_NAMES } from './i18n.js';
import * as Coach from './coach.js';
import { load, awakenings, nightsWithHrvUpTo, sourcePref, setSourcePref } from './data.js';

const { esc, isNum, num } = F;
const $ = (s, el = document) => el.querySelector(s);
const view = $('#view');
let DATA = null;
let trendRange = 30;
try { trendRange = Number(localStorage.getItem(storeKey('range'))) || 30; } catch { /* */ }

// ---------- Icons ----------
const I = {
  left: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>',
  right: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>',
  chev: '<svg class="chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>',
  gear: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"/></svg>',
  heart: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12h4l2-5 4 10 2-5h6"/></svg>',
  up: '<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 10V2M2.5 5.5 6 2l3.5 3.5"/></svg>',
  down: '<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 2v8M2.5 6.5 6 10l3.5-3.5"/></svg>',
};

// ---------- Theme ----------
function themePref() { try { return localStorage.getItem(storeKey('theme')) || 'system'; } catch { return 'system'; } }
function applyTheme() {
  const p = themePref();
  const dark = p === 'dark' || (p === 'system' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('meta[name="theme-color"]').setAttribute('content', dark ? '#0A0C10' : '#F4F5F7');
}
matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => { applyTheme(); render(); });
applyTheme();

// ---------- Routing ----------
function parseHash() {
  const h = location.hash.replace(/^#\/?/, '');
  const [path, qs] = h.split('?');
  const q = new URLSearchParams(qs || '');
  return { page: path || 'today', d: q.get('d') };
}
function go(page, d) { location.hash = `#/${page}${d ? `?d=${d}` : ''}`; }
const latestDate = () => (DATA.nights.length ? DATA.nights[DATA.nights.length - 1].date : DATA.allDates[DATA.allDates.length - 1]);
function selDate() {
  const { d } = parseHash();
  return d && /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : latestDate();
}

// ---------- Shared elements ----------
function dayNav(d) {
  const first = DATA.allDates[0], last = latestDate();
  const rel = F.relDay(d);
  return `<div class="daynav">
    <button class="iconbtn" data-day="${F.addDays(d, -1)}" ${d <= first ? 'disabled' : ''} aria-label="${esc(t('day.prev'))}">${I.left}</button>
    <div class="label" aria-live="polite"><small>${esc(rel || F.weekday(d))}</small>${esc(F.dateShort(d))}</div>
    <button class="iconbtn" data-day="${F.addDays(d, 1)}" ${d >= last ? 'disabled' : ''} aria-label="${esc(t('day.next'))}">${I.right}</button>
  </div>`;
}
function syncDot() {
  const ts = DATA.meta.last_sync ? F.ms(DATA.meta.last_sync) : 0;
  const fresh = Date.now() - ts < 12 * 3600e3;
  return `<span class="syncdot ${fresh ? 'fresh' : ''}" title="${esc(t('sync'))}: ${esc(F.dateTime(DATA.meta.last_sync))}"></span>`;
}
function topbar({ left = '', center = '', right = '' }) {
  return `<header class="topbar"><div class="side">${left}</div>${center}<div class="side end">${right}</div></header>
    ${DATA.source === 'sample' ? `<div class="samplebar"><span class="pill warn">${esc(t('sample'))}</span></div>` : ''}`;
}
const back = (to = 'today', d) => `<a class="iconbtn" href="#/${to}${d ? `?d=${d}` : ''}" aria-label="${esc(t('back'))}">${I.left}</a>`;
const title = (k) => `<div class="title">${esc(t(k))}</div>`;

function delta(v, base, { higherBetter = true, pct = false, vs = t('vs') } = {}) {
  if (!isNum(v) || !isNum(base)) return `<div class="delta flat">${t('nonorm')}</div>`;
  const diff = pct ? (v / base - 1) * 100 : v - base;
  const r = Math.round(diff);
  if (r === 0) return `<div class="delta flat">${t('innorm')}</div>`;
  const good = higherBetter ? r > 0 : r < 0;
  return `<div class="delta ${good ? 'good' : 'bad'}">${r > 0 ? I.up : I.down}<span class="num">${r > 0 ? '+' : '−'}${Math.abs(r)}${pct ? '%' : ''}</span><span class="muted" style="font-weight:500">&nbsp;${vs}${pct ? '' : ' ' + Math.round(base)}</span></div>`;
}

function recState(n) {
  if (!n) return { kind: 'empty' };
  if (isNum(n.recovery_pct)) return { kind: 'ok', lvl: R.level(n.recovery_pct), prov: R.isProvisional(n) };
  if (!isNum(n.hrv_rmssd_baseline_ms) || !isNum(n.rhr_baseline_bpm)) {
    return { kind: 'calib', count: Math.min(nightsWithHrvUpTo(DATA, n.date), R.MIN_BASELINE_NIGHTS) };
  }
  return { kind: 'nodata' };
}

const qualityBadge = (n) => (n && n.data_quality && n.data_quality !== 'good'
  ? `<span class="badge">${t(n.data_quality === 'partial' ? 'q.partial' : 'q.poor')}</span>` : '');

function emptyState(ttl, text, action = '') {
  return `<div class="card empty"><div class="ring-ghost">${C.ring(null, 'none', { size: 120, stroke: 10, calibrating: true })}</div>
    <h2>${esc(ttl)}</h2><p>${esc(text)}</p>${action}</div>`;
}

// card inner width (px); half = card in the 2-column desktop grid
function W(half = false) {
  const cs = getComputedStyle(view);
  const content = view.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
  const col = half && innerWidth >= 900 ? (content - 16) / 2 : content;
  return Math.max(240, Math.round(col - 32));
}

// sleep stages
const STAGES = ['deep', 'rem', 'light'];
const hasStages = (n) => n.hypnogram.some((x) => STAGES.includes(x.state)) || STAGES.some((k) => isNum(n.stages_min?.[k]));
function stageMinutes(n) {
  const out = {};
  STAGES.forEach((k) => { if (isNum(n.stages_min?.[k])) out[k] = n.stages_min[k]; });
  if (Object.keys(out).length) return out;
  const h = n.hypnogram;
  for (let i = 0; i < h.length; i++) {
    if (!STAGES.includes(h[i].state)) continue;
    const b = i + 1 < h.length ? h[i + 1].t : n.sleep_end;
    out[h[i].state] = (out[h[i].state] || 0) + (F.ms(b) - F.ms(h[i].t)) / 60e3;
  }
  return out;
}
const estimateTag = (n) => (n.stages_method === 'estimate' && hasStages(n) ? `<span class="pill" title="${esc(t('estimate.note'))}">${esc(t('estimate'))}</span>` : '');

// ---------- Today ----------
function viewToday() {
  const d = selDate();
  const n = DATA.byNight.get(d);
  const day = DATA.byDay.get(d);
  const head = topbar({ left: syncDot(), center: dayNav(d), right: `<a class="iconbtn" href="#/settings" aria-label="${esc(t('settings'))}">${I.gear}</a>` });
  if (!n && !day) return head + emptyState(t('empty.day'), t('empty.day.text'));

  const st = recState(n);
  let ring, sentence;
  if (st.kind === 'ok') {
    ring = `<div class="ring-center"><div class="big num lvl-${st.lvl.key}">${n.recovery_pct}<sup>%</sup></div><div class="lab lvl-${st.lvl.key}">${esc(st.lvl.label)}</div><div class="cap">${esc(st.prov ? t('prov.cap') : t('recovery'))}</div></div>`;
    sentence = (R.sentence(n) || '') + (st.prov ? ` <span class="muted">${esc(t('prov.nights', { n: n.baseline_nights ?? 0 }))}</span>` : '');
  } else if (st.kind === 'calib') {
    ring = `<div class="ring-center"><div class="big num lvl-none" style="font-size:40px">${st.count}/${R.MIN_BASELINE_NIGHTS}</div><div class="lab lvl-none">${esc(t('calib'))}</div></div>`;
    sentence = esc(t('calib.sentence', { n: R.MIN_BASELINE_NIGHTS }));
  } else {
    ring = `<div class="ring-center"><div class="big lvl-none" style="font-size:40px">—</div><div class="lab lvl-none">${esc(t(n ? 'lvl.none' : 'nonight'))}</div></div>`;
    sentence = n ? `${esc(t('noscore.night'))} ${qualityBadge(n)}` : esc(t('nonight.text'));
  }
  const pct = st.kind === 'ok' ? n.recovery_pct : st.kind === 'calib' ? (st.count / R.MIN_BASELINE_NIGHTS) * 100 : 0;
  const lvlKey = st.kind === 'ok' ? st.lvl.key : 'none';
  const ringLabel = st.kind === 'ok' ? t('ring.aria', { v: n.recovery_pct, l: st.lvl.label }) : t('ring.na');

  const idx = DATA.nights.findIndex((x) => x.date === d);
  const last7 = idx >= 0 ? DATA.nights.slice(Math.max(0, idx - 6), idx + 1) : [];
  const hero = `<a class="card hero-card" href="#/recovery?d=${d}" aria-label="${esc(ringLabel)}">
    <div class="hero"><div class="ring-wrap">${C.ring(pct, lvlKey, { calibrating: st.kind === 'calib' || st.prov })}${ring}</div>
    <p class="sentence">${sentence}</p></div></a>`;

  const tile = (name, v, unit, base, opts, key, color) => `<a class="card tile" href="#/recovery?d=${d}">
    <div class="overline">${esc(name)}</div>
    <div class="val" style="margin-top:8px"><span class="n num">${isNum(v) ? num(v, 0) : '—'}</span><span class="u">${unit}</span></div>
    ${delta(v, base, opts)}
    <div class="spark">${C.sparkline(last7.map((x) => x[key]), { w: 140, h: 26, color, band: isNum(base) ? [base * 0.95, base * 1.05] : null })}</div></a>`;
  const b = R.bases(n);
  const vs = b.provisional ? t('vs.typical') : t('vs');
  const tiles = `<div class="grid2">
    ${tile(t('hrv'), n?.hrv_rmssd_ms, 'ms', b.hrv, { pct: true, higherBetter: true, vs }, 'hrv_rmssd_ms', 'var(--sleep)')}
    ${tile(t('rhr.short'), n?.rhr_bpm, t('bpm'), b.rhr, { higherBetter: false, vs }, 'rhr_bpm', 'var(--signal)')}
  </div>`;

  const sleep = n ? `<a class="card sleepcard" href="#/sleep?d=${d}">
    <div class="card-h"><span class="overline">${esc(t('sleep'))}</span>${qualityBadge(n) || I.chev}</div>
    <div class="row"><div class="val">${F.durHTML(n.asleep_min)}</div>
      <div class="facts"><div><b class="num">${isNum(n.efficiency_pct) ? Math.round(n.efficiency_pct) + '%' : '—'}</b>${esc(t('efficiency'))}</div><div><b class="num">${awakenings(n)}</b>${esc(t('awakenings'))}</div></div></div>
    <div class="minihyp">${C.miniHyp(n, 320)}<div class="ax"><span>${F.time(n.sleep_start)}</span><span>${F.time(n.sleep_end)}</span></div></div></a>`
    : `<div class="card"><div class="overline">${esc(t('sleep'))}</div><p class="muted" style="margin:8px 0 0">${esc(t('nosleep'))}</p></div>`;

  const hr = day && isNum(day.hr_avg_bpm) ? `<a class="card hrrow" href="#/heart?d=${d}">
    <span class="ico">${I.heart}</span>
    <span class="mid"><span class="t">${esc(t('hr.day'))}</span><span class="s num" style="display:block">${t('avg')} ${day.hr_avg_bpm} · ${day.hr_min_bpm}–${day.hr_max_bpm} ${t('bpm')}</span></span>
    <span class="sp">${C.daySpark(day)}</span>${I.chev}</a>`
    : `<div class="card hrrow"><span class="ico">${I.heart}</span><span class="mid"><span class="t">${esc(t('hr.day'))}</span><span class="s">${esc(t('hr.nodata'))}</span></span></div>`;

  return `${head}<div class="today-grid"><div class="today-col">${hero}${tiles}</div><div class="today-col">${sleep}${hr}</div></div>`;
}

// ---------- Sleep ----------
function viewSleep() {
  const d = selDate();
  const n = DATA.byNight.get(d);
  const head = topbar({ center: dayNav(d) });
  if (!n) return head + emptyState(t('nonight'), t('empty.sleep.text'));
  const w = W();
  const stg = hasStages(n);
  const sm = stg ? stageMinutes(n) : {};
  const stageRow = stg
    ? `<div class="legend">${[['deep', 1], ['rem', 0.75], ['light', 0.5]].map(([k, o]) =>
      `<span><i style="background:var(--sleep);opacity:${o}"></i>${esc(t('st.' + k))} <b class="num">${F.durText(sm[k])}</b></span>`).join('')}
      <span><i style="background:var(--rec-mid)"></i>${esc(t('st.awake'))}</span></div>
      ${n.stages_method === 'estimate' ? `<p class="sub" style="margin-top:8px">${esc(t('estimate.note'))}</p>` : ''}`
    : `<div class="legend"><span><i style="background:var(--sleep)"></i>${esc(t('st.asleep'))}</span><span><i style="background:var(--rec-mid)"></i>${esc(t('st.awake'))}</span><span>${esc(t('stages.soon'))}</span></div>`;
  const hrvs = n.hrv_series.map((x) => x.rmssd_ms).filter(isNum);
  return `${head}
  <div class="wide-grid">
  <div class="card full">
    <div class="card-h"><span class="overline">${esc(t('night'))} ${esc(F.dateShort(F.addDays(d, -1)))} → ${esc(F.dateShort(d))}</span>${qualityBadge(n)}</div>
    <div class="val xl">${F.durHTML(n.asleep_min)}</div>
    <div class="sub num">${F.time(n.sleep_start)} – ${F.time(n.sleep_end)} · ${esc(t('inbed'))} ${F.durText(n.time_in_bed_min)}${isNum(n.resp_rate_bpm) ? ` · ${esc(t('resp'))} ${num(n.resp_rate_bpm, 1)}${t('perMin')}` : ''}</div>
    <div class="kpis" style="margin-top:14px">
      <div><div class="k">${esc(t('efficiency.cap'))}</div><div class="v num">${num(n.efficiency_pct, 0)}<small>%</small></div></div>
      <div><div class="k">${esc(t('awakenings.cap'))}</div><div class="v num">${awakenings(n)}<small>· ${F.durText(n.awake_min)}</small></div></div>
      <div><div class="k">${esc(t('hrv.night'))}</div><div class="v num">${num(n.hrv_rmssd_ms, 0)}<small>ms</small></div></div>
      <div><div class="k">${esc(t('rhr.short'))}</div><div class="v num">${num(n.rhr_bpm, 0)}<small>${t('bpm')}</small></div></div>
    </div>
  </div>
  <div class="card full">
    <div class="card-h"><span class="overline">${esc(t('hypnogram'))}</span>${estimateTag(n)}</div>
    ${n.hypnogram.length ? C.hypnogram(n, w) : `<p class="muted">${esc(t('nohyp'))}</p>`}
    ${stageRow}
  </div>
  <div class="card full">
    <div class="card-h"><span class="overline">${esc(t('night.hrhrv'))}</span></div>
    <div class="readout"><span>${esc(t('scrub'))}</span><span>${hrvs.length ? `${t('hrv')} ${Math.round(Math.min(...hrvs))}–${Math.round(Math.max(...hrvs))} ms` : ''}</span></div>
    ${C.nightLines(n, w)}
    <div class="legend"><span><i style="background:var(--signal)"></i>${esc(t('hr.bpm'))}</span><span><i style="background:var(--sleep)"></i>${esc(t('hrv.rmssd'))}</span><span>${esc(t('dashed.avg'))}</span></div>
  </div>
  </div>`;
}

// ---------- Recovery ----------
function provNote(n) {
  const ref = n.reference || {};
  const h = ref.hrv_rmssd_ms, r = ref.rhr_bpm;
  const rng = (a, u) => (Array.isArray(a) ? `${num(a[0])}–${num(a[2])} ${u}` : '—');
  return `<p class="sub" style="margin-top:10px;line-height:1.45">${esc(t('prov.basis', { n: n.baseline_nights ?? 0 }))}</p>
    <div class="kpis" style="margin-top:10px">
      <div><div class="k">${esc(t('hrv'))} · ${esc(t('ref.label', { band: ref.age_band || 'adult' }))}</div><div class="v num" style="font-size:17px">${rng(h, 'ms')}</div></div>
      <div><div class="k">${esc(t('rhr.short'))} · ${esc(t('ref.label', { band: ref.age_band || 'adult' }))}</div><div class="v num" style="font-size:17px">${rng(r, t('bpm'))}</div></div>
    </div>`;
}
function viewRecovery() {
  const d = selDate();
  const n = DATA.byNight.get(d);
  const head = topbar({ left: back('today', d), center: title('title.recovery') });
  if (!n) return head + emptyState(t('nonight'), t('empty.rec.text'));
  const st = recState(n);
  const comps = R.components(n);
  const prev = R.preview(n);
  const lvl = R.level(n.recovery_pct);
  const top = st.kind === 'ok'
    ? `<div class="val xl"><span class="n num lvl-${lvl.key}" style="font-size:56px">${n.recovery_pct}</span><span class="u">%</span>${st.prov ? `<span class="pill" style="margin-left:10px;align-self:center">${esc(t('prov.badge'))}</span>` : ''}</div><div class="overline lvl-${lvl.key}" style="margin-top:6px">${esc(lvl.label)}</div>${st.prov ? provNote(n) : ''}`
    : st.kind === 'calib'
      ? `<div class="val xl"><span class="n num lvl-none">${st.count}/${R.MIN_BASELINE_NIGHTS}</span></div><div class="sub">${esc(t('calib.sub', { n: R.MIN_BASELINE_NIGHTS }))}</div>`
      : `<div class="val xl"><span class="n lvl-none">—</span></div><div class="sub">${esc(t('noscore'))} ${qualityBadge(n)}</div>`;
  const colorFor = (p) => (p >= 0 ? 'var(--rec-high)' : 'var(--rec-low)');
  const rows = comps.map((c) => {
    const half = 50 * Math.abs(c.pts) / 35; // +/-35 pts (full HRV term) = half the bar
    const left = c.pts >= 0 ? 50 : 50 - half;
    const nm = st.prov ? t('ref.blend') : t('norm');
    const detail = c.key === 'hrv' ? `${num(n.hrv_rmssd_ms, 1)} ms · ${nm} ${num(c.base, 1)} ms`
      : c.key === 'rhr' ? `${num(n.rhr_bpm)} ${t('bpm')} · ${nm} ${num(c.base)} ${t('bpm')}`
        : `${F.durText(n.asleep_min)} · ${t('efficiency')} ${num(n.efficiency_pct)}%`;
    if (c.info) return `<div class="eqrow"><div class="nm">${esc(c.name)}<small class="num">${c.ok ? esc(detail) : '—'}</small></div><div class="pts num" style="color:var(--muted);font-size:13px;font-weight:600">${esc(t('sleep.info'))}</div></div>`;
    return `<div class="eqrow"><div class="nm">${esc(c.name)}<small class="num">${c.ok ? esc(detail) : esc(t('comp.na'))}</small></div>
      <div class="pts num" style="color:${c.ok ? colorFor(c.pts) : 'var(--muted)'}">${c.ok ? (Math.round(c.pts) === 0 ? '0' : `${c.pts > 0 ? '+' : '−'}${Math.abs(Math.round(c.pts))}`) : '—'}</div>
      <div class="bar" role="img" aria-label="${esc(t('pts.aria', { n: c.name, p: Math.round(c.pts) }))}"><span class="mid"></span>${c.ok ? `<span class="fill" style="left:${left}%;width:${Math.max(half, 0.8)}%;background:${colorFor(c.pts)}"></span>` : ''}</div></div>`;
  }).join('');
  const mismatch = isNum(n.recovery_pct) && isNum(prev) && Math.abs(prev - n.recovery_pct) > 3;
  const idx = DATA.nights.findIndex((x) => x.date === d);
  const win = DATA.nights.slice(Math.max(0, idx - 29), idx + 1);
  const items = win.map((x) => ({ v: x.hrv_rmssd_ms, tick: F.dateShort(x.date), label: `<span>${esc(F.dayShort(x.date))}</span><span>${t('hrv')} <b>${num(x.hrv_rmssd_ms, 0)}</b> ms</span>` }));
  const hrvChart = C.lineBand(items, { W: W(true), H: 150, color: 'var(--sleep)' });
  return `${head}
  <div class="wide-grid">
  <div class="card">
    ${top}
    <div class="section-title" style="margin:20px 0 12px;font-size:17px">${esc(t('howcalc'))}</div>
    <div class="eq">
      <div class="eqrow"><div class="nm">${esc(t('start'))}<small>${esc(t('start.sub'))}</small></div><div class="pts num">${R.START}</div></div>
      ${rows}
      <div class="eqsum"><span>${esc(t('result'))}</span><span class="r num ${isNum(prev) ? 'lvl-' + R.level(prev).key : 'lvl-none'}">${isNum(prev) ? prev + '%' : '—'}</span></div>
    </div>
    ${mismatch ? `<p class="sub" style="margin-top:10px">${esc(t('mismatch', { a: n.recovery_pct, b: prev }))}</p>` : ''}
  </div>
  <div class="card">
    <div class="card-h"><span class="overline">${esc(t('hrv30'))}</span></div>
    <div class="readout"><span>${esc(t('scrub.short'))}</span><span></span></div>
    ${hrvChart || `<p class="muted">${esc(t('fewnights'))}</p>`}
    <div class="legend"><span><i style="background:var(--sleep);opacity:.25"></i>${esc(t('norm.legend'))}</span></div>
  </div>
  <div class="card full">
    <div class="overline" style="margin-bottom:10px">${esc(t('formula'))}</div>
    <div class="formula">${esc(t('recovery'))} = ${R.START}
+ ${esc(t('hrv'))}: ${esc(comps[0].rule)}
+ ${esc(t('rhr.short'))}: ${esc(comps[1].rule)}
+ ${esc(t('sleep'))}: ${esc(comps[2].rule)}
→ ${esc(t('clipped'))}</div>
    <div class="thresholds">
      <div><i style="background:var(--rec-low)"></i>0–33 ${esc(t('lvl.low'))}</div>
      <div><i style="background:var(--rec-mid)"></i>34–66 ${esc(t('lvl.mid'))}</div>
      <div><i style="background:var(--rec-high)"></i>67–100 ${esc(t('lvl.high'))}</div>
    </div>
    <div class="prose" style="margin-top:12px"><p>${t('method.prose')}</p></div>
  </div>
  </div>`;
}

// ---------- Daytime heart rate ----------
function sleepSpansFor(d) {
  const spans = [];
  const a = DATA.byNight.get(d);
  if (a) spans.push([a.sleep_start.slice(0, 10) < d ? 0 : F.hourOf(a.sleep_start), F.hourOf(a.sleep_end)]);
  const b = DATA.byNight.get(F.addDays(d, 1));
  if (b && b.sleep_start.slice(0, 10) === d) spans.push([F.hourOf(b.sleep_start), 24]);
  return spans;
}
function viewHeart() {
  const d = selDate();
  const day = DATA.byDay.get(d);
  const n = DATA.byNight.get(d);
  const head = topbar({ left: back('today', d), center: dayNav(d) });
  if (!day || !day.hr_hourly?.length) return head + emptyState(t('empty.hr'), t('empty.hr.text'));
  const chart = C.dayHR(day, { W: W(), sleepSpans: sleepSpansFor(d), rhr: n?.rhr_bpm });
  const wear = isNum(day.wear_min) ? F.durText(day.wear_min) : '—';
  const B = t('bpm');
  return `${head}
  <div class="card">
    <div class="card-h"><span class="overline">${esc(t('hr24'))}</span><span class="sub" style="margin:0">${esc(t('wear'))} ${wear}</span></div>
    <div class="readout"><span>${esc(t('scrub.short'))}</span><span></span></div>
    ${chart}
    <div class="legend"><span><i style="background:var(--signal)"></i>${esc(t('hr.avgh'))}</span><span><i style="background:var(--signal);opacity:.3"></i>${esc(t('hr.range'))}</span><span><i style="background:var(--sleep);opacity:.3"></i>${esc(t('st.asleep'))}</span></div>
  </div>
  <div class="kpis" style="margin-top:12px">
    <div><div class="k">${esc(t('k.avg'))}</div><div class="v num">${num(day.hr_avg_bpm)}<small>${B}</small></div></div>
    <div><div class="k">${esc(t('k.rest'))}</div><div class="v num">${num(n?.rhr_bpm)}<small>${B}</small></div></div>
    <div><div class="k">${esc(t('k.min'))}</div><div class="v num">${num(day.hr_min_bpm)}<small>${B}</small></div></div>
    <div><div class="k">${esc(t('k.max'))}</div><div class="v num">${num(day.hr_max_bpm)}<small>${B}</small></div></div>
  </div>`;
}

// ---------- Trends ----------
function viewTrends() {
  const last = latestDate();
  const dates = Array.from({ length: trendRange }, (_, i) => F.addDays(last, i - trendRange + 1));
  const ns = dates.map((d) => DATA.byNight.get(d) || { date: d });
  const w = W(true);
  const tick = (d) => (trendRange <= 7 ? F.weekday(d) : F.dateShort(d));
  const lab = (d, s) => `<span>${esc(F.dayShort(d))}</span><span>${s}</span>`;
  const avg = (k) => F.mean(ns.map((x) => x[k]));
  const B = t('bpm');
  const recItems = ns.map((x) => ({
    v: x.recovery_pct, tick: tick(x.date),
    color: isNum(x.recovery_pct) ? `var(--rec-${R.level(x.recovery_pct).key})` : null,
    label: lab(x.date, isNum(x.recovery_pct) ? `<b>${x.recovery_pct}%</b> ${esc(R.level(x.recovery_pct).label.toLowerCase())}` : esc(t('nonscore'))),
  }));
  const counts = { high: 0, mid: 0, low: 0 };
  ns.forEach((x) => { if (isNum(x.recovery_pct)) counts[R.level(x.recovery_pct).key]++; });
  const hrvItems = ns.map((x) => ({ v: x.hrv_rmssd_ms, tick: tick(x.date), label: lab(x.date, `${t('hrv')} <b>${num(x.hrv_rmssd_ms)}</b> ms`) }));
  const rhrItems = ns.map((x) => ({ v: x.rhr_bpm, tick: tick(x.date), label: lab(x.date, `${esc(t('rhr.short'))} <b>${num(x.rhr_bpm)}</b> ${B}`) }));
  const slItems = ns.map((x) => ({ v: isNum(x.asleep_min) ? x.asleep_min / 60 : null, tick: tick(x.date), label: lab(x.date, `<b>${F.durText(x.asleep_min)}</b> · ${num(x.efficiency_pct)}%`) }));
  const nCount = ns.filter((x) => isNum(x.asleep_min)).length;
  const head = (ttl, value, unit, extra = '') => `<div class="card-h" style="align-items:flex-end"><div><div class="overline">${esc(ttl)}</div>
    <div class="val" style="margin-top:6px"><span class="n num" style="font-size:26px">${value}</span><span class="u">${unit}</span></div></div>${extra}</div>`;
  const ro = `<div class="readout"><span class="muted">${esc(t('avg.of', { n: trendRange }))}</span><span></span></div>`;
  const avgRec = avg('recovery_pct');
  const au = t('avg.unit');
  return `${topbar({ center: title('title.trends') })}
  <div class="seg" role="group" aria-label="${esc(t('range'))}">${[7, 30, 90].map((r) => `<button data-range="${r}" aria-pressed="${trendRange === r}">${esc(t('days', { n: r }))}</button>`).join('')}</div>
  <div class="wide-grid" style="margin-top:12px">
  <div class="card">
    ${head(t('recovery.cap'), isNum(avgRec) ? Math.round(avgRec) : '—', `% ${au}`, `<div class="legend" style="margin:0;justify-content:flex-end"><span><i style="background:var(--rec-high)"></i>${counts.high}</span><span><i style="background:var(--rec-mid)"></i>${counts.mid}</span><span><i style="background:var(--rec-low)"></i>${counts.low}</span></div>`)}
    ${ro}
    ${C.bars(recItems, { W: w, H: 150, max: 100, fmt: (v) => v })}
  </div>
  <div class="card">
    ${head(t('hrv'), num(avg('hrv_rmssd_ms')), `ms ${au}`)}
    ${ro}
    ${C.lineBand(hrvItems, { W: w, color: 'var(--sleep)' }) || `<p class="muted">${esc(t('nodata'))}</p>`}
    <div class="legend"><span><i style="background:var(--sleep);opacity:.25"></i>${esc(t('norm.legend'))}</span></div>
  </div>
  <div class="card">
    ${head(t('rhr'), num(avg('rhr_bpm')), `${B} ${au}`)}
    ${ro}
    ${C.lineBand(rhrItems, { W: w, color: 'var(--signal)' }) || `<p class="muted">${esc(t('nodata'))}</p>`}
    <div class="legend"><span><i style="background:var(--signal);opacity:.25"></i>${esc(t('norm.legend'))}</span><span>${esc(t('lower.better'))}</span></div>
  </div>
  <div class="card">
    ${head(t('sleep'), F.durText(avg('asleep_min')), au, `<div class="sub num" style="text-align:right">${esc(t('efficiency'))}<br><b style="color:var(--text);font-size:15px">${num(avg('efficiency_pct'))}%</b></div>`)}
    ${ro}
    ${C.bars(slItems, { W: w, H: 150, color: 'var(--sleep)', ref: 7.5, refLabel: t('target'), fmt: (v) => v, unitAxis: t('h') })}
    <div class="legend"><span>${esc(t('nights.rec', { n: nCount }))}</span></div>
  </div>
  </div>`;
}

// ---------- Settings ----------
function viewSettings() {
  const th = themePref();
  const src = sourcePref();
  const m = DATA.meta || {};
  const seg = (attr, cur, opts, label) => `<div class="seg" role="group" aria-label="${esc(label)}">${opts.map(([k, l]) => `<button ${attr}="${k}" aria-pressed="${cur === k}">${esc(l)}</button>`).join('')}</div>`;
  return `${topbar({ left: back('today'), center: title('title.settings') })}
  <div class="section-title" style="margin-top:8px">${esc(t('language'))}</div>
  ${seg('data-lang-set', getLang(), Object.entries(LANG_NAMES), t('language'))}
  <div class="section-title">${esc(t('appearance'))}</div>
  ${seg('data-theme-set', th, [['system', t('th.system')], ['dark', t('th.dark')], ['light', t('th.light')]], t('theme'))}
  <div class="section-title">${esc(t('data'))}</div>
  ${seg('data-source-set', src, [['auto', t('src.auto')], ['sample', t('src.sample')]], t('source'))}
  <div class="list" style="margin-top:12px">
    <div class="it"><span class="k">${esc(t('src.current'))}</span><span class="v">${esc(t(DATA.source === 'real' ? 'src.real' : 'src.samplepath'))}</span></div>
    ${DATA.realError && src !== 'sample' ? `<div class="it"><span class="k">${esc(t('src.realdata'))}</span><span class="v">${esc(t('unavailable'))}</span></div>` : ''}
    <div class="it"><span class="k">${esc(t('lastsync'))}</span><span class="v num">${esc(F.dateTime(m.last_sync))}</span></div>
    <div class="it"><span class="k">${esc(t('device'))}</span><span class="v">${esc(m.device || '—')}</span></div>
    <div class="it"><span class="k">${esc(t('battery'))}</span><span class="v">${isNum(m.battery_pct) ? m.battery_pct + '%' : '—'}</span></div>
    <div class="it"><span class="k">${esc(t('nights.count'))}</span><span class="v num">${DATA.nights.length}</span></div>
    <div class="it"><span class="k">${esc(t('span'))}</span><span class="v num">${DATA.allDates.length ? `${esc(F.dateShort(DATA.allDates[0]))} – ${esc(F.dateShort(latestDate()))}` : '—'}</span></div>
  </div>
  <div class="section-title">${esc(t('about'))}</div>
  <div class="list">
    <div class="it"><span class="k">${BRAND.name}</span><span class="v">${esc(t('about.v'))}</span></div>
    <a class="it" href="#/recovery"><span class="k">${esc(t('howrec'))}</span>${I.chev}</a>
  </div>`;
}

// ---------- Render + interactions ----------
const TABS = { today: 'today', recovery: 'today', heart: 'today', settings: 'today', sleep: 'sleep', trends: 'trends', coach: 'coach' };
function setChrome(page) {
  const d = parseHash().d;
  document.querySelectorAll('.tab').forEach((a) => {
    const tb = a.dataset.tab;
    if (TABS[page] === tb) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    a.href = `#/${tb}${d && !['trends', 'coach'].includes(tb) ? `?d=${d}` : ''}`;
    a.querySelector('span').textContent = t(`tab.${tb}`);
  });
  $('.tabbar nav').setAttribute('aria-label', t('nav.main'));
  $('meta[name="description"]').setAttribute('content', t('app.desc'));
  const ttl = { sleep: 'tab.sleep', recovery: 'title.recovery', heart: 'title.heart', trends: 'title.trends', settings: 'title.settings', coach: 'coach.title' }[page];
  document.title = ttl ? `${t(ttl)} · ${BRAND.name}` : BRAND.name;
}

function render() {
  if (!DATA) return;
  C.scrub.clear();
  const { page } = parseHash();
  const fn = { today: viewToday, sleep: viewSleep, recovery: viewRecovery, heart: viewHeart, trends: viewTrends, settings: viewSettings, coach: () => Coach.view(topbar) }[page] || viewToday;
  view.innerHTML = `<div class="view">${fn()}</div>`;
  setChrome(page);
  requestAnimationFrame(() => {
    view.querySelectorAll('.ring-arc').forEach((el) => { el.style.strokeDashoffset = el.dataset.target; });
  });
  bindScrub();
  document.body.classList.toggle('on-coach', page === 'coach');
  if (page === 'coach') {
    Coach.bind(view, render);
    if (!Coach.hasStatus()) Coach.fetchStatus().then(() => { if (parseHash().page === 'coach') render(); });
  }
}

function bindScrub() {
  view.querySelectorAll('svg[data-scrub]').forEach((svg) => {
    const data = C.scrub.get(svg.dataset.scrub);
    if (!data || !data.xs.length) return;
    const ro = svg.closest('.card')?.querySelector('.readout');
    const roDefault = ro ? ro.innerHTML : '';
    const cur = svg.querySelector('.cursor');
    const line = cur.querySelector('line');
    const move = (e) => {
      const r = svg.getBoundingClientRect();
      const x = ((e.clientX - r.left) / r.width) * svg.viewBox.baseVal.width;
      let best = 0;
      data.xs.forEach((v, i) => { if (Math.abs(v - x) < Math.abs(data.xs[best] - x)) best = i; });
      cur.style.display = '';
      line.setAttribute('x1', data.xs[best]); line.setAttribute('x2', data.xs[best]);
      if (ro) ro.innerHTML = data.labels[best];
    };
    const leave = () => { cur.style.display = 'none'; if (ro) ro.innerHTML = roDefault; };
    svg.addEventListener('pointermove', move);
    svg.addEventListener('pointerdown', move);
    svg.addEventListener('pointerleave', leave);
    svg.addEventListener('pointercancel', leave);
  });
}

document.addEventListener('click', (e) => {
  const b = e.target.closest('[data-day],[data-range],[data-theme-set],[data-source-set],[data-lang-set],[data-retry]');
  if (!b) return;
  if (b.dataset.day) { go(parseHash().page, b.dataset.day); return; }
  if (b.dataset.range) { trendRange = Number(b.dataset.range); try { localStorage.setItem(storeKey('range'), trendRange); } catch { /* */ } render(); return; }
  if (b.dataset.themeSet) { try { localStorage.setItem(storeKey('theme'), b.dataset.themeSet); } catch { /* */ } applyTheme(); render(); return; }
  if (b.dataset.langSet) { setLang(b.dataset.langSet); render(); return; }
  if (b.dataset.sourceSet) { setSourcePref(b.dataset.sourceSet); boot(); return; }
  if (b.dataset.retry !== undefined) boot();
});

// swipe between days
let sx = null, sy = null;
view.addEventListener('touchstart', (e) => {
  if (e.target.closest('svg[data-scrub]')) { sx = null; return; }
  sx = e.touches[0].clientX; sy = e.touches[0].clientY;
}, { passive: true });
view.addEventListener('touchend', (e) => {
  if (sx === null) return;
  const dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
  sx = null;
  const { page } = parseHash();
  if (!['today', 'sleep', 'heart', 'recovery'].includes(page) || Math.abs(dx) < 60 || Math.abs(dy) > Math.abs(dx) * 0.6) return;
  const nd = F.addDays(selDate(), dx < 0 ? 1 : -1);
  if (nd < DATA.allDates[0] || nd > latestDate()) return;
  go(page, nd);
});

document.addEventListener('keydown', (e) => {
  if (!DATA || e.target.closest('input,textarea')) return;
  const { page } = parseHash();
  if (!['today', 'sleep', 'heart', 'recovery'].includes(page)) return;
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
  const nd = F.addDays(selDate(), e.key === 'ArrowRight' ? 1 : -1);
  if (nd >= DATA.allDates[0] && nd <= latestDate()) go(page, nd);
});

let rt;
addEventListener('resize', () => { if (parseHash().page === 'coach') return; clearTimeout(rt); rt = setTimeout(render, 150); });
addEventListener('hashchange', () => { render(); window.scrollTo(0, 0); });

function skeleton() {
  view.innerHTML = `<div class="view" aria-busy="true"><div class="topbar"></div>
    <div class="card"><div style="display:grid;place-items:center;padding:8px 0"><div class="skel" style="width:172px;height:172px;border-radius:50%"></div><div class="skel" style="width:260px;height:16px;margin-top:16px"></div></div></div>
    <div class="grid2"><div class="skel" style="height:104px;border-radius:20px"></div><div class="skel" style="height:104px;border-radius:20px"></div></div>
    <div class="skel" style="height:130px;border-radius:20px;margin-top:10px"></div></div>`;
}

async function boot() {
  skeleton();
  try {
    DATA = await load();
    render();
  } catch (e) {
    view.innerHTML = `<div class="view"><div class="topbar"></div><div class="card empty"><h2>${esc(t('load.fail'))}</h2>
      <p>${esc(e.message || e)}</p><button class="btn" data-retry>${esc(t('retry'))}</button></div></div>`;
  }
}
boot();

if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.register('./sw.js').catch(() => {});
}
