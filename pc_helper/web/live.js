'use strict';
// the switch for the live picture on the website. the owner's own helper has none: his phone does it by itself
{
  const { $, text, show, flip, isOn, ask, post, now } = bss;
  let known, at = 0; // whose switch stands on the page, and since when
  function draw(d) {
    flip($('#liveOn'), d.on);
    text($('#set-live .value'), d.on ? d.watched ? 'on, and somebody looks at it' : 'on' : 'off');
    text($('#liveWords'), d.words); show($('#liveWords'), !!d.words);
  }
  async function look() {
    at = Date.now();
    const who = now.me.person, d = await ask('/api/live');
    if (d.ok) { known = who; draw(d); }
  }
  $('#liveOn').onclick = async e => {
    const on = !isOn(e.currentTarget), d = await post('/api/live', { do: on ? 'yes' : 'no' }, e.currentTarget, on ? 'it is on. press watch live at an account on the website' : 'it is off, no picture leaves this pc');
    if (d.ok) draw(d);
  };
  document.addEventListener('look', () => {
    if (!now.me || !now.me.needed) return;
    show($('#set-live'), true);
    if (known !== now.me.person || Date.now() - at > ($('#set-live').open ? 2500 : 60000)) look();
  });
}
