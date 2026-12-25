'use strict';
// the way to the games and what the helper does: one line that says it, and everything about it for whoever opens it. it asks on a line of its own,
// so it goes on telling while the phone takes its time with the rest
{
  const { $, el, text, show, fill, ask, post, now, page, stacks, span } = bss;
  const BUTTONS = { call: 'connect again', look: 'look again', start: ['start the phone part', 'look after it anew'], adb: 'get adb for this pc' };
  const DOT = { good: 'good', part: '', bad: 'warn' };
  let got = null, at = 0, timer, turn = 0, live = [];

  // a text is a list of words and times. the times go on by themselves until the next answer
  const TIMES = {
    ago: (s, gone) => s + gone < 1.5 ? 'just now' : span(s + gone) + ' ago',
    for: (s, gone) => span(s + gone),
    in: (s, gone) => s - gone > 0 ? 'in ' + span(Math.ceil(s - gone)) : 'now',
    at: utc => { const d = new Date(utc * 1000); return (d.toDateString() === new Date().toDateString() ? '' : d.toLocaleDateString([], { weekday: 'short' }) + ' ') + d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }); },
  };
  const words = parts => parts.map(p => typeof p === 'string' ? p : Object.entries(p).map(([k, v]) => TIMES[k](v, (performance.now() - at) / 1000)).join('')).join('');
  const says = (n, parts) => { n.parts = parts || []; live.push(n); };
  const tick = () => { if (!document.hidden && !$('#games').hidden) for (const n of live) text(n, words(n.parts)); };
  const table = facts => el('dl', { class: 'known' }, facts.map(f => el('div', {}, el('dt', {}, f.k), el('dd', { class: f.exact && 'exact' }))));
  const tell = (box, facts) => box.querySelectorAll('dd').forEach((dd, i) => says(dd, facts[i].v));

  function draw(d) {
    live = [];
    show($('#link'), !!d.way || !!d.closed);
    if (d.closed) d = { mood: 'bad', say: [stacks() ? 'the helper is closed, so nobody looks after the games' : 'the helper is closed. the phone looks after its games by itself'], means: [], doing: [], brief: [], facts: [], windows: [], did: got ? got.did : [] };
    if (!d.say) return;
    got = d; at = performance.now();
    $('#linkSay').className = 'state ' + DOT[d.mood];
    says($('#linkSay'), d.say); says($('#linkDoes'), d.brief);
    show($('#linkMeans'), d.means.length > 0); text($('#linkMeans'), d.means.join(' '));
    show($('#linkAct'), !!d.act); if (d.act) text($('#linkAct'), [BUTTONS[d.act]].flat()[stacks() && d.act === 'start' ? 1 : 0]);
    // the rows stay the same ones as long as they tell of the same things. only what changed in them is written anew
    fill($('#linkFacts'), d.facts.map(f => [f.k, f.exact]), () => table(d.facts)); tell($('#linkFacts'), d.facts);
    fill($('#linkWindows'), d.windows.map(w => [w.name, w.on, w.facts.map(f => f.k)]), () => d.windows.map(w => el('section', {}, el('h3', { class: 'exact' }, w.name), table(w.facts))));
    tell($('#linkWindows'), d.windows.flatMap(w => w.facts));
    text($('#linkNote'), d.note);
    fill($('#doesNow'), d.doing.length, () => d.doing.map(() => el('li', { class: 'exact' }))); d.doing.forEach((parts, i) => says($('#doesNow').children[i], parts));
    show($('#didNothing'), !d.did.length);
    fill($('#didLast'), d.did, () => d.did.map(l => el('li', {}, el('time', { datetime: new Date(l.utc * 1000).toISOString() }, TIMES.at(l.utc)), el('b', { class: 'exact' }, l.who), el('span', { class: 'exact' }, l.what))));
    tick();
  }

  const loop = async () => {
    clearTimeout(timer);
    const mine = ++turn;
    if (document.hidden || !now.way || !now.me || !now.me.allowed) { turn = 0; return; }
    const d = await ask('/api/connection');
    if (mine !== turn) return;
    draw(d);
    timer = setTimeout(loop, 3000);
  };
  setInterval(tick, 1000);
  document.addEventListener('look', () => { if (!turn) loop(); });
  document.addEventListener('visibilitychange', () => { if (!document.hidden && turn === 0) loop(); });
  $('#linkAct').onclick = async e => {
    const b = e.currentTarget;
    if (got.act === 'adb') await bss.setUp({ kind: 'adb' }, b);
    else if (got.act === 'start') await bss.startPart(b);
    else await post('/api/connection', { do: 'again' }, b);
    loop();
  };
  $('#wholeLog').onclick = () => bss.openSettings('log');
  $('#toSite').append(page('https://beeswarm67.sbs/app', 'your accounts on beeswarm67.sbs'));
}
