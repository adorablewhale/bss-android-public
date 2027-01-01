'use strict';
// the small things every other file of this page uses. nothing here or there makes html out of text: whatever a phone or roblox says stays text
globalThis.bss = (() => {
  const $ = s => document.querySelector(s);
  const text = (n, v) => { v = v == null ? '' : String(v); if (n.textContent !== v) n.textContent = v; };
  const show = (n, on) => { if (n.hidden !== !on) n.hidden = !on; };
  const flip = (b, on) => b.setAttribute('aria-checked', on ? 'true' : 'false');
  const isOn = b => b.getAttribute('aria-checked') === 'true';
  const plural = (n, one, more) => n + ' ' + (n > 1 ? more : one);
  const clock = utc => new Date(utc * 1000).toTimeString();
  const calm = matchMedia('(prefers-reduced-motion: reduce)');

  // el('p', { class: 'dim' }, 'words', another element)
  function el(tag, at, ...inside) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(at || {})) {
      if (v == null || v === false) continue;
      if (k === 'class') n.className = v; else if (k === 'onclick') n.onclick = v; else n.setAttribute(k, v === true ? '' : v);
    }
    n.append(...inside.flat(9).filter(x => x != null && x !== false));
    return n;
  }
  const button = (words, data, cls = 'act') => { const b = el('button', { class: cls, type: 'button' }, words); Object.assign(b.dataset, data); return b; };
  // a page of somebody else, always in a new tab
  const page = (href, words, cls = 'press') => /^https:\/\//.test(href || '') ? el('a', { class: cls, href, target: '_blank', rel: 'noopener noreferrer' }, words) : words;
  const options = (list, at) => list.map(([value, words]) => { const o = el('option', { value }, words); o.selected = String(value) === String(at); return o; });
  // built anew only when it has something else to show, so nothing jumps and no press gets lost
  function fill(n, what, build) {
    const key = JSON.stringify(what);
    if (n.__what === key) return false;
    n.__what = key;
    n.replaceChildren(...[build()].flat(9).filter(x => x != null && x !== false));
    return true;
  }

  let toastTimer;
  function toast(message, bad) {
    const t = $('#toast');
    text(t, message);
    t.className = 'on' + (bad ? ' bad' : '');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.className = ''; }, bad ? 7000 : 3200);
  }

  // every answer is an object. when it went wrong it has ok: false and an error in words
  const GONE = 'the helper on this pc is closed. start run_pc_helper again';
  async function ask(url, body) {
    try {
      const r = await fetch(url, body === undefined ? { cache: 'no-store' } : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      const d = await r.json();
      if (r.status === 401 && d.login) bss.signedOut();
      return d;
    } catch (e) {
      return { ok: false, error: GONE, closed: true };
    }
  }

  // quiet: the place where it was pressed says what went wrong
  async function post(url, body, btn, said, quiet) {
    if (btn) { if (btn.disabled) return { ok: false, error: 'one moment' }; btn.disabled = true; }
    try {
      const d = await ask(url, body || {});
      if (d.error || d.ok === false) quiet || toast(d.error || "that didn't work", true);
      else if (said !== null) toast(d.note || said || 'done');
      bss.loop();
      return d;
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  // a second press within four seconds means it
  function sure(btn, words) {
    const back = () => { clearTimeout(btn.__sure); delete btn.dataset.sure; text(btn, btn.__was); };
    if (btn.dataset.sure) { back(); return true; }
    btn.__was = btn.textContent; btn.dataset.sure = '1'; text(btn, words);
    btn.__sure = setTimeout(back, 4000);
    return false;
  }

  async function copy(value) {
    try { await navigator.clipboard.writeText(value); toast('copied'); } catch (e) { toast("couldn't copy, mark it and press ctrl + c", true); }
  }
  function num(v) {
    v = +v || 0; const a = Math.abs(v);
    for (const [n, s] of [[1e15, 'q'], [1e12, 't'], [1e9, 'b'], [1e6, 'm'], [1e3, 'k']]) if (a >= n) return (v / n).toFixed(a / n >= 100 ? 0 : a / n >= 10 ? 1 : 2) + s;
    return String(Math.round(v));
  }
  const span = s => s < 90 ? Math.max(0, Math.round(s)) + ' s' : s < 3570 ? Math.round(s / 60) + ' min' : (s / 3600).toFixed(1) + ' h';
  function goTo(id) {
    $(id).scrollIntoView({ block: 'center', behavior: calm.matches ? 'auto' : 'smooth' });
    $(id).focus({ preventScroll: true });
  }

  // what the page knows right now, and the way: "stacks" (bluestacks on this pc) or "phone" (ugphone)
  const now = { look: null, seen: null, me: null, way: null, browser: {}, misses: 0 };
  const stacks = () => now.way === 'stacks';
  const rows = () => (now.seen && now.seen.accounts) || [];
  // somebody lives there: signed in, playing, or known from the game's own window
  const inUse = a => !!(a.has_cookie || a.process || (a.userId && a.enabled) || shut(a) || (a.stack && a.stack.state === 'starting' && a.stack.signed));
  // a bluestacks window that is closed, and somebody plays in it when it is open
  const shut = a => !!a.stack && a.stack.state === 'closed' && a.stack.signed;
  const called = a => a.name || (a.stack ? a.stack.name : 'slot ' + a.slot);
  // no root: people sign in inside the game's own window
  const byHand = () => stacks() || (!!now.seen && now.seen.rights === 'adb');
  const firstSlot = () => (rows()[0] || { slot: 1 }).slot;

  return { $, el, text, show, flip, isOn, plural, clock, calm, button, page, options, fill, toast, ask, post, sure, copy, num, span, goTo, GONE,
           now, stacks, rows, inUse, shut, called, byHand, firstSlot, loop() {}, signedOut() {} };
})();
