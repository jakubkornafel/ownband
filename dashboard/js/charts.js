// Charts as SVG strings (no libraries). The view passes the width in px (it measures the container).
import { isNum, ms, time, esc, mean, sd, hh as HH } from './format.js';
import { t } from './i18n.js';

let uid = 0;
const id = (p) => `${p}${++uid}`;
export const scrub = new Map(); // chart id -> {xs, labels, top, bottom}

const f1 = (x) => Math.round(x * 10) / 10;
const VAR = (k) => `var(--${k})`;

// ---------- Ring ----------
export function ring(pct, lvlKey, { size = 188, stroke = 15, calibrating = false } = {}) {
  const r = (size - stroke) / 2 - 2;
  const c = 2 * Math.PI * r;
  const p = isNum(pct) ? Math.max(0, Math.min(100, pct)) / 100 : 0;
  const color = lvlKey === 'none' ? VAR('muted') : VAR(`rec-${lvlKey}`);
  const dash = calibrating ? `stroke-dasharray="2 9"` : '';
  return `<svg viewBox="0 0 ${size} ${size}" aria-hidden="true">
    <circle class="ring-track" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke-width="${stroke}" ${dash}/>
    ${p > 0 ? `<circle class="ring-arc" cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="${color}" style="color:${color}"
      stroke-width="${stroke}" stroke-linecap="round" stroke-dasharray="${c}" stroke-dashoffset="${c}" data-target="${c * (1 - p)}"/>` : ''}
  </svg>`;
}

