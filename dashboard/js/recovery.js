// Recovery formula preview: the ONE place to keep in sync with docs/methodology.md, section 5.
// The official score is nights[].recovery_pct from the analysis; here we only break it into parts.
import { isNum } from './format.js';
import { t } from './i18n.js';

export const START = 50;
export const MIN_BASELINE_NIGHTS = 3;
export const PROVISIONAL_DAMPING = 0.6;
const W_HRV = 0.7, W_RHR = 0.3;

const clamp = (x, a, b) => Math.max(a, Math.min(b, x));

export const isProvisional = (n) => n && n.recovery_basis === 'provisional';

// Baselines used by the score: personal when available, otherwise the provisional blended reference.
export function bases(n) {
  if (!n) return { hrv: null, rhr: null, provisional: false };
  const prov = isProvisional(n);
  return {
    hrv: prov ? n.hrv_ref_ms : n.hrv_rmssd_baseline_ms,
    rhr: prov ? n.rhr_ref_bpm : n.rhr_baseline_bpm,
    provisional: prov,
  };
}

export function level(pct) {
  const k = !isNum(pct) ? 'none' : pct >= 67 ? 'high' : pct >= 34 ? 'mid' : 'low';
  return { key: k, label: t(`lvl.${k}`) };
}

// Components in points (their contribution to the score). Sleep is shown for context; it is not scored in v1.
export function components(n) {
  const b = bases(n);
  const k = b.provisional ? PROVISIONAL_DAMPING : 1;
  const hrvOk = isNum(n.hrv_rmssd_ms) && isNum(b.hrv) && b.hrv > 0;
  const rhrOk = isNum(n.rhr_bpm) && isNum(b.rhr) && b.rhr > 0;
  const hrvC = hrvOk ? clamp((n.hrv_rmssd_ms / b.hrv - 1) / 0.25, -1, 1) : 0;
  const rhrC = rhrOk ? clamp((b.rhr - n.rhr_bpm) / (0.10 * b.rhr), -1, 1) : 0;
  const damp = b.provisional ? t('rule.damp') : '';  // appended: the provisional score is damped
  return [
    { key: 'hrv', name: t('hrv'), max: 50 * W_HRV * k, ok: hrvOk, pts: 50 * W_HRV * k * hrvC, base: b.hrv, rule: t('rule.hrv') + damp },
    { key: 'rhr', name: t('rhr'), max: 50 * W_RHR * k, ok: rhrOk, pts: 50 * W_RHR * k * rhrC, base: b.rhr, rule: t('rule.rhr') + damp },
    { key: 'sleep', name: t('sleep'), max: 0, ok: isNum(n.asleep_min), info: true, pts: 0, rule: t('rule.sleep') },
  ];
}

export function preview(n) {
  const c = components(n);
  if (!c[0].ok || !c[1].ok) return null;
  return Math.round(clamp(START + c[0].pts + c[1].pts, 0, 100));
}

// One-sentence interpretation for the Today screen
export function sentence(n) {
  if (!isNum(n.recovery_pct)) return null;
  const c = components(n).filter((x) => x.ok && !x.info);
  if (!c.length) return null;
  const worst = [...c].sort((a, b) => a.pts - b.pts)[0];
  const best = [...c].sort((a, b) => b.pts - a.pts)[0];
  const b = bases(n);
  const hrvPct = isNum(n.hrv_rmssd_ms) && isNum(b.hrv)
    ? Math.round((n.hrv_rmssd_ms / b.hrv - 1) * 100) : null;
  const lvl = level(n.recovery_pct).key;
  const sign = (v) => (v > 0 ? '+' : '−');
  const why = (x) => {
    if (x.key === 'hrv' && hrvPct !== null) return t(b.provisional ? 'why.hrv.ref' : 'why.hrv', { d: `${sign(hrvPct)}${Math.abs(hrvPct)}%` });
    if (x.key === 'rhr') {
      const d = Math.round(n.rhr_bpm - b.rhr);
      return d === 0 ? t('why.rhr0') : t(b.provisional ? 'why.rhr.ref' : 'why.rhr', { d: `${sign(d)}${Math.abs(d)}` });
    }
    return '';
  };
  if (lvl === 'mid' && worst.pts >= 0) return t('s.midpos', { why: why(best) });
  return t(`s.${lvl}`, { why: why(lvl === 'high' ? best : worst) });
}
