'use strict';
// the page of the helper: asks every few seconds how it stands, and shows the one view that fits. comes after the other files
{
  const { $, text, show, ask, now, stacks, inUse, GONE, calm } = bss;
  const VIEWS = { gate: '#gate', games: '#games', settings: '#settings' };
  let shown = null, run = null, timer, turn = 0, signedAs;

  // which of the three it is. a change fades over where the browser can do that
  function view(name) {
    const [id, part] = [name, (location.hash.match(/^#\/settings\/([\w-]+)$/) || [])[1]];
    const open = () => {
      for (const v in VIEWS) show($(VIEWS[v]), v === id);
      show($('#views'), id !== 'gate');
      for (const a of $('#views').children) if (a.dataset.view === id) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    };
    if (shown !== id) {
      const first = shown === null;
      shown = id;
      if (!first && document.startViewTransition && !calm.matches) document.startViewTransition(open); else open();
      if (!first) window.scrollTo(0, 0);
      document.title = id === 'settings' ? 'settings, bss helper' : 'bss helper';
    }
    if (id === 'settings' && part && $('#set-' + part) && view.part !== part) $('#set-' + part).open = true;
    view.part = id === 'settings' ? part : null;
  }
  bss.route = () => { if (now.me && now.me.allowed && now.way) view(/^#\/settings\b/.test(location.hash) ? 'settings' : 'games'); };
  window.addEventListener('hashchange', bss.route);

  // the sentence at the top. first what hinders everything, then what is asked, then how the games are
  bss.drawSay = () => {
    const o = now.look, m = bss.missing, away = !o || !o.accounts;
    if (!o) return;
    let say, why = '';
    if (o.closed) [say, why] = ['the helper is closed.', 'start run_pc_helper on this pc again, then this page goes on by itself. the games are not touched by it.'];
    else if (away && o.old) [say, why] = ['the phone has an old part of bss.', "this helper can't talk to it. updating it takes a few minutes, and your accounts stay."];
    else if (away && !(m && m.id === 'phone')) [say, why] = [stacks() ? 'looking for bluestacks.' : 'looking for the phone.', o.error];
    else if (m && m.first && m.id !== 'phone' && o.accounts && o.accounts.some(a => a.process) && m.of - m.done < 3) [say, why] = bss.statement(o);
    else if (m && m.first) [say, why] = [m.done ? `${m.done} of ${m.of} steps are done.` : "let's get your games going.", 'each step sees by itself when it is done, and nothing has to be typed twice.'];
    else if (away) [say, why] = [stacks() ? "bluestacks isn't there." : "the phone isn't there.", 'what to do stands below. the page goes on by itself then.'];
    else [say, why] = bss.statement(o);
    text($('#say'), say); text($('#why'), why); show($('#why'), !!why);
  };

  function draw(o) {
    const there = !!o.accounts, was = now.look && now.look.signing;
    now.look = o;
    if (o.me) now.me = o.me;
    if (was && o.signing && o.signing.n > was.n) bss.toast(o.signing.ok ? 'signed in as ' + o.signing.name : o.signing.error, !o.signing.ok);
    text($('#where'), o.phone || ''); show($('#where'), !!o.phone && !o.closed); $('#where').classList.toggle('on', there);
    if (!o.closed) { bss.drawGet(o.getkey || {}); bss.drawSettings(o); }
    if (!o.closed) document.dispatchEvent(new CustomEvent('look', { detail: o }));
    if (!there) now.misses++;
    show($('#screenCard'), !!now.seen || there);
    const lost = !there && (now.misses > 1 || !now.seen || !!o.closed);
    // what stands there is old then, and nothing of it can be pressed
    for (const id of ['#accounts', '#all']) { $(id).classList.toggle('stale', lost); $(id).inert = lost; }
    show($('#behind'), !o.closed && !!o.behind && !bss.working());
    text($('#behindWords'), `the part of bss on the phone is ${o.version || 'an old one'}, this helper is ${now.me.version}`);
    show($('#behindWords'), there); $('#behindGo').className = there ? 'press' : 'button';
    const d = bss.delta(), old = there && !(bss.missing && bss.missing.first) && !bss.working() && d.older || [];
    show($('#older'), old.length > 0 && !(o.renew || {}).state);
    if (old.length) text($('#olderWords'), `${d.file.name} in your downloads is newer than the delta in ${old.join(' and ')}. roblox lets an old one in only for some days`);
    if (there) {
      const back = now.misses > 0 || !now.seen;
      now.misses = 0; now.seen = o;
      if (back) { bss.snap(); bss.pollKey(); bss.loadPings(); bss.guide(); }
      text($('#ram'), (o.ram_summary || []).join(stacks() ? '\n' : ', '));
      bss.drawAccounts(o.accounts);
      const asks = bss.drawAsks(o.accounts), locked = o.accounts.filter(a => a.needs_key), m = bss.missing;
      show($('#keyNeed'), locked.length > 0 && !(m && m.act === 'key'));
      text($('#keyWho'), locked.length ? `${locked.map(bss.called).join(', ')} ${locked.length > 1 ? 'wait' : 'waits'} for it. ${stacks() ? 'every window asks for itself' : 'one key is enough for all games'}` : '');
      $('#needs').classList.toggle('asks', asks);
    } else if (lost) { show($('#ask'), false); show($('#keyNeed'), false); }
    if (!there) bss.guide();
    bss.drawSay();
    // the sentence stands on the main page. in the settings the same is said above them
    const gone = lost && shown === 'settings', rests = !!(now.me && now.me.needed && now.me.state === 'resting');
    show($('#notice'), gone || rests);
    text($('#notice'), !gone ? "beeswarm67.sbs doesn't answer. the helper goes on without it, for a day at most" : o.closed ? GONE : `${$('#say').textContent} what stands here may be old`);
  }

  bss.signedOut = () => { if (now.me) now.me.allowed = false; };
  const loop = bss.loop = async () => {
    clearTimeout(timer);
    const mine = ++turn;
    let o = now.me && now.me.allowed ? await ask('/api/look') : null;
    const me = o && !o.login ? o.me : await ask('/api/login');
    if (mine !== turn) return; // a newer question is on its way, two of these must not run side by side
    if (me && me.run) {
      if (run && me.run !== run) { location.reload(); return; } // the helper was started anew, maybe with other files
      run = me.run;
    }
    if (o && o.closed && now.look) o.log = now.look.log;
    if (!now.me && (me || {}).closed) { // opened while no helper runs
      now.look = me; view('games'); show($('#views'), false); bss.drawSay();
    } else if (me && me.run && !me.allowed) {
      now.me = me; now.way = null; now.seen = null;
      view('gate'); bss.login(me, bss.news());
    } else if (me && me.run) {
      if (signedAs === undefined && now.me && !now.me.allowed && me.person) bss.toast('logged in as ' + me.person);
      now.me = me; now.way = me.way;
      if (!me.way) { view('gate'); bss.choice(me); }
      else {
        // which way it is stands on the page itself. another one (changed in another tab) starts the page anew
        if (document.body.dataset.way !== me.way) {
          if (document.body.dataset.way) { location.reload(); return; }
          document.body.dataset.way = me.way;
          const at = stacks() ? 'inStacks' : 'inPhone';
          for (const n of document.querySelectorAll('[data-in-phone]')) text(n, n.dataset[at]);
        }
        const begins = !o || o.login;
        if (begins) o = await ask('/api/look');
        if (mine !== turn) return;
        bss.route(); draw(o);
        if (begins) { bss.guide(); bss.pollJob(); }
      }
    } else if (o) draw(o);
    if (!document.hidden) timer = setTimeout(loop, (me || {}).state === 'waiting' ? 1500 : ((o || {}).signing || {}).busy || bss.keyAtWork() ? 1500 : 3000);
  };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) { loop(); bss.guide(); } });
  bss.loadNews().then(loop);
}
