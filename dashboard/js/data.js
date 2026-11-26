// Data loading per CONTRACT.md. Tries ./data/ (real) first, then ./sample/ (demo).
import { storeKey } from './brand.js';
import { isNum } from './format.js';

const PREF_KEY = storeKey('source'); // 'auto' | 'sample'

export function sourcePref() {
  try { return localStorage.getItem(PREF_KEY) || 'auto'; } catch { return 'auto'; }
}
export function setSourcePref(v) {
  try { localStorage.setItem(PREF_KEY, v); } catch { /* private window */ }
}

async function getJSON(url) {
  const r = await fetch(url, { cache: 'no-cache' });
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

async function loadFrom(base) {
  const [nights, days, meta] = await Promise.all([
    getJSON(`${base}/nights.json`),
    getJSON(`${base}/days.json`).catch(() => []),
    getJSON(`${base}/meta.json`).catch(() => ({})),
  ]);
  if (!Array.isArray(nights)) throw new Error('nights.json: oczekiwano listy');
  return { nights, days: Array.isArray(days) ? days : [], meta: meta || {} };
}

function normalize(raw, source) {
  const nights = raw.nights
    .filter((n) => n && typeof n.date === 'string')
    .map((n) => ({
      ...n,
      hypnogram: Array.isArray(n.hypnogram) ? n.hypnogram : [],
      hrv_series: Array.isArray(n.hrv_series) ? n.hrv_series : [],
      hr_series: Array.isArray(n.hr_series) ? n.hr_series : [],
      stages_min: n.stages_min || {},
    }))
    .sort((a, b) => a.date.localeCompare(b.date));
  const days = raw.days.filter((d) => d && typeof d.date === 'string').sort((a, b) => a.date.localeCompare(b.date));
  const byNight = new Map(nights.map((n) => [n.date, n]));
  const byDay = new Map(days.map((d) => [d.date, d]));
  const allDates = [...new Set([...nights.map((n) => n.date), ...days.map((d) => d.date)])].sort();
  return { nights, days, meta: raw.meta, byNight, byDay, allDates, source };
}

export async function load() {
  const pref = sourcePref();
  let errReal = null;
  if (pref !== 'sample') {
    try {
      const raw = await loadFrom('./data');
      if (raw.nights.length) return normalize(raw, 'real');
      errReal = new Error('Brak nocy w data/nights.json');
    } catch (e) { errReal = e; }
  }
  const raw = await loadFrom('./sample');
  const d = normalize(raw, 'sample');
  d.realError = errReal ? String(errReal.message || errReal) : null;
  return d;
}

// Number of nights with HRV up to and including the given date, for the "calibrating n/3" state.
export function nightsWithHrvUpTo(data, date) {
  return data.nights.filter((n) => n.date <= date && isNum(n.hrv_rmssd_ms)).length;
}

export function awakenings(n) {
  // number of sleep -> wake transitions during the night (excluding the final wake-up)
  const h = n.hypnogram;
  let c = 0;
  for (let i = 1; i < h.length - 1; i++) if (h[i].state === 'awake' && h[i - 1].state !== 'awake') c++;
  return c;
}
