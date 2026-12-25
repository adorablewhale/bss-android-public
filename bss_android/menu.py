import argparse
import time
from . import __version__, cli, common
from .cli import T, Trouble, called, state_of
from .look import Back, Leave, clean, clock
BACK_TO_BSS = "when a game covers this, come back with the phone's recent apps button"
SERVERS_PAGE = 'https://www.roblox.com/games/1537690962/Bee-Swarm-Simulator#!/game-instances'
LATER: set[str] = set()

def run():
    while True:
        try:
            try:
                home()
            except (Back, Leave):
                raise
            except Trouble as e:
                sorry(e.what, e.do)
            except KeyboardInterrupt:
                T.put()
                sorry('stopped', 'nothing is broken, do it again any time')
            except Exception as e:
                cli.note_down(e, 'menu')
                sorry(*cli.in_words(e))
        except Back:
            continue
        except Leave:
            break
    T.say('bye. the games go on without this. bss brings you back here', 'grey')

def sorry(what: str, do: str=''):
    T.item('no', what, small=do)
    T.pause()

def look_at() -> dict:
    with T.busy('looking at the phone', quiet=True):
        have = cli.rights()
        return {**cli.overview(), 'rights': have}

def words(**kw) -> argparse.Namespace:
    return argparse.Namespace(**{'account': None, 'restart': False, 'download': False, 'force': False, 'enabled_only': False, 'apk': None, 'copies': None, 'app': False, 'export': False, 'cookie': None, 'fix': False, 'json': False, 'lines': 20, **kw})

def home():
    s = look_at()
    memory = cli.load_state()
    if not memory.get('played') and any((cli.plays(r) for r in s['rows'])):
        memory['played'] = True
        cli.save_state(memory)
    step = suggest(s, memory)
    T.clear()
    T.put()
    T.title(__version__)
    T.put()
    made = [r for r in s['rows'] if r.get('installed')]
    if memory.get('played') or any((r.get('process') for r in s['rows'])):
        cli.sum_up(s)
        T.put()
        cli.show_accounts([r for r in s['rows'] if r.get('installed') is not False] or s['rows'], s['up'])
    else:
        if not made:
            T.say('bss plays bee swarm for you, with several accounts on this one phone. enter takes the next step, it leads you through all of it.')
            T.put()
        for mark, text in first_steps(s, memory):
            T.item(mark, text, 'bold' if mark == 'next' else 'grey' if mark == 'todo' else None)
    T.put()
    said = T.choose([('1', 'start all'), ('2', 'stop all'), ('3', 'accounts'), ('4', 'private server'), ('5', 'clones'), ('6', 'this phone'), ('h', 'help'), ('q', 'leave')], first=step[1:3], back=False, show=T.grid)
    if said:
        {'1': start_all, '2': stop_all, '3': accounts, '4': server, '5': clones, '6': phone, 'h': help_page}[said]()
        return
    try:
        step[3]()
    except Back:
        if step[0] in ('restart', 'server', 'ask', 'login', 'key', 'more'):
            LATER.add(step[0])

def first_steps(s: dict, memory: dict) -> list[tuple[str, str]]:
    made, signed = ([r for r in s['rows'] if r.get('installed')], [r for r in s['rows'] if r.get('installed') and r.get('has_cookie')])
    link = cli.shared_link(s['cfg'])
    steps = [(bool(s['rights']), 'root works' if s['rights'] == 'root' else 'adb works, bss needs no root here' if s['rights'] else 'let bss work on this phone'), (bool(made), f'clones of roblox: {len(made)} made' if made else 'make the clones of roblox'), (bool(signed), f'roblox accounts: {len(signed)} of {len(made)} signed in' if signed else 'sign your roblox accounts in'), (bool(link) or bool(memory.get('no_link')), 'private server: ' + (cli.short_link(link) if link else 'none, they join public ones') if link or memory.get('no_link') else 'your private server, if you have one'), (False, 'start the games'), (False, "delta's key, and one login on beeswarm67.sbs")]
    first = next((n for n, (fine, _text) in enumerate(steps) if not fine))
    return [('ok' if fine else 'next' if n == first else 'todo', text) for n, (fine, text) in enumerate(steps)]

