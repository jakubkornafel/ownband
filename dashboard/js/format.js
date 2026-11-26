// Formatting: dates/numbers via Intl in the selected language locale (pl-PL / en-GB / es-ES),
// the browser's time zone, 24 h clock.
import { locale, t } from './i18n.js';

export const TZ = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';

const cache = new Map();
function fmt(name, opts) {
  const k = `${locale()}|${name}`;
  if (!cache.has(k)) cache.set(k, new Intl.DateTimeFormat(locale(), opts));
  return cache.get(k);
}
const O = {
  time: { hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: TZ },
  wday: { weekday: 'short', timeZone: 'UTC' },
  day: { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' },
  short: { day: 'numeric', month: 'short', timeZone: 'UTC' },
  dt: { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: TZ },
};

export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
export const dateObj = (iso) => new Date(iso + 'T00:00:00Z'); // calendar date "YYYY-MM-DD"
const strip = (s) => s.replace(/\.(?=\s|$)/g, '').replace(/,$/, '');
export const time = (iso) => (iso ? fmt('time', O.time).format(new Date(iso)) : '—');
export const hourOf = (iso) => { const p = fmt('time', O.time).formatToParts(new Date(iso)); return Number(p.find((x) => x.type === 'hour').value) + Number(p.find((x) => x.type === 'minute').value) / 60; };
export const weekday = (d) => strip(fmt('wday', O.wday).format(dateObj(d)));
export const dayShort = (d) => strip(fmt('day', O.day).format(dateObj(d)));
export const dateShort = (d) => strip(fmt('short', O.short).format(dateObj(d)));
export const dateTime = (iso) => (iso ? fmt('dt', O.dt).format(new Date(iso)) : '—');
export const addDays = (d, n) => { const x = dateObj(d); x.setUTCDate(x.getUTCDate() + n); return x.toISOString().slice(0, 10); };
export const ms = (iso) => new Date(iso).getTime();
export const hh = (h) => `${String(h).padStart(2, '0')}:00`;

export function todayISO() {
  return new Intl.DateTimeFormat('en-CA', { timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
}

export function relDay(d) {
  const td = todayISO();
  if (d === td) return t('day.today');
  if (d === addDays(td, -1)) return t('day.yesterday');
  return null;
}

export function num(v, digits = 0) {
  if (!isNum(v)) return '—';
  return v.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function hm(min) {
  if (!isNum(min)) return null;
  const r = Math.round(min);
  return { h: Math.floor(r / 60), m: r % 60 };
}
export function durText(min) {
  const x = hm(min);
  if (!x) return '—';
  return x.h ? `${x.h} ${t('h')} ${String(x.m).padStart(2, '0')} ${t('mins')}` : `${x.m} ${t('mins')}`;
}
export function durHTML(min, big = 'n', unit = 'u') {
  const x = hm(min);
  if (!x) return `<span class="${big}">—</span>`;
  return `<span class="${big}">${x.h}</span><span class="${unit}">${t('h')}</span>&nbsp;<span class="${big}">${String(x.m).padStart(2, '0')}</span><span class="${unit}">${t('mins')}</span>`;
}

export function mean(a) {
  const v = a.filter(isNum);
  return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null;
}
export function sd(a) {
  const v = a.filter(isNum);
  if (v.length < 2) return null;
  const m = mean(v);
  return Math.sqrt(v.reduce((s, x) => s + (x - m) ** 2, 0) / (v.length - 1));
}
