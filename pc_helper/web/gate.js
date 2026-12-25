'use strict';
// what comes before the games: the login on beeswarm67.sbs, and where the games run
{
  const { $, el, text, button, page, ask, post, toast, fill, now } = bss;
  const box = $('#gate');

  // the login. the four letters are the biggest thing on the page, because they are what has to be compared
  const kept = () => el('p', { class: 'dim small' }, 'the site keeps your discord name, where your games run, the version of this helper and when it was last used. your roblox logins and server links never go there.');
  const acts = (...all) => el('p', { class: 'acts' }, all);

  bss.login = (me, news) => {
    const waits = me.state === 'waiting' && me.code, left = Math.max(1, Math.round(((me.until || 0) - Date.now() / 1000) / 60));
    const fresh = fill(box, ['login', me.state, me.code, me.link, me.error, waits && left, news && news.new && news.newest], () => el('section', { class: 'now pair' },
      waits ? [
        el('h1', { tabindex: -1 }, 'press connect on the page that opened.'),
        el('p', { class: 'why' }, 'only when it shows the same four letters as here.'),
        el('p', { class: 'letters', role: 'img', 'aria-label': 'the letters ' + [...me.code].join(' ') }, me.code),
        el('p', { class: 'dim', role: 'status' }, `waiting for you there. the page is good for ${left} more min`),
        acts(page(me.link, 'open the page once more', 'act'), button('stop', { do: 'cancel' }, 'press')),
      ] : me.state === 'resting' ? [
        el('h1', { tabindex: -1 }, "beeswarm67.sbs doesn't answer."),
        el('p', { class: 'why' }, 'the login is looked up there, so nobody gets in right now. games that are open go on without this page.'),
        acts(button('try again', { do: 'check' }, 'button big'), button('log in anew', { do: 'start' }, 'press')),
      ] : [
        el('h1', { tabindex: -1 }, me.state === 'waiting' ? 'one moment.' : 'log in to use the helper.'),
        el('p', { class: 'why' }, me.state === 'waiting' ? 'getting a link from beeswarm67.sbs.' : 'with discord, on beeswarm67.sbs. it opens in a new tab, and there you press connect.'),
        me.error && el('p', { class: 'wrong', role: 'alert' }, me.error),
        me.state !== 'waiting' && acts(button('log in with discord', { do: 'start' }, 'button big')),
        kept(),
      ],
      !waits && news && news.new && el('p', { class: 'dim small' }, `version ${news.newest} of the helper is out. `, page(news.download, 'get it on github'))));
    if (fresh) box.querySelector('h1').focus({ preventScroll: true });
  };

  box.addEventListener('click', async e => {
    const b = e.target.closest('button[data-do]');
    if (!b || b.disabled) return;
    const what = b.dataset.do;
    // the tab has to open with the press itself, later the browser would block it
    const tab = what === 'start' ? window.open('about:blank', '_blank') : null;
    if (tab) { tab.opener = null; tab.document.title = 'one moment'; tab.document.body.textContent = 'one moment, the helper is getting your link…'; }
    const d = await post('/api/login', { do: what }, b, null, true);
    if (tab) { if (/^https:\/\/beeswarm67\.sbs\//.test(d.link || '')) tab.location.replace(d.link); else tab.close(); }
    if (d.closed) toast(d.error, true);
  });

  // the choice. two pictures out of the same dots as the fields on the site: # is lit, o is the frame around it
  const DRAWN = {
    stacks: ['ooooooooooooooooooo', 'o                 o', 'o ####### ####### o', 'o ####### ####### o', 'o ####### ####### o', 'o                 o', 'o ####### ####### o',
             'o ####### ####### o', 'o ####### ####### o', 'o                 o', 'ooooooooooooooooooo', '        ooo        ', '      ooooooo      '],
    phone: ['       ooooo       ', '     oo     oo     ', '    o         oo   ', '  ooo #######   o  ', ' o    #     #    o ', 'o     # ### #     o', 'o     # ### #     o',
            'o     # ### #     o', ' o    # ### #    o ', '  oooo#     #oooo  ', '      #######      ', '                   ', '                   '],
  };
  function dots(rows) {
    const svg = (tag, at) => { const n = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in at) n.setAttribute(k, at[k]); return n; };
    const all = svg('svg', { viewBox: `0 0 ${rows[0].length} ${rows.length}`, class: 'dots', 'aria-hidden': 'true' });
    rows.forEach((row, y) => [...row].forEach((c, x) => { if (c !== ' ') all.append(svg('circle', { cx: x + .5, cy: y + .5, r: .34, class: c === '#' ? 'on' : 'off' })); }));
    return all;
  }
  const WAYS = {
    stacks: ['bluestacks', 'on this pc', ['every account plays in a bluestacks window of its own', 'the games go on as long as this pc is on',
      'you need bluestacks 5 with one switch turned on: android debug bridge. the helper does the rest']],
    phone: ['ugphone', 'in the cloud', ['every account plays in a copy of roblox on one cloud phone', 'the games go on while this pc is off',
      'you need a ugphone and the adb address it shows you, best with root. any other android phone with root goes this way too']],
  };
  bss.choice = me => {
    if (fill(box, ['choice', me.person], () => el('section', { class: 'now' },
      el('h1', { tabindex: -1 }, 'where do your games run?'),
      el('p', { class: 'why' }, (me.person ? `hi ${me.person}. ` : '') + 'you choose once. from then on this page shows only what belongs to it, and you can change it later in settings.'),
      el('div', { class: 'two-ways' }, Object.entries(WAYS).map(([way, [name, where, facts]]) => el('article', { class: 'way' },
        dots(DRAWN[way]), el('h2', {}, name), el('p', { class: 'where' }, where), el('ul', {}, facts.map(f => el('li', {}, f))),
        button(`my games run ${way === 'stacks' ? 'in' : 'on'} ${name}`, { way }, 'button big'))))))) box.querySelector('h1').focus({ preventScroll: true });
  };
  box.addEventListener('click', async e => {
    const b = e.target.closest('button[data-way]');
    if (b) await post('/api/way', { way: b.dataset.way }, b, null);
  });
}