def suggest(s: dict, memory: dict) -> tuple:
    rows = s['rows']
    made = [r for r in rows if r.get('installed')]
    signed = [r for r in made if r.get('has_cookie')]
    empty = [r for r in made if not r.get('has_cookie')]
    asks = {}
    for r in rows:
        asks.setdefault(state_of(r, s['up'])[2], []).append(r)
    steps = [(not s['rights'], 'rights', 'let bss work on this phone', 'it needs root, or adb on an emulator', rights_page), (not made and s['rights'], 'clones', 'make the clones', "one roblox for each account, made out of delta's app", first_clones), (made and (not s['up']), 'up', 'start the phone part', 'it opens the games and brings them back when they close', lambda: cli.cmd_up(None)), (s['restart'], 'restart', 'restart the phone once', 'android only lets apps into windows after that', restart_page), ('ask' in asks, 'ask', 'answer the question about recordings', who(asks.get('ask')), lambda: connect(asks['ask'][0]['slot'])), ('login' in asks, 'login', 'log in on beeswarm67.sbs', who(asks.get('login')), lambda: connect(asks['login'][0]['slot'])), ('key' in asks, 'key', 'give delta its key', who(asks.get('key')), lambda: key(asks['key'][0]['slot'])), (empty and (not signed or not memory.get('played')), 'more' if signed else 'sign', f"sign account {empty[0]['slot']} in" if empty else '', f'{len(signed)} of {len(made)} are signed in', lambda: sign(empty[0])), (signed and (not cli.shared_link(s['cfg'])) and (not memory.get('no_link')) and (not memory.get('played')), 'server', 'set your private server', 'so that your accounts play together, and with nobody else', server), (signed and (not any((r.get('process') for r in signed))), 'start', 'start the games', who(signed), start_all)]
    for wanted, name, title, small, do in steps:
        if wanted and name not in LATER:
            return (name, title, small, do)
    return ('again', 'look again', '', lambda: None)

def who(rows: list[dict] | None) -> str:
    names = [called(r) for r in rows or []]
    return 'for ' + (names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' and ' + names[-1]) if names else ''

def rights_page():
    T.page('this phone')
    T.say('bss opens the games in windows, starts them again and signs them in. android only lets it do that in one of these ways:')
    T.put()
    T.table([('root', "open the phone's root app (magisk or kernelsu, there it is called superuser) and allow termux. on a cloud phone switch root on in its own settings."), ('adb', 'for emulators without root. bluestacks: settings, advanced, switch android debug bridge on.')])
    T.put()
    T.choose([], first=('try again', 'when that is done'))
    common._way = ('', [], 0.0)
    have = cli.need_rights()
    T.item('ok', 'root works' if have == 'root' else "adb works. that is enough, only the accounts have to sign in inside the game's own window")

def restart_page():
    T.page('restart the phone')
    T.say('bss has changed a setting so that the games open in windows, side by side. android looks at it only when it starts.')
    T.put()
    T.say('restart the phone the way you always do. then open termux and type bss.')
    T.put()
    T.choose([], first=("i'll do that now", 'this leaves bss'))
    raise Leave

def start_all():
    start('all')

def start(which: str):
    T.page('start')
    memory = cli.load_state()
    if not memory.get('asked_awake') and (not (cli.config().get('supervisor') or {}).get('keep_awake', True)):
        on = T.yes('when the screen goes off, the games stop half a minute later. keep the screen on?')
        if on:
            cli.cmd_awake(words(on='on'))
        cli.save_state({**cli.load_state(), 'asked_awake': True})
        T.put()
    T.say(f'the games come to the front now. {BACK_TO_BSS}.')
    T.put()
    cli.cmd_start(words(account=which))
    if not cli.ask_daemon('/'):
        return
    cfg = cli.config()
    watch([a['slot'] for a in cfg['accounts'] if a.get('enabled')] if which == 'all' else [cli.pick(cfg, which)['slot']])

