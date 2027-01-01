'use strict';
// everything that is set once: each row says how it is set now, and opens in place
{
  const { $, el, text, show, flip, isOn, plural, clock, button, page, options, fill, toast, ask, post, sure, copy, goTo, now, stacks, rows, inUse, called, byHand, firstSlot } = bss;
  const NAME = { stacks: 'bluestacks', phone: 'ugphone' };
  const value = (id, words) => text($(`#set-${id} .value`), words);

  // opens one row, and jumps to a thing in it
  bss.openSettings = (id, at) => {
    location.hash = '#/settings/' + id;
    bss.route();
    if (at) requestAnimationFrame(() => {
      const n = $(at); if (!n) return;
      for (let d = n.closest('details'); d; d = d.parentElement.closest('details')) d.open = true;
      goTo(n.matches('details') ? at + ' summary' : at);
    });
  };

  // where the games run ------------------------------------------------------------------------------------------------
  const other = () => stacks() ? 'phone' : 'stacks';
  $('#changeWay').onclick = () => {
    const to = NAME[other()], from = NAME[now.way], known = bss.checked && bss.checked.other_ready;
    text($('#changeTitle'), `change to ${to}?`);
    $('#changeWords').replaceChildren(...[
      `this page then shows only what belongs to ${to}. ${from} keeps its settings here, so you can change back the same way.`,
      stacks() ? 'games that are open in bluestacks stay open. but nobody brings them back when they stop: that part works only while bluestacks is chosen.'
        : 'games that are open on the phone go on, and the phone looks after them by itself.',
      known ? `${to} was set up here before, so it goes on at once.`
        : stacks() ? 'new to set up: the address of your cloud phone, the copies of roblox on it, and signing every account in. this page goes through it with you.'
          : 'new to set up: one switch in bluestacks, delta in every window, and signing every account in there. this page goes through it with you.',
      now.look && now.look.public && `beeswarm67.sbs shows you its pages for ${to} from then on, too.`].filter(Boolean).map(x => el('li', {}, x)));
    text($('#changeYes'), `yes, change to ${to}`); text($('#changeNo'), `stay with ${from}`);
    $('#change').showModal();
  };
  $('#changeNo').onclick = () => $('#change').close();
  $('#changeYes').onclick = async e => {
    if ((await post('/api/way', { way: other(), change: true }, e.currentTarget, null)).ok) { location.hash = '#/'; location.reload(); } // nothing of the other one stays on the page
    else $('#change').close();
  };
  $('#tellSite').onclick = e => post('/api/way', { way: now.way, change: true }, e.currentTarget, 'the site knows it now');

  // the link of a private server, everywhere the same: it says at once whether it is one
  let servers = '';
  bss.linkForm = (form, save, cls, body) => {
    const input = el('input', { class: 'wide', type: 'password', autocomplete: 'off', 'aria-label': 'link of the private server', placeholder: 'https://www.roblox.com/share?code=…' });
    const said = el('p', { class: 'said', role: 'status' }), go = el('button', { class: cls }, save);
    form.replaceChildren(input, go, said, el('details', { class: 'hand' }, el('summary', {}, 'where do i get the link?'), el('div', {}, el('ol', { class: 'path' },
      el('li', {}, 'open ', servers ? page(servers, 'your servers on roblox') : 'your servers on roblox', ' and look on the tab "servers"'), el('li', {}, 'press the three dots at your private server, then configure'), el('li', {}, 'copy its link there and paste it here')))));
    let wait, n = 0;
    const tell = (v, how) => { text(said, v); said.className = 'said ' + (how || ''); };
    input.oninput = () => {
      clearTimeout(wait);
      const mine = ++n;
      if (!input.value.trim()) { tell(''); return; }
      wait = setTimeout(async () => {
        const d = await ask('/api/link-check', { link: input.value });
        if (mine === n && d.words) tell(d.words, d.fine ? 'good' : 'wrong');
      }, 250);
    };
    form.onsubmit = async e => {
      e.preventDefault();
      clearTimeout(wait); n++;
      if (!input.value.trim()) { tell('paste the link first', 'wrong'); input.focus(); return; }
      const d = await post('/api/account', body(input.value), go, 'the link is saved', true);
      if (d.ok) { input.value = ''; tell('saved. a game that is open goes there when you press "join the server again"', 'good'); bss.guide(); }
      else tell(d.error, 'wrong');
    };
  };

  // the accounts -------------------------------------------------------------------------------------------------------
  const boxes = new Map();
  function makeBox(slot) {
    const n = $('#accountSet').content.firstElementChild.cloneNode(true), q = s => n.querySelector(s);
    n.id = 'acc' + slot;
    n.addEventListener('click', e => {
      const b = e.target.closest('button'), d = b && b.dataset;
      if (!b) return;
      if (d.act === 'restart' && sure(b, 'really? it may want a key')) post('/api/control', { action: 'launch', account: slot, force: true }, b, 'it is opening. a grey window for half a minute is normal');
      if (d.signin && sure(b, 'really? this one leaves')) bss.signIn(slot, true, b);
      if (d.share) post('/api/account', { slot, vipLink: '' }, b, 'it joins the others again');
      if (b.classList.contains('switch')) post('/api/account', { slot, enabled: !isOn(b) }, b, isOn(b) ? 'it is left alone now' : 'it is looked after');
    });
    q('.setrole').onchange = e => post('/api/account', { slot, role: e.target.value }, e.target, 'saved');
    bss.linkForm(q('.linkform'), 'use it only here', 'act', v => ({ slot, vipLink: v }));
    boxes.set(slot, n);
    return n;
  }
  function drawAccounts(o) {
    const used = o.accounts.filter(a => inUse(a) && !bss.shut(a));
    for (const [slot, n] of boxes) if (!used.some(a => a.slot === slot)) n.remove();
    used.forEach((a, i) => {
      const n = boxes.get(a.slot) || makeBox(a.slot), q = s => n.querySelector(s);
      if ($('#accountSets').children[i] !== n) $('#accountSets').insertBefore(n, $('#accountSets').children[i] || null);
      text(q('.name'), called(a)); text(q('.role'), [a.role || 'alt', !a.enabled && 'left alone', a.vip_own && 'a server of its own'].filter(Boolean).join(', '));
      flip(q('.switch'), !!a.enabled);
      text(q('.ownwords'), a.vip_own ? `it joins its own server, the one that ends with ${a.vip_end || '…'}` : 'only when this account shall not play with the others');
      show(q('[data-share]'), !!a.vip_own); show(q('.anew'), !byHand());
      if (document.activeElement !== q('.setrole')) q('.setrole').value = a.role || 'alt';
    });
    show($('#noAccounts'), !used.length);
    const has = !!o.vip_end || o.vip_end == null && o.accounts.some(a => a.has_vip), own = used.filter(a => a.vip_own).map(called);
    text($('#serverWords'), (has ? 'all accounts join ' + (o.vip_end ? 'the server whose link ends with ' + o.vip_end : 'it') : 'one link, and all accounts play together there. without it they join public servers')
      + (own.length ? `. ${own.join(', ')} ${own.length > 1 ? 'have links of their own' : 'has a link of its own'}` : ''));
    show($('#serverNone'), !!o.vip_end);
    show($('#cookieLine'), !byHand());
    value('accounts', [plural(used.length || 0, 'account', 'accounts').replace(/^0 account$/, 'nobody yet'), has ? 'one server' : 'public servers'].join(', '));
    const list = o.accounts.map(a => [a.slot, inUse(a) ? called(a) : a.stack ? a.stack.name : 'slot ' + a.slot]);
    for (const s of document.querySelectorAll('.slots')) { const was = s.value; if (fill(s, list, () => options(list, was)) && !s.value && s.options.length) s.selectedIndex = 0; }
  }
  bss.linkForm($('#globalVipForm'), 'use it for all accounts', 'button', v => ({ slot: firstSlot(), globalVipLink: v }));
  $('#serverNone').onclick = e => { if (sure(e.currentTarget, 'really? press again to take it away')) post('/api/account', { slot: firstSlot(), globalVipLink: '' }, e.currentTarget, 'they join public servers from now on'); };
  $('#cookieForm').onsubmit = async e => {
    e.preventDefault();
    if (!$('#cookieVal').value.trim()) { toast('paste the cookie first', true); return; }
    const r = await post('/api/paste-cookie', { slot: Number($('#cookieSlot').value), cookie: $('#cookieVal').value }, e.submitter, 'signed in');
    if (r.ok) $('#cookieVal').value = '';
  };

  // delta's key --------------------------------------------------------------------------------------------------------
  let keyTimer, keyWas = false, got = {};
  const keyBusy = busy => { $('#grabKey').disabled = $('#enterKey').disabled = !!busy; };
  function drawKey(d) {
    const link = /^https:\/\//.test(d.link || '') ? d.link : '';
    show($('#keylinkOut'), !!link);
    fill($('#keyOpen'), link, () => link ? page(link, 'open ' + new URL(link).host + ' in a new tab', 'button') : []);
    $('#keyCopy').onclick = () => copy(link);
    keyBusy(d.busy);
    const st = $('#keyStatus');
    st.classList.toggle('wrong', d.ok === false && !d.away);
    text(st, d.away || d.closed ? '' : d.busy ? (d.step || 'working') + '…' : d.error || d.step || '');
    if (keyWas && !d.busy && !d.closed) {
      toast(d.error || d.step || 'done', d.ok === false);
      if (d.ok && d.kind === 'enter') $('#keyVal').value = '';
      bss.snap(); bss.loop();
    }
    keyWas = !!d.busy || (keyWas && !!d.closed);
  }
  const pollKey = bss.pollKey = async () => {
    clearTimeout(keyTimer);
    const d = await ask('/api/delta-key');
    clearTimeout(keyTimer);
    drawKey(d);
    if (d.busy || keyWas) keyTimer = setTimeout(pollKey, d.closed ? 4000 : 1000);
  };
  bss.keyAtWork = () => keyWas || got.busy;
  async function startKey(kind, key) {
    keyBusy(true);
    const d = await ask('/api/delta-key', { kind, key, slot: Number($('#keySlot').value) });
    if (d.ok) keyWas = true; else toast(d.error || 'something went wrong', true);
    pollKey();
  }
  $('#grabKey').onclick = () => startKey('link');
  $('#keyForm').onsubmit = e => {
    e.preventDefault();
    const key = $('#keyVal').value.trim();
    if (key) startKey('enter', key); else toast('paste the key first', true);
  };
  // the key by one press: how far it is stands here and on the main page
  bss.drawGet = d => {
    if (d.busy === undefined) return;
    for (const [get, stop, st] of [['#getKey', '#stopKey', '#getStatus'], ['#needGet', '#needStop', '#needStatus']]) {
      show($(stop), !!d.busy); show($(get), !d.busy);
      $(st).classList.toggle('wrong', d.ok === false && !d.busy);
      text($(st), d.busy ? d.step + '…' : d.error || d.step || '');
    }
    flip($('#keyItself'), d.itself);
    value('key', d.itself ? 'its page opens by itself' : 'only when you press');
    if (got.n != null && d.n > got.n) {
      toast(d.error || d.step, !d.ok);
      if (!d.ok) $('#keyHand').open = true;
      bss.snap(); pollKey();
    }
    got = d;
  };
  bss.getKey = () => {
    const asks = rows().find(a => a.needs_key);
    return post('/api/get-key', { slot: asks ? asks.slot : Number($('#keySlot').value) }, null, "delta's page opens in a moment");
  };
  $('#getKey').onclick = () => post('/api/get-key', { slot: Number($('#keySlot').value) }, null, "delta's page opens in a moment");
  $('#needGet').onclick = bss.getKey;
  $('#needStop').onclick = $('#stopKey').onclick = e => post('/api/get-key', { stop: true }, e.currentTarget, 'stopped');
  $('#needHand').onclick = () => bss.openSettings('key', '#keyVal');
  $('#keyItself').onclick = e => post('/api/get-key', { itself: !isOn(e.currentTarget) }, e.currentTarget, isOn(e.currentTarget) ? 'it waits for your press' : 'it opens by itself');

  // discord pings -----------------------------------------------------------------------------------------------------
  function drawPings(d) {
    if (!d || d.on === undefined) return;
    flip($('#alertOn'), d.on);
    value('pings', d.on ? 'on' : 'off');
    $('#alertHook').placeholder = d.has_webhook ? 'webhook saved, paste to change it' : 'discord webhook link';
    if (document.activeElement !== $('#alertUser') && !$('#alertUser').dataset.typed) $('#alertUser').value = d.user || '';
    const st = $('#alertStatus');
    st.classList.toggle('wrong', !!d.error_text);
    text(st, d.error_text || (d.on ? 'on. it writes to you every 5 minutes while a game is down' + (d.last ? ', last message ' + clock(d.last).slice(0, 5) : '')
      : d.has_webhook ? 'off, the webhook is saved' : 'writes to you on discord every 5 minutes while a game is down'));
  }
  const loadPings = bss.loadPings = async () => { drawPings(await ask('/api/alerts')); };
  $('#alertUser').oninput = e => { e.target.dataset.typed = '1'; };
  $('#alertForm').onsubmit = async e => {
    e.preventDefault();
    const hook = $('#alertHook').value.trim(), body = { user: $('#alertUser').value.trim(), on: true };
    if (hook) body.webhook = hook;
    const d = await post('/api/alerts', body, e.submitter, 'saved');
    if (d.ok) { $('#alertHook').value = ''; delete $('#alertUser').dataset.typed; }
    drawPings(d);
  };
  $('#alertOn').onclick = async e => drawPings(await post('/api/alerts', { on: !isOn(e.currentTarget) }, e.currentTarget, isOn(e.currentTarget) ? 'pings are off' : 'pings are on'));
  $('#alertTest').onclick = async e => { await post('/api/alerts', { test: true }, e.currentTarget, 'sent, look at discord'); loadPings(); };

  // the phone, or the windows of bluestacks ----------------------------------------------------------------------------
  $('#optimize').onclick = e => post('/api/control', { action: 'optimize' }, e.currentTarget, 'the phone is set for games');
  $('#restore').onclick = e => { if (sure(e.currentTarget, 'really? games lose their windows')) post('/api/control', { action: 'restore' }, e.currentTarget, 'the settings are as they were before'); };
  $('#otherPhone').onclick = async e => { if (sure(e.currentTarget, 'really forget this one?')) { await post('/api/phone', { forget: true }, e.currentTarget, 'forgotten'); location.hash = '#/'; bss.guide(true); } };
  $('#makeCopies').onclick = e => { if (sure(e.currentTarget, 'really? open games close')) bss.setUp({ kind: 'copies', copies: Number($('#copyCount').value), from_pc: bss.hasDelta() }, e.currentTarget); };
  $('#copyCount').append(...options([1, 2, 3, 4, 5, 6, 7, 8].map(n => [n, plural(n, 'copy', 'copies')]), 1));
  $('#windowList').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.show) post('/api/window', { do: 'show', slot: Number(b.dataset.show) }, b);
    if (b.dataset.open) post('/api/window', { do: 'open', slot: Number(b.dataset.open) }, b);
    if (b.dataset.drop && sure(b, 'really take it off?')) post('/api/window', { do: 'drop', slot: Number(b.dataset.drop) }, b, 'it is off this page. in bluestacks nothing changed').then(() => bss.guide());
  };
  $('#startDaemon').onclick = e => { if (now.misses || sure(e.currentTarget, 'it runs. really again?')) bss.startPart(e.currentTarget); };
  $('#setupAgain').onclick = e => { if (sure(e.currentTarget, 'really? takes a few minutes')) bss.setUp(stacks() ? { kind: 'stack_setup', from_pc: bss.hasDelta() } : { kind: 'setup' }, e.currentTarget); };

  // the browser -------------------------------------------------------------------------------------------------------
  $('#browserPick').onchange = async e => { if ((await post('/api/browser', { browser: e.target.value }, e.target, 'using ' + e.target.value)).ok) bss.guide(true); };
  function cookieSteps(name) {
    const fox = /firefox|librewolf|waterfox|zen/.test(name || '');
    return [`open roblox.com in ${name || 'your browser'} and sign in with the account`, `press f12, then open ${fox ? 'storage' : 'application'} at the top of the panel`, 'on the left: cookies, then https://www.roblox.com',
      ['click ', el('span', { class: 'exact' }, '.ROBLOSECURITY'), ', copy its whole value and paste it here'], "don't sign out there afterwards, that ends the login on the phone too. close the tab instead",
      'this cookie is your login: paste it nowhere else, and give it to nobody'].map(x => el('li', {}, x));
  }
  // what /api/setup-check knows, for the rows here
  bss.drawChecked = g => {
    bss.checked = g;
    if (servers !== g.servers_page) { servers = g.servers_page; document.querySelectorAll('.linkform summary + div li:first-child').forEach(li => li.replaceChildren('open ', page(servers, 'your servers on roblox'), ' and look on the tab "servers"')); }
    const b = g.browser, list = b.choices || [], at = list.find(x => x.selected), pick = $('#browserPick');
    if (document.activeElement !== pick) fill(pick, list, () => options(list.map(x => [x.name, x.name + (x.default ? ' (your default)' : '')]), at && at.name));
    show(pick, list.length > 0);
    value('browser', at ? at.name : b.default || 'none found');
    text($('#signWhy'), b.ready ? "the other way, for when the sign-in window doesn't work" : b.why);
    fill($('#cookieHow'), b.name || b.default, () => cookieSteps(b.name || b.default));
    if (now.seen && !$('#copyCount').dataset.set) { $('#copyCount').value = String(Math.min(8, Math.max(rows().filter(inUse).length, Math.min(g.room || 1, 4)))); $('#copyCount').dataset.set = '1'; }
    fill($('#windowList'), g.windows, () => g.windows.map(w => el('div', { class: 'line' }, el('div', {}, el('b', { class: 'exact' }, w.name), el('p', { class: 'dim' }, w.who ? el('span', { class: 'exact' }, w.who + ' plays in it. ') : 'nobody was seen playing in it yet. ', w.on ? w.ready ? 'open, bss is in it' : 'open, delta and bss are missing in it' : 'closed')),
      el('div', { class: 'row' }, !w.on && button('start it', { open: w.slot }), w.on && button('show me', { show: w.slot }, 'press'), !w.on && button('take it off this page', { drop: w.slot }, 'press')))));
    value('windows', plural(g.windows.length || 0, 'window', 'windows').replace(/^0 window$/, 'none yet'));
    value('phone', g.phone.name || 'none yet');
  };

  // updates, and who is logged in --------------------------------------------------------------------------------------
  let news = {}, waiting = false;
  function drawNews() {
    if (!news.version) return;
    const busy = news.busy || waiting;
    value('update', news.restart ? 'start it again' : news.new ? `${news.newest} is out` : news.version);
    // in place already: another window of the helper has done it, or somebody with the zip. then only the restart is missing
    const placed = !!news.restart && !busy, out = !!news.new && !placed, go = $('#updateGo');
    show($('#news'), out || placed || busy);
    fill($('#newsWords'), [news.newest, news.notes, news.soon, busy, placed], () => busy ? 'installing it. this page is gone for a few seconds, the games go on' : placed ? 'another version of the helper is in place. it only has to start again'
      : [el('b', {}, `${news.newest} of the helper is out. `), (news.notes || []).join('. '), news.soon && '. it goes in by itself at a quiet moment']);
    for (const b of [$('#newsGo'), go]) { show(b, placed || out && news.ready); if (!b.dataset.sure) text(b, placed ? 'start it again' : news.soon ? 'install it now' : 'install it'); }
    show($('#updateLine'), !news.own && !news.why); flip($('#updateItself'), !!news.itself);
    text($('#updateWords'), busy ? 'at work…' : placed ? 'another version is in place. the helper only has to start again' : news.error || (news.new ? `you have ${news.version}, ${news.newest} is out` : news.newest ? `${news.version} is the newest` : `you have ${news.version}`));
    $('#updateWords').classList.toggle('wrong', !!news.error && !busy && !placed);
    fill($('#updateNotes'), out && news.notes, () => out ? (news.notes || []).map(x => el('li', {}, x)) : []);
    fill($('#updateWhy'), [news.why, out], () => news.why ? [news.why + '. ', out && page(news.download, 'the zip is on github')] : []);
    show($('#updateLook'), !busy && !placed); show($('#updateBack'), !busy && !placed && !!news.before && !(out && news.before === news.newest));
    if (news.before && !$('#updateBack').dataset.sure) text($('#updateBack'), `go back to the one before, ${news.before}`);
  }
  const loadNews = bss.loadNews = async () => {
    const d = await ask('/api/update');
    if (d.version) { news = d; drawNews(); }
    return news;
  };
  bss.news = () => news;
  async function change(what, btn) {
    waiting = true;
    const d = await post('/api/update', { do: what }, btn, null);
    for (let n = d; d.ok && !n.closed;) {
      drawNews();
      if (!n.busy && !n.restart) { toast(n.error || 'nothing was changed', true); break; } // else the helper starts again by itself, and this page with it
      await new Promise(r => setTimeout(r, 1000));
      n = await loadNews();
    }
    waiting = false; drawNews();
  }
  $('#newsGo').onclick = $('#updateGo').onclick = e => news.restart ? post('/api/restart', {}, e.currentTarget, 'it starts again, a few seconds') : change('apply', e.currentTarget);
  $('#updateItself').onclick = async e => { const on = !isOn(e.currentTarget), d = await post('/api/update', { do: 'itself', on }, e.currentTarget, on ? 'new versions go in by themselves' : 'new versions wait for your press'); if (d.ok) { news = d; drawNews(); } };
  // somebody types something: no new version goes in now
  let typed = 0;
  addEventListener('input', () => { if (Date.now() - typed > 30000) { typed = Date.now(); post('/api/here', {}, null, null, true); } });
  $('#updateBack').onclick = e => { if (sure(e.currentTarget, 'really? the one before comes back')) change('back', e.currentTarget); };
  $('#updateLook').onclick = async e => { const d = await post('/api/update', { do: 'check' }, e.currentTarget, null); if (d.ok) { news = d; drawNews(); toast(d.error || (d.new ? `${d.newest} is out` : 'you have the newest'), !!d.error); } };
  $('#restart').onclick = e => { if (sure(e.currentTarget, 'really? the games stay open')) post('/api/restart', {}, e.currentTarget, 'it starts again, a few seconds'); };
  $('#logout').onclick = e => { if (sure(e.currentTarget, 'really log out?')) post('/api/login', { do: 'logout' }, e.currentTarget, 'logged out. open games go on'); };
  $('#olderGo').onclick = e => bss.setUp({ kind: 'stack_setup', from_pc: true }, e.currentTarget);
  $('#behindGo').onclick = e => bss.setUp({ kind: 'setup' }, e.currentTarget);

  bss.drawSettings = o => {
    const me = now.me;
    value('way', NAME[now.way]);
    text($('#wayNow'), stacks() ? 'your games run in bluestacks, on this pc. every account has a window of its own' : 'your games run on ugphone, in the cloud. every account has a copy of roblox of its own there');
    show($('#set-start'), !!(o.shortcut || o.tray)); show($('#shortcutGo'), o.shortcut !== 'yes'); show($('#shortcutWords').closest('.line'), !!o.shortcut);
    value('start', [o.shortcut === 'yes' ? 'on the desktop' : o.shortcut && 'no shortcut yet', o.tray && o.tray.windows && 'with windows'].filter(Boolean).join(', '));
    if (o.shortcut) text($('#shortcutWords'), o.shortcut === 'yes' ? 'it is on your desktop, "bss helper". a double click starts the helper' : 'puts "bss helper" on your desktop. a double click starts the helper then');
    const differs = !!me.site_way && me.site_way !== NAME[now.way];
    show($('#siteWay'), differs);
    if (differs) text($('#siteWords'), `on beeswarm67.sbs you said ${me.site_way === 'pc' ? 'that you play with an executor on the pc' : me.site_way}, so its pages show you that`);
    value('login', me.needed ? me.person || 'logged in' : 'not needed');
    show($('#logout'), me.needed);
    text($('#loginWords'), me.state === 'resting' ? "beeswarm67.sbs doesn't answer right now. the helper goes on without it, for a day at most" : `logged in with discord as ${me.person || 'somebody'}`);
    if (o.accounts) drawAccounts(o);
    const log = (o.log || []).slice().reverse();
    fill($('#log'), log, () => log.map(r => el('li', {}, el('time', {}, clock(r.utc).slice(0, 8)), el('b', {}, r.who), el('span', {}, r.what))));
    show($('#noLog'), !log.length);
    value('log', log.length ? clock(log[0].utc).slice(0, 5) : 'nothing yet');
    drawNews();
  };
  setInterval(() => { if (!document.hidden && now.seen && !now.misses) { loadPings(); if (!keyWas) pollKey(); } }, 30000);
  setInterval(() => { if (!document.hidden) loadNews(); }, 600000);
}
