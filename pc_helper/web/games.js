'use strict';
// the main page: one sentence that says how it stands, what the games ask, and the accounts
{
  const { $, el, text, show, plural, button, page, fill, toast, ask, post, sure, num, span, now, stacks, rows, inUse, shut, called, byHand } = bss;

  // how it stands with one account: [one word, how it looks, what is going on]
  function state(a) {
    const open = !!a.process, fresh = a.presence_age_s != null && a.presence_age_s < 45 && !a.disconnected, login = a.login || {}, where = a.stack && a.stack.state;
    const o = now.look || {}, signing = o.signing || {}, opening = (o.opening || {})[a.slot];
    if (opening) return ['starting', 'busy', opening];
    if (signing.busy && signing.slot === a.slot) return ['signing in', 'busy', `sign in to roblox in the ${signing.browser || 'browser'} window that opened`];
    if (a.logged_out && !(open && fresh)) return ['logged out', 'warn', 'roblox ended this login. sign in once more, then the game opens'];
    if (where === 'new') return ['not set up', 'warn', 'delta and bss are missing in this window'];
    if (where === 'closed') return ['closed', '', inUse(a) ? `its window is closed` : 'this window is closed. nobody was seen playing in it yet'];
    if (where === 'starting') return ['starting', 'busy', 'the helper gets ready for this window'];
    if (a.stack && a.stack.twin) return ['in two windows', 'warn', `this account is in the window "${a.stack.twin}" too. roblox lets it play in one only: sign another account in here`];
    if (open && (a.disconnected || a.wrongPlace)) return ['out of the game', 'warn', a.doing || 'it is sent in again by itself'];
    if (open && a.needs_key) return ['needs the key', 'warn', 'delta wants its key'];
    if (a.consent) return ['asks something', 'warn', 'answer it at the top of this page'];
    if (login.state === 'waits' || login.window) return ['needs a login', 'warn', 'log in with discord at the top of this page'];
    if (open && fresh) return a.running === false ? ['paused', '', a.doing || 'press start in the menu of bss, inside the game'] : ['plays', 'good', a.doing || 'it plays'];
    if (open) return ['starting', 'busy', 'the game or delta is still loading'];
    if (!inUse(a)) return ['free', '', 'nobody plays here yet'];
    return ['closed', '', 'the game is closed'];
  }

  // the big sentence, and the one below it
  bss.statement = o => {
    const mine = o.accounts.filter(a => inUse(a) && (a.enabled || a.process || a.logged_out || shut(a))), n = mine.length;
    const kinds = mine.map(a => [a, state(a)]), good = kinds.filter(k => k[1][1] === 'good'), busy = kinds.filter(k => k[1][1] === 'busy'), warn = kinds.filter(k => k[1][1] === 'warn');
    const pace = good.reduce((sum, [a]) => sum + (a.honeyPerHour || 0), 0);
    const say = !n ? 'nobody plays yet.' : good.length === n ? n === 1 ? `${called(mine[0])} plays.` : n === 2 ? 'both play.' : `all ${n} play.` : good.length ? `${good.length} of ${n} play.`
      : busy.length ? n === 1 ? 'the game is starting.' : 'the games are starting.' : warn.length ? n === 1 ? `${called(mine[0])} needs you.` : 'the games need you.' : n === 1 ? 'the game is closed.' : 'all games are closed.';
    const why = [pace > 0 && `${good.length > 1 ? 'together ' : ''}about ${num(pace)} honey an hour.`, good.length && warn.slice(0, 2).map(([a, s]) => `${called(a)}: ${s[0]}.`).join(' '),
      !n && 'sign the first account in, then its game opens here.'].filter(Boolean).join(' ');
    return [say, why];
  };

  // the accounts ------------------------------------------------------------------------------------------------------
  const cards = new Map();
  function makeCard(slot) {
    const n = $('#card').content.firstElementChild.cloneNode(true);
    n.addEventListener('click', e => {
      const b = e.target.closest('button'), d = b && b.dataset;
      if (!b) return;
      if (d.act === 'stop' && !sure(b, 'really close it?')) return;
      if (d.act) post('/api/control', { action: d.act, account: slot, force: false }, b, d.act === 'stop' ? 'closed. it stays closed until you open it' : 'it is opening. a grey window for half a minute is normal');
      if (d.signin) bss.signIn(slot, false, b);
      if (d.paste) bss.openSettings('accounts', '#cookieVal');
      if (d.show) post('/api/window', { do: 'show', slot }, b);
      if (d.setup) bss.setUp({ kind: 'stack_setup', from_pc: bss.hasDelta() }, b);
      if (d.more) bss.openSettings('accounts', `#acc${slot}`);
      if (d.notmine && sure(b, 'really? the slot is empty then')) post('/api/account', { slot, notMine: true }, b, 'forgotten. close that game before you try again');
    });
    $('#accounts').append(n);
    cards.set(slot, n);
    return n;
  }

  function drawAccount(a) {
    const n = cards.get(a.slot) || makeCard(a.slot), q = s => n.querySelector(s), [word, kind, doing] = state(a);
    const open = !!a.process, free = !inUse(a), where = a.stack && a.stack.state, there = !where || where === 'ok';
    show(n, true);
    n.classList.toggle('free', free);
    text(q('.name'), !free ? called(a) : a.stack ? a.stack.name : 'a free slot');
    text(q('.role'), [free ? null : a.role || 'alt', a.stack ? null : `slot ${a.slot}`].filter(Boolean).join(', '));
    // several windows of bluestacks look the same: the card says which one it is, and every button that opens one names it
    show(q('.inwindow'), !!a.stack && !free);
    text(q('.inwindow b'), a.stack ? a.stack.name : '');
    show(q('[data-show]'), !!a.stack && where !== 'closed' && where !== 'starting');
    text(q('.state'), word); q('.state').className = 'state ' + kind;
    text(q('.doing'), doing);
    const why = free && there ? byHand() ? 'open it, tap quick log in and enter its code in the roblox app on your phone or pc. then open bee swarm there, and the helper sees who it is'
      : now.browser.ready === false ? now.browser.why : 'it takes the login of one roblox account' : kind === 'good' ? a.why || (a.field ? 'field: ' + a.field : '') : '';
    text(q('.why'), why); show(q('.why'), !!why);
    show(q('.found'), !free && !!a.found);
    text(q('.found span'), a.found ? `the helper saw ${called(a)} in this game and took the account from there.` : '');

    const g = a.goal || {}, items = g.items || [], short = g.need > (g.have || 0);
    show(q('.goal'), !free && !!(g.name || g.line));
    text(q('.goalname'), g.name || g.line || '');
    text(q('.eta'), g.hours ? 'about ' + span(g.hours * 3600) : '');
    const parts = items.map(i => Math.min(1, i.have / Math.max(1, i.need)));
    if (g.need > 0) parts.push(Math.min(1, (g.have || 0) / g.need));
    show(q('.meter'), parts.length > 0);
    q('.meter i').style.transform = `scaleX(${(parts.length ? parts.reduce((x, y) => x + y, 0) / parts.length : 0).toFixed(3)})`;
    const need = (what, i) => el('li', {}, what + ' ', el('b', {}, num(i.have)), ' of ' + num(i.need));
    fill(q('.needs'), [short && [g.have, g.need], items], () => [short && need('honey', g), items.map(i => need(i.name || i.item, i))]);
    show(q('.needs'), short || items.length > 0);
    text(q('.next'), g.nextLine || ''); show(q('.next'), !!g.nextLine);

    show(q('.stats'), !free);
    text(q('.pace'), a.honeyPerHour != null ? num(a.honeyPerHour) : '–');
    text(q('.honey'), a.honey != null ? num(a.honey) : '–');
    text(q('.serverend'), a.stack && a.stack.state === 'closed' ? '–' : a.has_vip ? a.vip_end ? '…' + a.vip_end : 'saved' : 'public');
    text(q('.mb'), a.process ? Math.round(a.process.rss_mb) + ' mb' : '–');

    const signing = ((now.look || {}).signing || {}).busy, starts = !!((now.look || {}).opening || {})[a.slot], play = q('[data-act=launch]'), stop = q('[data-act=stop]'), outside = there && !byHand() && (!a.has_cookie || !!a.logged_out);
    text(play, open ? 'join the server again' : where === 'closed' ? free ? `start ${a.stack.name}` : `start its window and the game` : byHand() && free ? 'open it to sign in' : 'open the game');
    play.className = open ? 'act' : 'button';
    show(play, (there || where === 'closed') && (!free || byHand()) && !starts && !a.logged_out);
    if (!stop.dataset.sure) show(stop, open);
    show(q('[data-setup]'), where === 'new');
    show(q('[data-signin]'), outside); show(q('[data-paste]'), outside); show(q('[data-more]'), !free);
    if (q('[data-signin]').__busy !== !!signing) { q('[data-signin]').__busy = !!signing; q('[data-signin]').disabled = !!signing; }
  }

  function drawOut(list) {
    const out = list.filter(a => a.logged_out), s = (now.look || {}).signing || {}, at = s.busy && list.find(a => a.slot === s.slot);
    show($('#outNeed'), out.length > 0);
    if (!out.length) return;
    text($('#outTitle'), out.length > 1 ? `roblox logged ${out.length} accounts out` : `roblox logged ${called(out[0])} out`);
    text($('#outWho'), at ? `sign in as ${called(at)} in the window that opened` : out.length > 1 ? `${out.map(called).join(', ')}. one window opens after the other, and this page says whose turn it is` : 'sign in once more, then its game opens by itself');
    text($('#outGo'), out.length > 1 ? 'sign them all in' : 'sign in to roblox');
    $('#outGo').disabled = !!s.busy;
  }
  $('#outGo').onclick = async e => {
    const d = await post('/api/signin', { all: true }, e.currentTarget, 'a window opens, sign in to roblox there');
    if (!d.ok && now.browser.ready === false) bss.openSettings('accounts', '#cookieVal');
  };

  bss.drawAccounts = list => {
    drawOut(list);
    const used = list.filter(inUse);
    // on a phone the next free slot stands behind the others. a bluestacks window always stands there, whoever plays in it. without its copy nobody can sign in
    const shown = stacks() ? list : [...used, ...list.filter(a => !inUse(a) && a.installed !== false).slice(0, 1)];
    for (const [slot, n] of cards) if (!shown.some(a => a.slot === slot)) show(n, false);
    shown.forEach(drawAccount);
    shown.forEach((a, i) => { const n = cards.get(a.slot); if ($('#accounts').children[i] !== n) $('#accounts').insertBefore(n, $('#accounts').children[i] || null); });

    const open = used.filter(a => a.process).length, closed = used.filter(a => (a.enabled || shut(a)) && !a.process && !a.logged_out).length;
    show($('#startAll'), closed > 0); $('#startAll').className = open ? 'act' : 'button big';
    if (!$('#stopAll').dataset.sure) show($('#stopAll'), open > 0);
    text($('#startAll'), used.length > 1 ? open ? 'open the closed ones' : 'open all games' : 'open the game');
    if (!$('#stopAll').dataset.sure) text($('#stopAll'), used.length > 1 ? 'close all games' : 'close the game');
    // side by side for as many as there are, and for one less
    const sizes = stacks() ? [] : [used.length - 1, used.length].filter(x => x > 1);
    fill($('#tiles'), sizes, () => sizes.map(x => button(`put ${x} side by side`, { tile: x }, 'press')));
    show($('#all'), used.length > 0 && !(bss.missing && bss.missing.first && !open)); // while the first steps go on, the step says what to press
    show($('#more'), stacks() && list.length > 0);
  };
  $('#tiles').onclick = e => { const b = e.target.closest('[data-tile]'); if (b) post('/api/control', { action: 'tile', count: Number(b.dataset.tile) }, b, 'the windows are in their places'); };
  $('#startAll').onclick = e => bss.startAll(e.currentTarget);
  $('#stopAll').onclick = async e => {
    const b = e.currentTarget, open = rows().filter(a => a.process);
    if (!open.length) { toast('they are all closed'); return; }
    if (!sure(b, `really close ${open.length > 1 ? 'all ' + open.length : 'it'}?`)) return;
    b.disabled = true;
    try { for (const a of open) if (!(await post('/api/control', { action: 'stop', account: a.slot }, null, called(a) + ' is closed')).ok) break; } finally { b.disabled = false; }
  };
  bss.startAll = async btn => {
    if (btn.disabled) return;
    btn.disabled = true;
    try {
      const st = await ask('/api/look');
      if (!st.accounts) { toast(st.error, true); return; }
      // the open ones stay as they are: joining again throws them out of the game for a moment
      const closed = st.accounts.filter(a => (a.enabled || shut(a)) && !a.process && !a.logged_out && inUse(a)), some = st.accounts.some(a => a.process);
      if (!closed.length) toast(some ? 'they are all open' : 'nobody is signed in yet', !some);
      for (const a of closed) if (!(await post('/api/control', { action: 'launch', account: a.slot }, null, `${called(a)} is starting`)).ok) break;
      bss.guide();
    } finally { btn.disabled = false; }
  };
  bss.signIn = async (slot, fresh, btn) => {
    const name = now.browser.name, d = await post('/api/signin', { slot, fresh: !!fresh }, btn, `a window${name ? ' of ' + name : ''} opens, sign in to roblox there`);
    if (!d.ok && now.browser.ready === false) bss.openSettings('accounts', '#cookieVal');
  };

  // what the script asks in the games ---------------------------------------------------------------------------------
  let question = null;
  bss.drawAsks = list => {
    const asking = list.filter(a => a.consent && a.consent.text), first = asking[0];
    const same = first ? asking.filter(a => a.consent.version === first.consent.version && a.consent.text === first.consent.text) : [];
    question = first ? { version: first.consent.version, slots: same.map(a => a.slot) } : null;
    show($('#consent'), !!first);
    if (first) {
      text($('#consentText'), first.consent.text);
      const box = $('#consentWho div'), was = (box.querySelector('input:checked') || {}).value;
      const one = (value, words, on) => { const i = el('input', { type: 'radio', name: 'who', value }); i.checked = on; return el('label', {}, i, el('span', {}, words)); };
      if (fill(box, same.map(a => [a.slot, called(a)]), () => [...same.map((a, i) => one(a.slot, 'only ' + called(a), !i)),
        same.length > 1 && one('all', `${same.length === 2 ? 'both' : 'all ' + same.length} that ask this: ${same.map(called).join(', ')}`, false)])) {
        const again = [...box.querySelectorAll('input')].find(i => i.value === was);
        if (again) again.checked = true;
      }
    }
    const due = list.filter(a => a.login && (a.login.state === 'waits' || a.login.window)), t = Date.now() / 1000;
    const ready = l => l.state === 'waits' && /^https:\/\/beeswarm67\.sbs\//.test(l.link || ''), left = l => Math.max(1, Math.round((l.ends - t) / 60));
    show($('#logins'), due.length > 0);
    fill($('#logins'), due.map(a => [a.slot, called(a), ready(a.login) && [a.login.link, a.login.code, left(a.login)]]), () => due.map(a => {
      const l = a.login, code = String(l.code || '');
      return el('div', { class: 'line' },
        el('div', {}, el('b', { class: 'exact' }, called(a)), el('p', { class: 'dim' }, ready(l) ? `opens a new tab. log in there and press connect only when it shows the same letters as here. good for ${left(l)} min`
          : 'opens a new tab of your browser. you log in there yourself, then the game goes on alone')),
        el('div', { class: 'row' }, ready(l) ? [el('span', { class: 'code', role: 'img', 'aria-label': 'the letters ' + [...code].join(' ') }, code), page(l.link, 'log in with discord', 'button'),
          button('get a new link', { login: a.slot, only: 1 }, 'press')] : button('log in with discord', { login: a.slot }, 'button')));
    }));
    show($('#ask'), asking.length + due.length > 0);
    text($('#askTitle'), asking.length ? 'bss asks you something before it starts' : due.length > 1 ? 'log the script in, once for each account' : 'log the script in');
    return asking.length + due.length > 0;
  };
  async function answer(yes, btn) {
    if (!question) return;
    const who = ($('#consentWho input:checked') || {}).value, q = question;
    await post('/api/consent', { slots: who === 'all' ? q.slots : [Number(who)], version: q.version, yes }, btn, yes ? 'the game goes on' : 'bss stays closed there and kept nothing');
  }
  $('#consentYes').onclick = e => answer(true, e.currentTarget);
  $('#consentNo').onclick = e => answer(false, e.currentTarget);
  const loginOf = (o, slot) => ((o.accounts || []).find(a => a.slot === slot) || {}).login || {};
  $('#logins').onclick = async e => {
    const b = e.target.closest('button'); if (!b || b.disabled) return;
    const slot = Number(b.dataset.login), old = loginOf(now.seen || {}, slot).link;
    b.disabled = true;
    // the tab has to open with the press itself, later the browser would block it
    const tab = b.dataset.only ? null : window.open('about:blank', '_blank');
    if (tab) { tab.opener = null; tab.document.title = 'one moment'; tab.document.body.textContent = 'one moment, the game is getting your link…'; }
    const d = await ask('/api/login-link', { slot });
    let link = '';
    for (let i = 0; d.ok && !link && i < 20; i++) {
      await new Promise(r => setTimeout(r, 1000));
      const l = loginOf(await ask('/api/look'), slot);
      if (l.state === 'waits' && l.link !== old) link = l.link;
    }
    b.disabled = false;
    if (tab && link) tab.location.replace(link); else if (tab) tab.close();
    if (!link) toast(d.ok ? `the game sent no link. press "copy the link" in its own window${stacks() ? '' : ' on the phone'}` : d.error, true);
    bss.loop();
  };

  // the phone's screen, only when somebody wants to see it
  const snap = bss.snap = () => { if ($('#screenCard').open && !stacks()) $('#screen').src = '/api/screenshot.png?t=' + Date.now(); };
  $('#screen').onerror = $('#screen').onload = e => { const fine = e.type === 'load'; show($('#screen'), fine); show($('#noScreen'), !fine); };
  $('#snapBtn').onclick = snap;
  $('#screenCard').ontoggle = snap;
}