def watch(slots: list[int]):
    told = {}

    def look(b):
        st = cli.ask_daemon('/status', timeout=10) or {}
        rows = [r for r in st.get('accounts') or [] if r.get('slot') in slots]
        for r in rows:
            mark, text, _needs = state_of(r)
            if told.get(r['slot']) != text:
                told[r['slot']] = text
                b.say(f"  {r['slot']}  {called(r)}: {text}")
        return rows and all((state_of(r)[0] in ('ok', 'you') for r in rows))
    if not slots:
        return
    if T.wait(look, 'waiting until they play', 'a game takes 1 to 2 minutes to load. ctrl+c stops the waiting, not the games', limit=420, every=3) is False:
        T.item('wait', 'that takes longer than usual. the phone part goes on with it, look again in a minute')

def stop_all():
    s = look_at()
    if any((r.get('process') for r in s['rows'])) and (not T.yes('close all games? they stay closed until you start them again.', True)):
        return
    cli.cmd_stop(words(account='all'))

def accounts():
    while True:
        s = look_at()
        T.page('accounts')
        cli.show_accounts(s['rows'], s['up'])
        T.put()
        T.say('type the number of one to open it, close it or sign it in.', 'grey')
        said = T.choose([(str(r['slot']), called(r)) for r in s['rows']], show=False)
        try:
            account(int(said))
        except Back:
            pass

def account(slot: int):
    while True:
        s = look_at()
        r = next((r for r in s['rows'] if int(r['slot']) == slot))
        mark, text, needs = state_of(r, s['up'])
        acc = cli.pick(s['cfg'], str(slot))
        T.page('accounts', called(r))
        T.item(mark, text)
        if r.get('why') and r.get('process') and (mark == 'ok'):
            T.say(clean(r['why']), 'grey', 3)
        honey, rate = (cli.short(r.get('honey')), cli.short(r.get('honeyPerHour')))
        facts = [('honey', honey + (f', {rate} an hour' if rate else ''))] if honey and r.get('process') else []
        facts += [('server', cli.short_link(acc.get('vipLink')) + (', its own' if acc.get('vipOwn') else '') if acc.get('vipLink') else 'public ones')]
        if (r.get('login') or {}).get('person'):
            facts += [('discord', clean(r['login']['person']))]
        T.table(facts, 3, 'grey')
        T.put()
        if r.get('installed') is False:
            T.choose([], first=('make this clone', ''))
            cli.cmd_update(words())
            continue
        open_ = bool(r.get('process'))
        do = [('1', 'close it', lambda: cli.cmd_stop(words(account=str(slot)))) if open_ else ('1', 'open it', lambda: start(str(slot)))]
        if open_:
            do.append(('2', 'close its app and open it again', lambda: again(str(slot))))
        do.append((str(len(do) + 1), 'sign another account in' if r.get('has_cookie') else 'sign in', lambda: sign(r)))
        do.append((str(len(do) + 1), 'a private server of its own', lambda: own_server(slot)))
        if needs == 'key':
            do.append((str(len(do) + 1), 'give delta its key', lambda: key(slot)))
        if needs in ('ask', 'login'):
            do.append((str(len(do) + 1), 'answer the question about recordings' if needs == 'ask' else 'log in on beeswarm67.sbs', lambda: connect(slot)))
        said = T.choose([(k, w) for k, w, _f in do])
        try:
            next((f for k, _w, f in do if k == said))()
        except Back:
            pass
        except Trouble as e:
            sorry(e.what, e.do)

def again(which: str):
    if T.yes('its app gets closed first, and delta may want a new key then. go on?'):
        cli.cmd_start(words(account=which, restart=True))
        watch([cli.pick(cli.config(), which)['slot']])

