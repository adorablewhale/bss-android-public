'use strict';
// the helper's log for the one who makes it: the question, the switch, what would go and what is deleted again. the owner's own helper has none of it
{
  const { $, el, text, show, flip, isOn, clock, fill, ask, post, sure, now } = bss;
  const box = $('#reportLines');
  let known, at = 0; // whose answer stands on the page, and since when

  // the same words at the question and at the switch, so nobody says yes to something else there
  for (const n of document.querySelectorAll('.told')) n.append($('#reportWords').content.cloneNode(true));

  function draw(d) {
    show($('#report'), d.asks);
    flip($('#reportOn'), d.on);
    text($('#set-report .value'), d.on ? 'on' : d.asks ? 'off, nobody has said yes yet' : 'off');
    const head = Object.entries({ version: d.version, way: d.way, run: d.run, ...d.facts }), low = box.scrollHeight - box.scrollTop - box.clientHeight < 40;
    fill($('#reportFacts'), head, () => head.map(([name, v]) => el('li', {}, `${name}: ${v}`)));
    if (fill(box, d.lines, () => d.lines.map(l => el('li', {}, `${clock(l.t).slice(0, 8)} ${l.who}: ${l.what}`))) && low) box.scrollTop = box.scrollHeight;
  }
  async function look() {
    at = Date.now();
    const who = now.me.person, d = await ask('/api/reports');
    if (d.ok) { known = who; draw(d); }
  }
  async function say(what, btn, said) {
    const d = await post('/api/reports', { do: what }, btn, said);
    if (d.ok) draw(d);
  }
  $('#reportYes').onclick = e => say('yes', e.currentTarget, 'thank you. it goes every few minutes from now on');
  $('#reportNo').onclick = e => say('no', e.currentTarget, 'all right, nothing is sent');
  $('#reportOn').onclick = e => isOn(e.currentTarget) ? say('no', e.currentTarget, 'nothing is sent any more') : say('yes', e.currentTarget, 'it goes every few minutes from now on');
  $('#reportDelete').onclick = e => { if (sure(e.currentTarget, 'really? all of it')) say('delete', e.currentTarget, 'what was sent is deleted'); };
  $('#reportShow').addEventListener('toggle', () => { if ($('#reportShow').open) look().then(() => { box.scrollTop = box.scrollHeight; }); });

  document.addEventListener('look', () => {
    if (!now.me || !now.me.needed) return;
    show($('#set-report'), true);
    if (known !== now.me.person || Date.now() - at > ($('#set-report').open ? 2500 : 60000)) look();
  });
}
