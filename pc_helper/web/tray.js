'use strict';
// the icon near the clock: starting with windows, its messages, and closing the helper, for whoever doesn't find the icon. a helper in a window has none of it
{
  const { $, text, show, flip, isOn, post, sure } = bss;
  function draw(t) {
    for (const n of document.querySelectorAll('.tray')) show(n, !!t);
    if (!t) return;
    flip($('#trayWindows'), t.windows); flip($('#trayMessages'), t.messages); show($('#messagesOff'), !t.shown && t.messages);
    text($('#quitWords'), `${t.depends ? 'nobody brings your games in bluestacks back after that' : 'the games stay open'}. run_pc_helper starts it again`);
    text($('#logFile'), `all of it, also from before, is in ${t.log}`);
  }
  async function turn(what, btn, yes, no) {
    const on = !isOn(btn), d = await post('/api/tray', { do: what, on }, btn, on ? yes : no);
    if (d.ok) draw(d);
  }
  $('#trayWindows').onclick = e => turn('windows', e.currentTarget, 'it starts with windows from now on', "it doesn't start with windows any more");
  $('#trayMessages').onclick = e => turn('messages', e.currentTarget, 'you get a message when you are needed', 'no messages any more');
  $('#quit').onclick = e => { if (sure(e.currentTarget, 'really close it?')) post('/api/tray', { do: 'quit' }, e.currentTarget, 'the helper is closed'); };
  document.addEventListener('look', e => draw(e.detail.tray));
}