def sign(row: dict):
    slot = int(row['slot'])
    have = cli.need_rights()
    T.page('sign in', f'clone {slot}')
    T.say("each clone keeps one roblox account. use one you could lose: scripts are against roblox's rules.")
    T.put()
    options = [('1', "in the game's own window", 'bss opens it, you sign in there as always')]
    if have == 'root':
        options += [('2', "with the account's cookie", 'for people who know what that is')]
    T.say("easiest is the pc helper: there you sign in on roblox's own page. on the phone:")
    T.put()
    if T.choose(options) == '2':
        T.put()
        T.say('the cookie is the whole login of the account, so never give it to anybody. bss asks roblox whose it is and puts it into the clone on this phone, nowhere else.', 'grey')
        cli.cmd_login(words(account=str(slot)))
        return
    T.put()
    T.say(f"clone {slot} opens now. sign in there and wait until you see roblox's first page. then come back here with the recent apps button.")
    T.ask('enter opens it')
    if not cli.ask_daemon('/'):
        cli.cmd_up(None)
    with T.busy(f'opening clone {slot}', 'usually 5 to 10 seconds'):
        res = cli.ask_daemon('/control', {'action': 'launch', 'account': str(slot)}, 120) or {'error': "the phone part doesn't answer"}
    if not res.get('ok'):
        raise Trouble(f"clone {slot} didn't open: {res.get('error') or 'android refused it'}", 'try it again')
    while True:
        T.put()
        T.ask('signed in there? then enter')
        try:
            cli.cmd_login(words(account=str(slot), app=True))
            return
        except Trouble as e:
            T.item('no', e.what, small=f'{e.do}. or b to go back' if e.do else 'b goes back')

def is_link(said: str) -> bool:
    return '://' in said or 'roblox.com' in said.lower()

def server():
    while True:
        cfg = cli.config()
        shared, own = (cli.shared_link(cfg), [a for a in cfg['accounts'] if a.get('vipOwn')])
        T.page('private server')
        T.say(f'all accounts join your private server ({cli.short_link(shared)}).' if shared else 'your accounts join public servers now. with a private one they play together and nobody disturbs them.')
        for a in own:
            T.say(f"account {a['slot']} joins its own ({cli.short_link(a.get('vipLink'))}).")
        T.put()
        T.say('where its link is: on roblox.com open bee swarm simulator, servers, at your private server the three dots, configure, copy link.' if not shared else 'to change it, only paste another link.', 'grey')
        T.put()
        T.say('paste the link here, or', 'bold')
        said = T.choose([('1', 'open that page of roblox', "in this phone's browser. sign in there with the account that owns the server")] + ([('2', 'take the link away', 'they join public servers then')] if shared else [('2', 'i have none', 'public servers are fine too')]) + [('3', 'one account has a server of its own')], paste=is_link)
        try:
            if said == '1':
                show_page(SERVERS_PAGE)
            elif said == '2':
                if shared:
                    cli.cmd_link(words(account='all', link='none'))
                cli.save_state({**cli.load_state(), 'no_link': True})
                return
            elif said == '3':
                T.page('private server', 'one account')
                cli.show_accounts(look_at()['rows'], True)
                T.put()
                own_server(int(T.choose([(str(a['slot']), '') for a in cfg['accounts']], show=False)))
            else:
                cli.cmd_link(words(account='all', link=said))
                return
        except Back:
            pass
        except Trouble as e:
            T.item('no', e.what, small=e.do)

def own_server(slot: int):
    acc = cli.pick(cli.config(), str(slot))
    T.page('private server', f'account {slot}')
    T.say(f"it joins its own server ({cli.short_link(acc.get('vipLink'))})." if acc.get('vipOwn') else 'it joins the same server as the others.' if acc.get('vipLink') else 'it joins public servers.')
    T.put()
    T.say('paste the link of the server it shall join, or', 'bold')
    while True:
        said = T.choose([('1', 'the same one as the others')] if acc.get('vipOwn') else [], paste=is_link)
        try:
            cli.cmd_link(words(account=str(slot), link='none' if said == '1' else said))
            return
        except Trouble as e:
            T.item('no', e.what, small=e.do)

def show_page(url: str):
    with T.busy('opening the browser', quiet=True):
        fine = cli.open_page(url)
    if fine:
        T.item('ok', 'it is open in the browser. come back here with the recent apps button')
    else:
        T.item('no', 'no browser opened. this is the address:')
        T.put()
        T.raw(url)
        T.put()

