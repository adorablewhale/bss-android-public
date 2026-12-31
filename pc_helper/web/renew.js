'use strict';
// roblox has a new version and the games need a new delta: what the phone or this helper does about it, and the few buttons for it
{
  const { $, text, show, flip, isOn, post } = bss;
  let asked = 0;
  const say = (body, said) => e => post('/api/renew', body, e.currentTarget, said);
  $('#renewYes').onclick = say({ do: 'itself', on: true }, 'new versions of delta go in by themselves');
  $('#renewNo').onclick = say({ do: 'itself', on: false }, 'it waits for your press');
  $('#renewGo').onclick = say({ do: 'install' }, 'it begins. the other games go on');
  $('#renewLook').onclick = say({ do: 'look' }, 'it looks for one now');
  $('#renewItself').onclick = e => { const on = !isOn(e.currentTarget); say({ do: 'itself', on }, on ? 'new versions of delta go in by themselves' : 'new versions of delta wait for your press')(e); };

  document.addEventListener('look', e => {
    const d = e.detail.renew || {}, is = d.state, link = bss.delta().page || '';
    show($('#renew'), !!is);
    show($('#renewLine'), 'itself' in d); flip($('#renewItself'), !!d.itself);
    if (!is) return;
    if (is === 'needs' && !link && Date.now() - asked > 60000) { asked = Date.now(); bss.findDelta(); } // it knows the address of delta's page
    text($('#renewWords'), d.words);
    show($('#renewAsk'), !!d.ask);
    show($('#renewYes'), !!d.ask); show($('#renewNo'), !!d.ask);
    show($('#renewGo'), (is === 'found' || is === 'needs' && !!d.new) && !d.ask);
    show($('#renewLook'), is === 'waits' || is === 'needs');
    show($('#renewPage'), is === 'needs' && /^https:\/\//.test(link)); if (link) $('#renewPage').href = link;
  });
}