// ---------- Sparkline ----------
export function sparkline(values, { w = 120, h = 26, color = VAR('signal'), band = null } = {}) {
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => isNum(v));
  if (pts.length < 2) return `<svg viewBox="0 0 ${w} ${h}"></svg>`;
  const vs = pts.map(([, v]) => v);
  let lo = Math.min(...vs), hi = Math.max(...vs);
  if (band) { lo = Math.min(lo, band[0]); hi = Math.max(hi, band[1]); }
  const pad = (hi - lo) * 0.15 || 1;
  lo -= pad; hi += pad;
  const X = (i) => 3 + (i / (values.length - 1)) * (w - 6);
  const Y = (v) => h - 3 - ((v - lo) / (hi - lo)) * (h - 6);
  const d = pts.map(([i, v], k) => `${k ? 'L' : 'M'}${f1(X(i))},${f1(Y(v))}`).join('');
  const [li, lv] = pts[pts.length - 1];
  const bandRect = band ? `<rect x="0" y="${f1(Y(band[1]))}" width="${w}" height="${f1(Y(band[0]) - Y(band[1]))}" rx="4" fill="${color}" opacity=".10"/>` : '';
  return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">${bandRect}
    <path d="${d}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" opacity=".9"/>
    <circle cx="${f1(X(li))}" cy="${f1(Y(lv))}" r="3" fill="${color}"/></svg>`;
}

// ---------- Hypnogram: segments ----------
function segments(n) {
  const h = n.hypnogram || [];
  const end = ms(n.sleep_end || (h.length ? h[h.length - 1].t : 0));
  const out = [];
  for (let i = 0; i < h.length; i++) {
    const a = ms(h[i].t);
    const b = i + 1 < h.length ? ms(h[i + 1].t) : end;
    if (b > a) out.push({ a, b, s: h[i].state });
  }
  return out;
}
const hasStages = (n) => (n.hypnogram || []).some((x) => ['light', 'deep', 'rem'].includes(x.state));

export function miniHyp(n, w = 320) {
  const segs = segments(n);
  if (!segs.length) return `<svg viewBox="0 0 ${w} 22"><rect width="${w}" height="22" rx="6" fill="${VAR('surface-2')}"/></svg>`;
  const t0 = ms(n.sleep_start), t1 = ms(n.sleep_end);
  const X = (t) => ((t - t0) / (t1 - t0)) * w;
  const parts = segs.map((s) => {
    const x = X(s.a), ww = Math.max(X(s.b) - x, s.s === 'awake' ? 2 : 0.5);
    if (s.s === 'awake') return `<rect x="${f1(x)}" y="0" width="${f1(ww)}" height="22" fill="${VAR('rec-mid')}" opacity=".95"/>`;
    const op = { deep: 1, rem: 0.8, light: 0.55, asleep: 0.85 }[s.s] ?? 0.8;
    return `<rect x="${f1(x)}" y="4" width="${f1(ww)}" height="14" fill="${VAR('sleep')}" opacity="${op}"/>`;
  }).join('');
  const clip = id('mh');
  return `<svg viewBox="0 0 ${w} 22" aria-hidden="true"><defs><clipPath id="${clip}"><rect width="${w}" height="22" rx="6"/></clipPath></defs>
    <g clip-path="url(#${clip})"><rect width="${w}" height="22" fill="${VAR('surface-2')}"/>${parts}</g></svg>`;
}

function hourTicks(t0, t1, W, X, maxTicks = 7) {
  const H = 3600e3;
  let step = 1;
  while ((t1 - t0) / (H * step) > maxTicks) step++;
  const first = Math.ceil(t0 / H) * H;
  const ticks = [];
  for (let t = first; t <= t1; t += H) {
    const hr = Number(time(new Date(t).toISOString()).slice(0, 2));
    if (hr % step === 0) ticks.push(t);
  }
  return ticks;
}

export function hypnogram(n, W = 340) {
  const stages = hasStages(n);
  const rows = stages ? ['awake', 'rem', 'light', 'deep'] : ['awake', 'asleep'];
  const names = Object.fromEntries(['awake', 'rem', 'light', 'deep', 'asleep'].map((k) => [k, t(`st.${k}`)]));
  const L = 74, R = 6, rowH = stages ? 30 : 38, top = 6, H = top + rows.length * rowH + 26;
  const t0 = ms(n.sleep_start), t1 = ms(n.sleep_end);
  const X = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
  const Y = (s) => top + rows.indexOf(s === 'asleep' && stages ? 'light' : s) * rowH;
  const segs = segments(n);
  const color = (s) => (s === 'awake' ? VAR('rec-mid') : VAR('sleep'));
  const op = (s) => ({ deep: 1, rem: 0.75, light: 0.5, asleep: 0.9, awake: 1 }[s]);
  let g = '';
  rows.forEach((r, i) => {
    g += `<text x="0" y="${top + i * rowH + rowH / 2 + 4}">${names[r]}</text>`;
    g += `<line class="gridl" x1="${L}" x2="${W - R}" y1="${top + i * rowH + rowH / 2}" y2="${top + i * rowH + rowH / 2}"/>`;
  });
  // vertical connectors
  for (let i = 1; i < segs.length; i++) {
    const x = X(segs[i].a);
    const y1 = Y(segs[i - 1].s) + rowH / 2, y2 = Y(segs[i].s) + rowH / 2;
    g += `<line x1="${f1(x)}" x2="${f1(x)}" y1="${f1(y1)}" y2="${f1(y2)}" stroke="${VAR('text-3')}" stroke-width="1" opacity=".45"/>`;
  }
  segs.forEach((s) => {
    const x = X(s.a), w = Math.max(X(s.b) - x, 2.5);
    g += `<rect x="${f1(x)}" y="${f1(Y(s.s) + 7)}" width="${f1(w)}" height="${rowH - 14}" rx="${Math.min(5, w / 2)}" fill="${color(s.s)}" opacity="${op(s.s)}"/>`;
  });
  const ticks = hourTicks(t0, t1, W, X);
  ticks.forEach((t) => {
    g += `<text x="${f1(X(t))}" y="${H - 4}" text-anchor="middle">${time(new Date(t).toISOString())}</text>`;
  });
  const label = t('hyp.aria', { a: time(n.sleep_start), b: time(n.sleep_end) });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(label)}">${g}</svg>`;
}