def first_clones():
    T.page('clones')
    T.say("android runs an app only once, so every account gets a roblox of its own. bss makes them out of delta's app: roblox with delta inside, which runs the script.")
    T.put()
    T.say('you download delta once in the browser, the rest goes by itself. it takes about a minute for each clone, longer on a slow phone. keep termux on the screen, or android slows it down.')
    T.put()
    T.choose([], first=('begin', ''))
    cli.cmd_update(words())

def clones():
    while True:
        s = look_at()
        made = [r for r in s['rows'] if r.get('installed')]
        T.page('clones')
        if not made:
            first_clones()
            return
        T.say(f"{len(made)} of {len(s['rows'])} are made" + (f", from roblox {cli.load_state()['last_base_version']}." if cli.load_state().get('last_base_version') else '.'))
        room = cli.room_for(cli.read_ram()['total_mb'])
        if room:
            T.say(f"this phone has memory for about {room} {('game' if room == 1 else 'games')} at once.")
        T.put()
        said = T.choose([('1', 'make them from a newer delta', 'when roblox says that it wants an update'), ('2', 'make what is missing' if len(made) < len(s['rows']) else 'make them again', '' if len(made) < len(s['rows']) else "when one of them doesn't start any more"), ('3', 'another number of clones')])
        try:
            if said == '3':
                count = T.ask(f'how many? 1 to {cli.MAX_CLONES}:')
                if count:
                    cli.cmd_clones(words(count=int(count) if count.isdigit() else 0))
                    if int(count) > len(made) and T.yes('make the new ones now?', True):
                        cli.cmd_update(words())
            else:
                cli.cmd_update(words(download=said == '1', force=said == '2' and len(made) == len(s['rows'])))
                T.pause()
        except Trouble as e:
            sorry(e.what, e.do)

def phone():
    while True:
        with T.busy('looking at everything', quiet=True):
            found = cli.find_out()
        lines = cli.in_lines(found)
        T.page('this phone')
        for fine, text in lines:
            T.item('ok' if fine else 'info' if fine is None else 'no', text, 'grey' if fine is None else None)
        T.put()
        up, awake = (found['daemon'], found['keepAwake'])
        do = [('1', 'get what is missing', "the tools, and delta's settings", lambda: cli.cmd_doctor(words(fix=True))), ('2', 'start the phone part again' if up else 'start the phone part', '', lambda: cli.cmd_up(None)), ('3', 'let the screen go off' if awake else 'keep the screen on', 'the games stop then' if awake else 'the games stop when it goes off', lambda: cli.cmd_awake(words(on='off' if awake else 'on'))), ('4', "put the phone's settings back", 'as they were before bss. the next start changes them again', put_back), ('5', 'what happened lately', 'the last lines of the log', lambda: log_page())]
        if not found['boot']:
            do.append(('6', 'start bss when the phone starts', '', lambda: cli.cmd_boot(None)))
        said = T.choose([d[:3] for d in do])
        try:
            next((d[3] for d in do if d[0] == said))()
        except Back:
            pass
        except Trouble as e:
            sorry(e.what, e.do)

def put_back():
    if T.yes('windows, animations and the screen go back to how they were. the games lie on top of each other then. do it?'):
        cli.cmd_restore(None)

def log_page():
    T.page('this phone', 'log')
    cli.cmd_log(words())
    T.pause()

