// OwnBand Coach: chat with the agent (backend: src/ownband/coach/server.py, served by `ownband serve` under /api/ on the same origin).
import { storeKey } from './brand.js';
import { t, getLang } from './i18n.js';
import { esc } from './format.js';

const KEY = storeKey('coach.v1');
const MAX_KEEP = 40;
let msgs = loadMsgs();
let status = null;      // /api/status response or {error}
let busy = false;
let ctrl = null;

function loadMsgs() {
  try { const v = JSON.parse(localStorage.getItem(KEY) || '[]'); return Array.isArray(v) ? v : []; } catch { return []; }
}
function saveMsgs() {
  try { localStorage.setItem(KEY, JSON.stringify(msgs.slice(-MAX_KEEP))); } catch { /* private window / storage full */ }
}

// Minimal, safe markdown: escape first, then **bold**, lists, paragraphs.
export function md(src) {
  const lines = esc(src).split('\n');
  let html = '', list = null, para = [];
  const inline = (s) => s.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>').replace(/(^|[\s(])\*(?!\s)(.+?)\*(?=[\s).,!?:;]|$)/g, '$1<i>$2</i>').replace(/`([^`]+)`/g, '<code>$1</code>');
  const flushP = () => { if (para.length) { html += `<p>${inline(para.join('<br>'))}</p>`; para = []; } };
  const flushL = () => { if (list) { html += `<${list.tag}>${list.items.map((i) => `<li>${inline(i)}</li>`).join('')}</${list.tag}>`; list = null; } };
  for (const raw of lines) {
    const l = raw.trimEnd();
    const ul = l.match(/^\s*[-•*]\s+(.*)$/), ol = l.match(/^\s*\d+[.)]\s+(.*)$/), h = l.match(/^#{1,4}\s+(.*)$/);
    if (ul || ol) {
      flushP();
      const tag = ul ? 'ul' : 'ol';
      if (!list || list.tag !== tag) { flushL(); list = { tag, items: [] }; }
      list.items.push((ul || ol)[1]);
    } else if (h) { flushP(); flushL(); html += `<p><b>${inline(h[1])}</b></p>`; } else if (!l.trim()) { flushP(); flushL(); } else { flushL(); para.push(l); }
  }
  flushP(); flushL();
  return html;
}

export async function fetchStatus() {
  try {
    const r = await fetch('./api/status', { cache: 'no-store' });
    status = r.ok ? await r.json() : { error: `HTTP ${r.status}` };
  } catch (e) { status = { error: String(e.message || e) }; }
  return status;
}

const SEND_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
const STOP_ICON = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="7" y="7" width="10" height="10" rx="2"/></svg>';

function bubble(m, i) {
  const cls = m.role === 'user' ? 'me' : 'bot';
  const body = m.role === 'user' ? `<p>${esc(m.content).replace(/\n/g, '<br>')}</p>` : (m.content ? md(m.content) : '<span class="dots" aria-label="…"><i></i><i></i><i></i></span>');
  const err = m.error ? `<div class="msg-err">${esc(m.error)}</div>` : '';
  return `<div class="msg ${cls}" data-i="${i}"><div class="bub">${body}</div>${err}</div>`;
}

export function view(topbar) {
  const head = topbar({
    center: `<div class="title">${esc(t('coach.title'))}</div>`,
    right: msgs.length ? `<button class="iconbtn" data-coach-new aria-label="${esc(t('coach.new'))}" title="${esc(t('coach.new'))}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 1 1 3 3L7 19l-4 1 1-4Z"/></svg></button>` : '',
  });
  if (!status) return `${head}<div class="coach"><div class="skel" style="height:120px;border-radius:20px"></div></div>`;
  if (!status.provider) {
    const unreachable = !!status.error;
    return `${head}<div class="card empty coach-nc">
      <div class="coach-avatar big">${AVATAR}</div>
      <h2>${esc(t(unreachable ? 'coach.down.title' : 'coach.nc.title'))}</h2>
      <p>${esc(t(unreachable ? 'coach.down.text' : 'coach.nc.text'))}</p>
      <div class="formula" style="text-align:left;margin-top:14px">${esc(t('coach.nc.steps'))}</div>
      <button class="btn" data-coach-retry>${esc(t('retry'))}</button></div>`;
  }
  const starters = ['coach.s1', 'coach.s2', 'coach.s3'].map((k) => `<button class="starter" data-coach-ask="${esc(t(k))}">${esc(t(k))}</button>`).join('');
  const intro = msgs.length ? '' : `<div class="coach-intro"><div class="coach-avatar big">${AVATAR}</div>
    <h2>${esc(t('coach.hello'))}</h2><p>${esc(t('coach.hello.text'))}</p><div class="starters">${starters}</div></div>`;
  return `${head}<div class="coach">
    <div class="thread" id="thread" aria-live="polite">${intro}${msgs.map(bubble).join('')}</div>
    <form class="composer" id="composer" autocomplete="off">
      <textarea id="coach-in" rows="1" placeholder="${esc(t('coach.placeholder'))}" aria-label="${esc(t('coach.placeholder'))}" maxlength="4000"></textarea>
      <button class="send" type="submit" aria-label="${esc(t(busy ? 'coach.stop' : 'coach.send'))}">${busy ? STOP_ICON : SEND_ICON}</button>
    </form>
    <p class="disclaimer">${esc(t('coach.disclaimer'))}</p>
  </div>`;
}

const AVATAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a9 9 0 1 0 9 9"/><path d="M8 13c1.2 0 1.2-2 2.4-2s1.2 3 2.4 3 1.2-2 2.4-2"/></svg>';

function scrollEnd() {
  requestAnimationFrame(() => window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'smooth' }));
}

export function bind(root, rerender) {
  const form = root.querySelector('#composer');
  const ta = root.querySelector('#coach-in');
  if (ta) {
    const grow = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight, 140) + 'px'; };
    ta.addEventListener('input', grow);
    ta.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && matchMedia('(hover: hover)').matches) { e.preventDefault(); form.requestSubmit(); } });
  }
  form?.addEventListener('submit', (e) => {
    e.preventDefault();
    if (busy) { ctrl?.abort(); return; }
    const q = ta.value.trim();
    if (q) ask(q, rerender);
  });
  root.querySelectorAll('[data-coach-ask]').forEach((b) => b.addEventListener('click', () => ask(b.dataset.coachAsk, rerender)));
  root.querySelector('[data-coach-new]')?.addEventListener('click', () => { if (busy) ctrl?.abort(); msgs = []; saveMsgs(); rerender(); });
  root.querySelector('[data-coach-retry]')?.addEventListener('click', async () => { status = null; rerender(); await fetchStatus(); rerender(); });
  if (msgs.length) scrollEnd();
}

async function ask(q, rerender) {
  if (busy) return;
  msgs.push({ role: 'user', content: q });
  const bot = { role: 'assistant', content: '' };
  msgs.push(bot);
  busy = true;
  saveMsgs();
  rerender();
  scrollEnd();
  const idx = msgs.length - 1;
  const el = () => document.querySelector(`.msg[data-i="${idx}"] .bub`);
  ctrl = new AbortController();
  try {
    const history = msgs.slice(0, -1).filter((m) => m.content && !m.error).map(({ role, content }) => ({ role, content }));
    const r = await fetch('./api/chat', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ messages: history, lang: getLang() }), signal: ctrl.signal,
    });
    if (r.status === 503) { status = { provider: null }; throw new Error(t('coach.nc.title')); }
    if (!r.ok || !r.body) throw new Error(`HTTP ${r.status}`);
    const reader = r.body.getReader();
    const dec = new TextDecoder();
    let buf = '', pending = false;
    const paint = () => { pending = false; const b = el(); if (b) b.innerHTML = md(bot.content); };
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let k;
      while ((k = buf.indexOf('\n\n')) >= 0) {
        const chunk = buf.slice(0, k); buf = buf.slice(k + 2);
        const ev = (chunk.match(/^event: (.*)$/m) || [])[1] || 'message';
        const data = (chunk.match(/^data: (.*)$/m) || [])[1];
        if (!data) continue;
        const obj = JSON.parse(data);
        if (ev === 'message' && obj.t) {
          bot.content += obj.t;
          if (!pending) { pending = true; requestAnimationFrame(paint); }
        } else if (ev === 'error') {
          bot.error = t(obj.error === 'refusal' ? 'coach.refusal' : 'coach.error');
        }
      }
    }
  } catch (e) {
    bot.error = e.name === 'AbortError' ? t('coach.stopped') : (e.message === t('coach.nc.title') ? e.message : t('coach.error'));
  } finally {
    busy = false;
    ctrl = null;
    if (!bot.content && !bot.error) bot.error = t('coach.error');
    saveMsgs();
    rerender();
    scrollEnd();
  }
}

export const isBusy = () => busy;
export const hasStatus = () => !!status;