// ---------- Night HR + HRV on a shared axis ----------
export function nightLines(n, W = 340) {
  const L = 74, R = 6, panel = 82, gap = 18, top = 6;
  const H = top + panel * 2 + gap + 22;
  const t0 = ms(n.sleep_start), t1 = ms(n.sleep_end);
  const X = (t) => L + ((t - t0) / (t1 - t0)) * (W - L - R);
  const sid = id('nl');
  const xs = [], labels = [];
  const panelSvg = (series, key, y0, color, unit, name) => {
    const pts = series.filter((p) => isNum(p[key]) && ms(p.t) >= t0 && ms(p.t) <= t1);
    if (pts.length < 2) {
      return `<text x="0" y="${y0 + panel / 2}">${name}</text><text x="${L}" y="${y0 + panel / 2 + 4}">${t('nodata')}</text>`;
    }
    const vs = pts.map((p) => p[key]);
    let lo = Math.min(...vs), hi = Math.max(...vs);
    const pad = (hi - lo) * 0.12 || 2; lo -= pad; hi += pad;
    const Y = (v) => y0 + panel - ((v - lo) / (hi - lo)) * panel;
    // gaps where points are missing for > 15 min
    let d = '', prevT = null;
    const area = [];
    let cur = [];
    pts.forEach((p) => {
      const t = ms(p.t);
      const brk = prevT !== null && t - prevT > 15 * 60e3;
      if (brk && cur.length) { area.push(cur); cur = []; }
      d += `${!prevT || brk ? 'M' : 'L'}${f1(X(t))},${f1(Y(p[key]))}`;
      cur.push([X(t), Y(p[key])]);
      prevT = t;
    });
    if (cur.length) area.push(cur);
    const gid = id('g');
    const areas = area.filter((a) => a.length > 1).map((a) =>
      `<path d="M${a.map(([x, y]) => `${f1(x)},${f1(y)}`).join('L')}L${f1(a[a.length - 1][0])},${y0 + panel}L${f1(a[0][0])},${y0 + panel}Z" fill="url(#${gid})"/>`).join('');
    const avg = mean(vs), mn = Math.min(...vs);
    return `<defs><linearGradient id="${gid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${color}" stop-opacity=".28"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
      <text x="0" y="${y0 + 12}" style="fill:var(--text-2);font-weight:650">${name}</text>
      <text x="0" y="${y0 + 28}">${t('avg')} ${Math.round(avg)} ${unit}</text>
      <text x="0" y="${y0 + 43}">${t('min')} ${Math.round(mn)}</text>
      <line class="gridl" x1="${L}" x2="${W - R}" y1="${y0 + panel}" y2="${y0 + panel}"/>
      <line class="ref" x1="${L}" x2="${W - R}" y1="${f1(Y(avg))}" y2="${f1(Y(avg))}"/>
      ${areas}<path d="${d}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>`;
  };
  let g = panelSvg(n.hr_series, 'bpm', top, VAR('signal'), t('bpm'), t('hr'));
  g += panelSvg(n.hrv_series, 'rmssd_ms', top + panel + gap, VAR('sleep'), 'ms', t('hrv'));
  hourTicks(t0, t1, W, X).forEach((t) => {
    g += `<text x="${f1(X(t))}" y="${H - 4}" text-anchor="middle">${time(new Date(t).toISOString())}</text>`;
  });
  // data for scrubbing
  const hrMap = n.hr_series, hrvMap = n.hrv_series;
  for (let i = 0; i < hrMap.length; i++) {
    const tm = ms(hrMap[i].t);
    if (tm < t0 || tm > t1) continue;
    const hv = hrvMap.find((p) => Math.abs(ms(p.t) - tm) < 3 * 60e3);
    xs.push(X(tm));
    labels.push(`<span>${time(hrMap[i].t)}</span><span><b>${hrMap[i].bpm}</b> ${t('bpm')} · ${t('hrv')} <b>${hv && isNum(hv.rmssd_ms) ? Math.round(hv.rmssd_ms) : '—'}</b> ms</span>`);
  }
  scrub.set(sid, { xs, labels, top, bottom: H - 22 });
  return `<svg class="chart" data-scrub="${sid}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(t('nightlines.aria'))}">${g}<g class="cursor" style="display:none"><line y1="${top}" y2="${H - 22}"/></g></svg>`;
}