def key(which=None):
    s = look_at()
    if not s['up']:
        raise Trouble("the phone part doesn't run", 'bss up starts it')
    waiting = [r for r in s['rows'] if r.get('needs_key')]
    r = next((r for r in s['rows'] if str(r['slot']) == str(cli.pick(s['cfg'], str(which))['slot'])), None) if which is not None else waiting[0] if waiting else None
    if r is None:
        T.item('ok', 'no game waits for a key')
        return
    slot = int(r['slot'])
    T.page("delta's key", called(r))
    T.say("delta runs the script inside roblox, and every so often it wants a key. you get it on delta's page. one key opens all games on this phone.")
    T.put()
    said = T.choose([('1', 'i have a key already')], first=("get the address of delta's page", f'bss taps it in the window of {called(r)}, about half a minute'), paste=lambda t: len(t) >= 6 and '://' not in t and (' ' not in t))
    if said == '':
        link = key_link(slot)
        T.item('ok', "here is the address of delta's page:")
        T.put()
        T.raw(link)
        T.put()
        if T.choose([('1', 'i open it myself, on another phone or a pc')], first=("open it in this phone's browser", '')) == '':
            show_page(link)
        T.put()
        T.say('do the steps on that page. at the end it shows the key: copy it and paste it here.')
    if said in ('', '1'):
        said = T.ask('the key:')
    while said:
        got = key_job({'kind': 'enter', 'slot': slot, 'key': said}, 'typing the key into the game', 'about half a minute, longer when other games get it too', 420)
        if got.get('ok'):
            T.item('ok', clean(got.get('step') or 'delta took the key'))
            return
        T.item('no', f"that didn't work: {clean(got.get('error') or 'delta gave no answer')}")
        said = T.ask('paste it again, or b to go back:')

def key_link(slot: int) -> str:
    got = key_job({'kind': 'link', 'slot': slot}, 'getting the address out of the game', 'about half a minute, up to 3 when the game has to start again', 240)
    if not got.get('ok') or not got.get('link'):
        raise Trouble(f"there is no address yet: {clean(got.get('error') or 'delta gave none')}", "try it again, or tap receive key in the game's own window")
    return got['link']

def key_job(order: dict, what: str, usual: str, limit: float) -> dict:
    res = cli.ask_daemon('/key', order) or {'error': "the phone part doesn't answer"}
    if not res.get('ok'):
        return res
    step = ['']

    def look(b):
        now = cli.ask_daemon('/key') or {}
        if now.get('step') and now['step'] != step[0]:
            step[0] = now['step']
            if now.get('busy'):
                b.say('  ' + clean(step[0]), 'grey')
        return now if now and (not now.get('busy')) else None
    return T.wait(look, what, usual, limit=limit, every=1.5) or {'error': 'it took too long'}

def connect(which=None):
    s = look_at()
    if not s['up']:
        raise Trouble("the phone part doesn't run", 'bss up starts it')
    if which is not None:
        rows = [r for r in s['rows'] if r['slot'] == cli.pick(s['cfg'], str(which))['slot']]
    else:
        rows = [r for r in s['rows'] if state_of(r)[2] in ('ask', 'login')]
    if not rows:
        T.item('ok', 'no game waits for a login')
        return
    for r in rows:
        r = row_of(r['slot']) or r
        if r.get('consent') and (not consent(r)):
            continue
        log_in(r)

def row_of(slot) -> dict | None:
    st = cli.ask_daemon('/status', timeout=10) or {}
    return next((r for r in st.get('accounts') or [] if r.get('slot') == slot), None)

def consent(r: dict) -> bool:
    asked = r['consent']
    T.page('recordings', called(r))
    T.say(f'the script asks this in the game of {called(r)}:')
    T.put()
    T.box(clean(asked.get('text') or ''))
    T.put()
    yes = T.choose([('1', 'i agree'), ('2', 'no, cancel')]) == '1'
    same = [x for x in (cli.ask_daemon('/status', timeout=10) or {}).get('accounts') or [] if x.get('consent') == asked and x['slot'] != r['slot']]
    if same:
        T.put()
        T.say(f'the same question waits {who(same)}. does your answer count there too?')
        T.put()
        if T.choose([('1', f'''yes, "{('i agree' if yes else 'no, cancel')}" there too'''), ('2', 'no, ask me there again')]) == '2':
            same = []
    for x in [r, *same]:
        res = cli.ask_daemon('/consent', {'account': str(x['slot']), 'version': asked.get('version'), 'yes': yes}) or {'error': "the phone part doesn't answer"}
        if res.get('ok'):
            T.item('ok', f"{called(x)}: {('you agreed' if yes else 'you said no, so bss closes there and keeps nothing')}")
        elif res.get('code') == 404 and 'account' not in str(res.get('error')):
            raise Trouble('this phone part is too old to pass your answer on', "press it in the game's own window")
        else:
            T.item('no', f"{called(x)}: {clean(res.get('error') or 'the answer did not arrive')}")
    return yes

