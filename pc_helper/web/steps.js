'use strict';
// the first steps, one after the other, and what one press sets up
{
  const { $, el, text, show, plural, button, page, options, fill, toast, ask, post, sure, copy, goTo, now, stacks, rows, inUse, firstSlot, calm } = bss;

  const JOBS = { setup: ['setting the phone up', 'the phone is set up'], refresh: ["renewing the phone's part, the games go on", "the phone's part is new"], copies: ['making the copies of roblox', 'the copies are made'],
                 adb: ['getting adb', 'adb is there'], stack_setup: ['setting up bluestacks', 'bluestacks is set up'],
                 renew: ['putting the new delta in', 'the new delta is in'] };
  let mine = false, jobTimer, delta = {}, deltaAt = 0; // mine: it was seen at work here, so its end is news
  bss.working = () => mine;
  bss.hasDelta = () => !!delta.file;
  bss.delta = () => delta; // file: the one in the downloads of this pc. older: the windows of bluestacks where it would be something new
  bss.setUp = async (what, btn) => {
    if (!(await post('/api/phone-setup', what, btn, 'it begins')).ok) return;
    await pollJob();
    location.hash = '#/';
    $('#job').scrollIntoView({ block: 'nearest', behavior: calm.matches ? 'auto' : 'smooth' });
  };
  const pollJob = bss.pollJob = async () => {
    clearTimeout(jobTimer);
    const d = await ask('/api/phone-setup'), j = d.job;
    clearTimeout(jobTimer);
    if (j && j.kind) {
      const over = !j.busy && mine, box = $('#jobLines'), low = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
      if (j.busy) { if (!mine) { mine = true; guide(); } show($('#job'), true); }
      text($('#jobTitle'), j.busy ? JOBS[j.kind][0] : j.ok ? JOBS[j.kind][1] : "that didn't work");
      text($('#jobCount'), j.busy && j.of ? `step ${Math.min(Math.max(1, j.n), j.of)} of ${j.of}` : '');
      text($('#jobStep'), j.busy ? j.step : j.error || 'go on with the next step'); $('#jobStep').classList.toggle('wrong', !!j.error);
      $('#jobBar').style.transform = `scaleX(${j.busy ? j.of ? Math.max(.03, (Math.max(0, j.n - 1) + (j.pct || 0) / 100) / j.of) : .03 : j.ok ? 1 : 0})`;
      text($('#jobHint'), j.hint); show($('#jobHint'), !!j.hint);
      show($('#jobClose'), !j.busy);
      if (fill(box, j.lines, () => j.lines.map(l => el('li', { class: l.ours && 'ours' }, l.text))) && low) box.scrollTop = box.scrollHeight;
      show($('#jobMore'), j.lines.length > 0);
      if (over) {
        mine = false;
        toast(j.ok ? JOBS[j.kind][1] : "that didn't work, the page says why", !j.ok);
        bss.loop(); guide(true);
        if (j.ok) setTimeout(() => { if (!mine) show($('#job'), false); }, 6000);
      }
    }
    if (mine) jobTimer = setTimeout(pollJob, d.closed ? 4000 : 1000);
  };
  $('#jobClose').onclick = () => show($('#job'), false);
  bss.findDelta = async () => {
    if (Date.now() - deltaAt < 3000) return;
    deltaAt = Date.now();
    const d = await ask('/api/delta-apk');
    if (!d.ok) return;
    delta = d;
    text($('#copyWords'), 'for more accounts, or after a new version of delta. the accounts in them stay signed in. ' + (d.file ? `it takes ${d.file.name} from this pc's downloads` : "it takes the delta among the phone's downloads"));
  };
  bss.startPart = async btn => {
    toast(stacks() ? 'one moment' : 'starting it. the phone may ask something on its screen');
    const d = await post('/api/daemon-start', {}, btn, stacks() ? 'the helper looks after them anew' : 'the phone part runs');
    guide();
    return d;
  };

  const row = (...parts) => el('div', { class: 'row' }, parts), note = (...words) => el('p', { class: 'dim' }, words);
  // one button for every android bluestacks has, with who plays in it. with a single one there is nothing to choose
  const windowsOf = g => {
    const all = [...(g.windows || []).map(w => ({ ...w, data: { window: 1, slot: w.slot } })), ...(g.windows_new || []).map(w => ({ ...w, data: { window: w.id } }))];
    if (all.length < 2) return [button('start bluestacks', { window: 1 }, 'button')];
    return all.map((w, i) => button(`start ${w.name}${w.who ? `, ${w.who} plays there` : ''}`, w.data, i ? 'act' : 'button'));
  };
  const path = (...lines) => el('ol', { class: 'path' }, lines.filter(Boolean).map(x => el('li', {}, x)));
  const fold = (name, ...inside) => el('details', { class: 'hand' }, el('summary', {}, name), el('div', {}, inside));
  const line = words => [el('code', { class: 'line-of' }, words), button('copy the line', { copy: words })];
  const copies = at => { const s = el('select', { 'data-count': 1, 'aria-label': 'how many copies' }, options([1, 2, 3, 4, 5, 6, 7, 8].map(x => [x, plural(x, 'copy', 'copies')]), at)); return s; };
  const spoiled = () => delta.wrong && el('p', { class: 'wrong' }, delta.wrong);
  const getDelta = () => path("open delta's page. delta is the executor for android: a roblox that can run scripts", 'download the one for android there', 'the helper sees it in the downloads of this pc, and this step goes on by itself');
  const STATE = { done: 'done', yours: 'your turn', waits: 'waiting' };
  let plan = null, planFor = '', planned = 0;
  // what the step that is open offers. every one of them returns the parts of it
  const CONTROLS = {
    adb: g => [row(button('get adb for this pc', { setup: 'adb' }, 'button')),
      note("this fetches google's platform-tools with winget, the installer that windows brings. pressing it accepts google's terms, ", page(g.install.adb_page, 'they stand on their page'), '. when windows asks whether that is all right, press yes. this step is done by itself then'),
      fold('i do it by hand', path('press the windows key on your keyboard, type powershell and press enter. a window for typing opens', ['copy this line, paste it there with a right click, and press enter', line(g.install.adb)],
        'when it asks something, type y and press enter', 'when it is through, close that window. this page sees by itself that adb is there'),
        el('p', { class: 'dim' }, 'it says that it knows no winget? get the zip for windows from ', page(g.install.adb_page, "google's page"), ', unpack it, and put the folder platform-tools beside run_pc_helper'))],
    'get-stacks': g => [path('open the page of bluestacks and download bluestacks 5 there', 'open the file you got, it installs bluestacks', 'start bluestacks once, until you see its home screen. this page sees it by itself then'),
      row(page(g.install.stacks_page, 'open the page of bluestacks', 'button')), note('it was tried with android 9, which is called pie there. newer ones are not tested')],
    'stacks-adb': () => [path('open bluestacks', 'press the gear, that is its settings', 'open "advanced"', 'switch on "android debug bridge" and save'),
      note('this goes on by itself as soon as it is on. it lets a program on this pc talk to bluestacks, nobody from outside')],
    'open-stacks': g => [row(...windowsOf(g)), note('its window opens, and after about half a minute this goes on by itself. you can start it yourself just as well')],
    connect(g) {
      const p = g.phone, others = p.devices.length > 1 || p.state === 'gone' ? p.devices : [], over = /:\d+$/.test(p.picked || '');
      if (p.state === 'unauthorized') return [path('look at the screen of the phone. for a cloud phone open it in its app', 'it asks: allow usb debugging? tick "always allow from this computer" and press allow', 'nothing else, this goes on by itself then'),
        row(button('no question there? ask once more', { again: 1 }), button('use another phone', { forget: 1 }, 'press'))];
      return [p.picked && row(button(over ? 'connect again' : 'look again', { again: 1 }, 'button')), others.length > 0 && row(others.map(d => { const b = button(`use ${(d.model || 'this device').replace(/_/g, ' ')} `, { pick: d.serial }); b.append(el('span', { class: 'dim' }, d.serial)); return b; })),
        el('form', { 'data-form': 'address' }, el('input', { class: 'wide', type: 'text', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', 'aria-label': 'adb address of the phone', placeholder: '192.168.1.20:5555' }), el('button', { class: p.picked ? 'act' : 'button' }, 'connect')),
        fold('where do i find the address?', el('h3', {}, 'a cloud phone from ugphone'), path('open the settings of your ugphone in its app', 'switch on root and adb there', 'now it shows an address for adb: a few numbers with a colon. copy all of it, the number behind the colon too', 'paste it here and press connect'),
          el('h3', {}, 'a phone of your own'), path('it needs root (magisk or kernelsu) and android 7 or newer', ['switch on usb debugging in its developer options. android hides those at first, ', page('https://developer.android.com/tools/adb', "google's page"), ' says how they come up, under "enable adb debugging on your device"'],
            'plug it into this pc with its cable', 'the phone asks: allow usb debugging? tick "always allow from this computer" and press allow. nothing has to be typed here then')),
        p.picked && row(button('forget this one and use another', { forget: 1 }, 'press'))];
    },
    setup: g => [!plan ? note('one moment, looking what the phone needs…') : !plan.ready ? note(plan.error || 'the phone gives no answer over adb')
      : plan.termux && !g.first ? [row(button('start it', { start: 1 }, 'button'), button('set it up again', { setup: 'setup' })), note('starting takes a few seconds. set it up again only when that is not enough: it fetches the tools anew, some minutes')]
        : [row(button('set it up', { setup: 'setup' }, 'button'), plan.termux && button('it was set up before, only start it', { start: 1 })), note('look at the screen of the phone meanwhile: when it asks for root or for files, allow it. ' + plan.words), plan.check && el('p', { class: 'dim small' }, plan.check)],
      fold('i do it by hand', path(['on the phone open ', page('https://github.com/termux/termux-app/releases', "termux' page on github"), ' and get the newest apk under "assets". nearly every phone takes the one that ends with arm64-v8a.apk'], 'install it and open it. a black page for typing comes', ['hold a finger on it, paste this line and press enter', line(g.install.line)]), note('it takes a few minutes and asks for root and for files, allow both. this page sees by itself when it is done')), row(button('this is the wrong phone', { forget: 1 }, 'press'))].flat(),
    start: () => [row(button('start the phone part', { start: 1 }, 'button'), button('use another phone', { forget: 1 })), note('takes a few seconds. when the phone asks for root on its screen, allow it')],
    copies(g) {
      const n = Math.min(g.room || 1, 4), room = g.room ? `the memory of this phone is enough for about ${plural(g.room, 'game', 'games')} at once` : 'one for every account';
      return delta.file ? [row(copies(n), button('make them', { setup: 'copies', pc: 1 }, 'button')), note(`this copies ${delta.file.name} (${delta.file.mb} mb) from this pc's downloads to the phone and makes the copies there, a minute or two for each. ${room}`)]
        : [getDelta(), delta.page && row(page(delta.page, "open delta's page", 'button')), spoiled(),
          row(copies(n), button('delta is on the phone already, make them', { setup: 'copies' })), note(room)];
    },
    stack_setup: () => delta.file ? [row(button(`put ${delta.file.name} into bluestacks`, { setup: 'stack_setup', pc: 1 }, 'button')), note(`${delta.file.mb} mb from this pc's downloads, about a minute for each window. nothing else has to be installed`)]
      : [getDelta(), delta.page && row(page(delta.page, "open delta's page", 'button')), spoiled(),
        row(button('delta is in bluestacks already', { setup: 'stack_setup' }))],
    accounts: g => bss.byHand() || g.rights === 'adb' ? [row(button('open a game to sign in there', { first: 'open' }, 'button')),
      path('the game opens. it stays grey for about half a minute, that is normal', 'tap quick log in there. roblox shows a code', 'take the roblox app on your phone or pc where you are signed in already: more, then quick log in, and type the code',
        'back in the game open bee swarm simulator. then the helper sees who it is, and this step is done')]
      : [row(g.browser.ready && button('sign in to roblox', { first: 'sign' }, 'button'), button('use a cookie instead', { first: 'paste' })),
        g.browser.ready && path("a window opens with roblox' own page. sign in there as always", 'it closes by itself, and the login goes to the copy on the phone', 'one more account? press sign in to roblox on a free card further down')],
    link: () => [el('form', { class: 'linkform', id: 'stepLink' }), row(button('i have none, they play on public servers', { skip: 'link' }, 'press'))],
    open: () => [row(button('open the first game', { first: 'play' }, 'button')), note("its window stays grey for about half a minute, that is normal. delta runs nothing without a key, and it asks for a new one from time to time. that is a rule of delta and not of bss")],
    key: () => [row(button('get the key', { key: 1 }, 'button'), button('i have the key', { hand: 1 })),
      path("delta's page opens in your browser", 'go through it yourself: the ads, and the check that you are a person', `when the key is there, the helper types it into the game and closes the tab. ${stacks() ? 'every window asks for one of its own' : 'one key is enough for all games'}`)],
    ask: () => [path('first the game asks whether bss may keep a record. read it, and press "yes, i agree" when that is fine with you. without a yes bss does not start there', 'then it wants a login: press "log in with discord", compare the letters in the new tab with the ones here, and press connect',
      'every account does both once')],
    'open-all': () => [row(button('open all games', { all: 1 }, 'button'))],
  };

  let guideTimer, guideTurn = 0;
  const steps = {};
  bss.missing = null; // the step that is open now
  const guide = bss.guide = async fresh => {
    clearTimeout(guideTimer);
    if (!now.me || !now.me.allowed || !now.way) return;
    if (fresh === true) { planFor = ''; deltaAt = 0; }
    const turn = ++guideTurn, g = await ask('/api/setup-check');
    if (turn !== guideTurn) return;
    if (g.browser) { now.browser = g.browser; bss.drawChecked(g); }
    const at = (g.steps || []).find(s => s.state !== 'done');
    // one lost answer is no reason to wave. and the key has a place of its own as soon as the first steps are over
    const on = !!at && (g.first || at.act !== 'key' && (now.misses > 1 || at.id !== 'phone'));
    bss.missing = on ? { ...at, first: g.first, done: g.steps.filter(s => s.state === 'done').length, of: g.steps.length } : null;
    show($('#guide'), on);
    if (on && at.act === 'key') show($('#keyNeed'), false);
    if (at && (at.act === 'copies' || at.act === 'stack_setup') || Date.now() - deltaAt > 60000) await bss.findDelta();
    if (at) drawGuide(g);
    if (!at || at.act !== 'setup') { plan = null; planFor = ''; }
    else if (planFor !== g.phone.picked || Date.now() - planned > 20000) {
      planFor = g.phone.picked; planned = Date.now();
      ask('/api/phone-plan').then(p => { plan = p; if (turn === guideTurn) drawGuide(g); });
    }
    if (now.seen) bss.drawAccounts(rows());
    bss.drawSay();
    clearTimeout(guideTimer);
    if (!document.hidden && (!g.done || now.misses || bss.byHand())) guideTimer = setTimeout(guide, g.closed ? 6000 : 3500);
  };
  function drawGuide(g) {
    const at = g.steps.findIndex(s => s.state !== 'done');
    text($('#guideTitle'), g.first ? 'first steps' : 'something is missing again');
    text($('#guideCount'), g.first ? `${g.steps.filter(s => s.state === 'done').length} of ${g.steps.length} done` : '');
    $('#steps').classList.toggle('few', !g.first);
    g.steps.forEach((s, i) => {
      const li = steps[s.id] || (steps[s.id] = el('li', {}, el('i', { 'aria-hidden': 'true' }), el('div', {}, el('span', { class: 'turn' }), el('b'), el('p', { class: 'dim' }), el('div', { class: 'do' }))));
      if ($('#steps').children[i] !== li) $('#steps').insertBefore(li, $('#steps').children[i] || null);
      const open = i === at, q = x => li.querySelector(x);
      li.className = s.state === 'done' ? 'done' : open ? 'now' : 'later';
      if (open) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
      text(q('i'), s.state === 'done' ? '✓' : i + 1);
      text(q('.turn'), s.state === 'done' || open ? STATE[open && mine ? 'waits' : s.state] : '');
      text(q('b'), s.title);
      text(q('p'), s.line);
      const box = q('.do'), on = document.activeElement;
      const typing = box.contains(on) && /^(INPUT|SELECT)$/.test(on.tagName) || [...box.querySelectorAll('input')].some(x => x.value), unfolded = !!box.querySelector('.hand[open]');
      const shown = !open || !s.act ? null : mine ? 'busy' : [s.act, g.first, g.room, g.rights, g.browser.ready, g.phone, s.act === 'open-stacks' && [g.windows, g.windows_new], delta, s.act === 'setup' && plan];
      if (typing && open || !fill(box, shown, () => !shown ? [] : mine ? note('it is at work, see above') : CONTROLS[s.act](g))) return;
      if (unfolded && q('.hand')) q('.hand').open = true;
      if (q('#stepLink')) bss.linkForm(q('#stepLink'), 'use it for all accounts', 'button', v => ({ slot: firstSlot(), globalVipLink: v }));
    });
    for (const id in steps) if (!g.steps.some(s => s.id === id)) steps[id].remove();
  }
  $('#steps').onclick = async e => {
    const b = e.target.closest('button'); if (!b || b.type === 'submit') return;
    const d = b.dataset, free = rows().find(a => !inUse(a)), first = rows().find(a => inUse(a) && a.enabled) || rows().find(inUse);
    if (d.copy) copy(d.copy);
    else if (d.setup) bss.setUp({ kind: d.setup, copies: d.setup === 'copies' ? Number(b.closest('.do').querySelector('[data-count]').value) : 0, from_pc: !!d.pc }, b);
    else if (d.again) { await post('/api/connection', { do: 'again' }, b); guide(true); }
    else if (d.window) { await post('/api/window', { do: 'open', ...(d.slot ? { slot: Number(d.slot) } : d.window !== '1' ? { id: d.window } : {}) }, b); guide(true); }
    else if (d.pick) { await post('/api/phone', { serial: d.pick }, b, 'connected'); guide(true); }
    else if (d.forget) { if (sure(b, 'really forget this one?')) { await post('/api/phone', { forget: true }, b, 'forgotten'); guide(true); } }
    else if (d.start) bss.startPart(b);
    else if (d.skip) { await post('/api/setup', { skip: d.skip }, b, 'fine, they join public servers'); guide(); }
    else if (d.all) bss.startAll(b);
    else if (d.hand) bss.openSettings('key', '#keyVal');
    else if (d.key) bss.getKey();
    else if (d.first === 'sign') bss.signIn(free ? free.slot : firstSlot(), false, b);
    else if (d.first === 'paste') { if (free) $('#cookieSlot').value = String(free.slot); bss.openSettings('accounts', '#cookieVal'); }
    else if (d.first) {
      const a = d.first === 'open' ? free : first;
      if (a) { await post('/api/control', { action: 'launch', account: a.slot }, b, stacks() ? 'it is opening in bluestacks' : 'it is opening on the phone'); guide(); }
    }
  };
  $('#steps').onsubmit = async e => {
    if (e.target.dataset.form !== 'address') return;
    e.preventDefault();
    const input = e.target.querySelector('input');
    if (!input.value.trim()) { toast('type the address first', true); return; }
    if ((await post('/api/phone', { address: input.value.trim() }, e.submitter, 'connected')).ok) { input.value = ''; input.blur(); }
    guide(true);
  };
}