// ---------- Daytime heart rate (24 h) ----------
export function dayHR(day, { W = 340, sleepSpans = [], rhr = null } = {}) {
  const L = 30, R = 6, top = 8, ph = 170, H = top + ph + 24;
  const hh = day.hr_hourly || [];
  const all = hh.flatMap((x) => [x.min, x.max, x.avg]).filter(isNum);
  if (!all.length) return null;
  let lo = Math.min(...all, rhr ?? Infinity), hi = Math.max(...all);
  lo = Math.floor((lo - 5) / 10) * 10; hi = Math.ceil((hi + 5) / 10) * 10;
  const bw = (W - L - R) / 24;
  const X = (h) => L + h * bw;
  const Y = (v) => top + ph - ((v - lo) / (hi - lo)) * ph;
  let g = '';
  for (let v = lo; v <= hi; v += (hi - lo) > 80 ? 40 : 20) {
    g += `<line class="gridl" x1="${L}" x2="${W - R}" y1="${f1(Y(v))}" y2="${f1(Y(v))}"/><text x="0" y="${f1(Y(v) + 4)}">${v}</text>`;
  }
  sleepSpans.forEach(([a, b]) => {
    const xa = X(Math.max(0, a)), xb = X(Math.min(24, b));
    if (xb > xa) g += `<rect x="${f1(xa)}" y="${top}" width="${f1(xb - xa)}" height="${ph}" rx="8" fill="${VAR('sleep')}" opacity=".10"/>
      <text x="${f1(xa + 6)}" y="${top + 14}" style="fill:var(--sleep);font-weight:650">${xb - xa > 34 ? t('sleep') : ''}</text>`;
  });
  if (isNum(rhr)) g += `<line class="ref" x1="${L}" x2="${W - R}" y1="${f1(Y(rhr))}" y2="${f1(Y(rhr))}"/><text x="${W - R}" y="${f1(Y(rhr) - 5)}" text-anchor="end" class="halo">${t('rhr.short')} ${rhr}</text>`;
  const pts = [];
  hh.forEach((x) => {
    if (!isNum(x.avg)) return;
    const cx = X(x.hour) + bw / 2;
    const w = Math.max(bw * 0.52, 3);
    if (isNum(x.min) && isNum(x.max)) {
      g += `<rect x="${f1(cx - w / 2)}" y="${f1(Y(x.max))}" width="${f1(w)}" height="${f1(Math.max(Y(x.min) - Y(x.max), 2))}" rx="${f1(w / 2)}" fill="${VAR('signal')}" opacity=".22"/>`;
    }
    pts.push([cx, Y(x.avg)]);
  });
  // mean line with gaps at missing hours
  let d = '', prev = null;
  hh.forEach((x) => {
    if (!isNum(x.avg)) return;
    const cx = X(x.hour) + bw / 2;
    d += `${prev === null || x.hour - prev > 1 ? 'M' : 'L'}${f1(cx)},${f1(Y(x.avg))}`;
    prev = x.hour;
  });
  g += `<path d="${d}" fill="none" stroke="${VAR('signal')}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
  pts.forEach(([x, y]) => { g += `<circle cx="${f1(x)}" cy="${f1(y)}" r="2.4" fill="${VAR('signal')}"/>`; });
  [0, 6, 12, 18, 24].forEach((h) => { g += `<text x="${f1(X(h))}" y="${H - 4}" text-anchor="${h === 0 ? 'start' : h === 24 ? 'end' : 'middle'}">${HH(h)}</text>`; });
  const sid = id('hr');
  scrub.set(sid, {
    xs: hh.filter((x) => isNum(x.avg)).map((x) => X(x.hour) + bw / 2),
    labels: hh.filter((x) => isNum(x.avg)).map((x) => `<span>${HH(x.hour)}–${HH(x.hour + 1)}</span><span>${t('avg')} <b>${x.avg}</b> · ${x.min}–${x.max} ${t('bpm')}</span>`),
    top, bottom: top + ph,
  });
  return `<svg class="chart" data-scrub="${sid}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(t('hr.aria'))}">${g}<g class="cursor" style="display:none"><line y1="${top}" y2="${top + ph}"/></g></svg>`;
}

export function daySpark(day, w = 88, h = 30) {
  const v = Array.from({ length: 24 }, (_, i) => (day?.hr_hourly || []).find((x) => x.hour === i)?.avg ?? null);
  return sparkline(v, { w, h });
}

// ---------- Trends ----------
// items: [{date, v, color?, label}]
export function bars(items, { W = 340, H = 150, color = VAR('signal'), max = null, min = 0, ref = null, refLabel = '', fmt = (v) => v, unitAxis = '' } = {}) {
  const L = 30, R = 4, top = 8, ph = H - top - 22;
  const vs = items.map((x) => x.v).filter(isNum);
  const hi = max ?? Math.max(...vs, ref ?? 0) * 1.08;
  const n = items.length;
  const slot = (W - L - R) / n;
  const bw = Math.max(Math.min(slot * 0.62, 22), 1.5);
  const X = (i) => L + i * slot + slot / 2;
  const Y = (v) => top + ph - ((v - min) / (hi - min)) * ph;
  let g = '';
  const ticks = niceTicks(min, hi, 3);
  ticks.forEach((v) => { g += `<line class="gridl" x1="${L}" x2="${W - R}" y1="${f1(Y(v))}" y2="${f1(Y(v))}"/><text x="0" y="${f1(Y(v) + 4)}">${fmt(v)}${unitAxis}</text>`; });
  items.forEach((x, i) => {
    if (!isNum(x.v)) {
      g += `<rect x="${f1(X(i) - bw / 2)}" y="${f1(top + ph - 3)}" width="${f1(bw)}" height="3" rx="1.5" fill="${VAR('surface-3')}"/>`;
      return;
    }
    const y = Y(Math.max(x.v, min));
    g += `<rect x="${f1(X(i) - bw / 2)}" y="${f1(y)}" width="${f1(bw)}" height="${f1(Math.max(top + ph - y, 2))}" rx="${f1(Math.min(bw / 2, 5))}" fill="${x.color || color}"/>`;
  });
  if (isNum(ref)) g += `<line class="ref" x1="${L}" x2="${W - R}" y1="${f1(Y(ref))}" y2="${f1(Y(ref))}"/><text x="${W - R}" y="${f1(Y(ref) - 5)}" text-anchor="end" class="halo">${refLabel}</text>`;
  g += xLabels(items, X, H);
  const sid = id('b');
  scrub.set(sid, { xs: items.map((_, i) => X(i)), labels: items.map((x) => x.label), top, bottom: top + ph });
  return `<svg class="chart" data-scrub="${sid}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${g}<g class="cursor" style="display:none"><line y1="${top}" y2="${top + ph}"/></g></svg>`;
}