def log_in(r: dict):
    slot, name = (r['slot'], called(r))
    if 'login' not in r:
        raise Trouble(f'this phone part is too old to help with the login of {name}', 'press "copy the link" in the game\'s own window and open it in the browser')
    state = login_of(slot, lambda now: now.get('state') in ('waits', 'in') or now.get('window'), "waiting for the game's login window", 'a few seconds', 60) or {}
    if state.get('state') == 'in':
        T.item('ok', f'{name} is logged in' + (f" as {clean(state['person'])}" if state.get('person') else ''))
        return
    if state.get('state') != 'waits':
        T.page('beeswarm67.sbs', name)
        T.say('the script wants to know who you are: one login with discord on beeswarm67.sbs. each account does that once.')
        T.put()
        T.choose([], first=('get the login link', f'the game of {name} makes it'))
        res = cli.ask_daemon('/login-link', {'account': str(slot)}) or {'error': "the phone part doesn't answer"}
        if not res.get('ok'):
            raise Trouble(clean(res.get('error') or 'the game gave no link'), "look into the game's own window, then try again")
        state = login_of(slot, lambda now: now.get('state') in ('waits', 'in'), 'waiting for the link', 'usually a few seconds', 45) or {}
        if not state.get('link') and state.get('state') != 'in':
            raise Trouble('the game made no link', 'press "copy the link" in its own window, then come back here')
    while state.get('state') == 'waits':
        T.page('beeswarm67.sbs', name)
        T.say('the page shows four letters. they must be these:')
        T.put()
        T.box(' '.join(clean(state.get('code') or '')), 'bold', middle=True)
        T.put()
        T.say('if they are others, close the page. if they fit, log in with discord there and press connect.')
        left = float(state.get('ends') or 0) - time.time()
        if left > 0:
            T.say(f"the link lasts {clock(left)} more minutes and only for you, so don't send it to anybody.", 'grey')
        T.put()
        if T.choose([('1', 'show the link', 'to open it on another phone or a pc')], first=("open it in this phone's browser", BACK_TO_BSS)) == '1':
            T.put()
            T.raw(str(state.get('link') or ''))
            T.put()
        else:
            show_page(str(state.get('link') or ''))
        got = login_of(slot, lambda now: now.get('state') != 'waits', 'waiting for your login', 'ctrl+c stops the waiting, not the login', max(30.0, left))
        if got is None:
            return
        if got and got.get('state') == 'in':
            T.item('ok', f'{name} is logged in' + (f" as {clean(got['person'])}" if got.get('person') else ''), small="if it doesn't play by itself, press start in its menu")
            return
        T.item('no', 'the link has run out', small='the game makes a new one: log in again from the first page')
        return

def login_of(slot, fine, what: str, usual: str, limit: float):

    def look(_b):
        now = (row_of(slot) or {}).get('login') or {}
        return now if fine(now) else None
    return T.wait(look, what, usual, limit=limit, every=1.5)

def help_page():
    T.page('help')
    T.table([('start all', 'opens every account that is signed in. bss keeps them playing: after a kick or a crash it joins again.'), ('stop all', 'closes them, and they stay closed.'), ('accounts', 'one account: open it, close it, sign it in.'), ('private server', 'where they play.'), ('clones', 'the copies of roblox. new ones after an update of roblox.'), ('this phone', "is everything ready, and the phone's settings.")])
    T.put()
    T.say('enter always takes the step bss thinks is next. b goes back, q leaves, and the games go on without this menu.')
    T.put()
    T.say('something broke? message me on discord:')
    T.raw(' https://discord.com/users/599705734002769920')
    T.put()
    if T.choose([('1', 'the words you can type instead', 'bss start, bss stop 2 ..')]) == '1':
        cli.show_help(cli.parser()[1])
        T.pause()