// line with a normal band (baseline ± 1 SD of the previous 14 values)
export function lineBand(items, { W = 340, H = 150, color = VAR('signal'), fmt = (v) => Math.round(v) } = {}) {
  const L = 30, R = 4, top = 8, ph = H - top - 22;
  const vals = items.map((x) => x.v);
  const band = items.map((x, i) => {
    const prev = vals.slice(Math.max(0, i - 14), i).filter(isNum);
    if (prev.length < 3) return null;
    const m = mean(prev), s = sd(prev) || 0;
    return [m - s, m + s];
  });
  const all = [...vals.filter(isNum), ...band.filter(Boolean).flat()];
  if (!all.length) return null;
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = (hi - lo) * 0.12 || 2; lo -= pad; hi += pad;
  const n = items.length;
  const slot = (W - L - R) / n;
  const X = (i) => L + i * slot + slot / 2;
  const Y = (v) => top + ph - ((v - lo) / (hi - lo)) * ph;
  let g = '';
  niceTicks(lo, hi, 3).forEach((v) => { if (v >= lo && v <= hi) g += `<line class="gridl" x1="${L}" x2="${W - R}" y1="${f1(Y(v))}" y2="${f1(Y(v))}"/><text x="0" y="${f1(Y(v) + 4)}">${fmt(v)}</text>`; });
  // band
  let up = [], dn = [];
  const flush = () => {
    if (up.length > 1) g += `<path d="M${up.map((p) => p.join(',')).join('L')}L${dn.reverse().map((p) => p.join(',')).join('L')}Z" fill="${color}" opacity=".12"/>`;
    up = []; dn = [];
  };
  band.forEach((b, i) => { if (!b) { flush(); return; } up.push([f1(X(i)), f1(Y(b[1]))]); dn.push([f1(X(i)), f1(Y(b[0]))]); });
  flush();
  let d = '', prevOk = false;
  items.forEach((x, i) => {
    if (!isNum(x.v)) { prevOk = false; return; }
    d += `${prevOk ? 'L' : 'M'}${f1(X(i))},${f1(Y(x.v))}`;
    prevOk = true;
  });
  g += `<path d="${d}" fill="none" stroke="${color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>`;
  const r = n > 45 ? 0 : n > 20 ? 2 : 3;
  if (r) items.forEach((x, i) => { if (isNum(x.v)) g += `<circle cx="${f1(X(i))}" cy="${f1(Y(x.v))}" r="${r}" fill="${color}"/>`; });
  g += xLabels(items, X, H);
  const sid = id('l');
  scrub.set(sid, { xs: items.map((_, i) => X(i)), labels: items.map((x) => x.label), top, bottom: top + ph });
  return `<svg class="chart" data-scrub="${sid}" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img">${g}<g class="cursor" style="display:none"><line y1="${top}" y2="${top + ph}"/></g></svg>`;
}

function xLabels(items, X, H) {
  const n = items.length;
  const every = n <= 7 ? 1 : n <= 31 ? 7 : 30;
  let g = '';
  items.forEach((x, i) => {
    const fromEnd = n - 1 - i;
    if (fromEnd % every === 0) g += `<text x="${f1(X(i))}" y="${H - 4}" text-anchor="${i === 0 ? 'start' : fromEnd === 0 && n > 7 ? 'end' : 'middle'}">${esc(x.tick)}</text>`;
  });
  return g;
}

function niceTicks(lo, hi, count) {
  const span = hi - lo;
  const raw = span / count;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Math.round(v * 100) / 100);
  return out;
}
