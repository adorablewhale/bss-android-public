from urllib.parse import parse_qs, urlsplit
from bss_android.common import MAIN_PLACE_ID
INSTALL = 'curl -fsSL https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/install.sh | sh'
ADB_PAGE = 'https://developer.android.com/tools/releases/platform-tools'
ADB_COMMAND = 'winget install Google.PlatformTools'
STACKS_PAGE = 'https://www.bluestacks.com/download.html'
SITE = 'https://beeswarm67.sbs/'
SERVERS_PAGE = f'https://www.roblox.com/games/{MAIN_PLACE_ID}#!/game-instances'

def in_use(acc: dict) -> bool:
    return bool(acc.get('has_cookie') or acc.get('process') or (acc.get('userId') and acc.get('enabled')))

def lives_there(acc: dict) -> bool:
    return bool(acc.get('has_cookie') or (acc.get('userId') and acc.get('enabled')))

def names(rows: list[dict]) -> str:
    return ', '.join((str(a.get('name') or f"slot {a.get('slot')}") for a in rows))

def link_words(link) -> tuple[str, str | None]:
    text = str(link or '').strip().strip('"\'<>')
    if not text:
        return ('', 'paste the link first')
    if 'WARNING:-DO-NOT-SHARE' in text or 'ROBLOSECURITY' in text.upper():
        return ('', "careful, that is the login of an account and no server link. it wasn't saved. give it to nobody")
    if text.lower().startswith('roblox://'):
        code = next(iter(parse_qs(urlsplit(text).query).get('code', [])), '')
        return (f'https://www.roblox.com/share?code={code}&type=Server', None) if _is_code(code) else ('', 'that roblox link leads to no private server')
    if '://' not in text and text.lower().split('/')[0].endswith('roblox.com'):
        text = 'https://' + text
    try:
        url = urlsplit(text)
        host, asked = ((url.hostname or '').lower(), {k.lower(): v[0] for k, v in parse_qs(url.query).items()})
    except ValueError:
        return ('', 'that is no link')
    if url.scheme not in ('http', 'https'):
        return ('', 'that is no link. it begins with https://www.roblox.com/')
    if host != 'roblox.com' and (not host.endswith('.roblox.com')):
        return ('', f'that link leads to {host[:40]} and not to roblox. nothing was saved')
    path = url.path.rstrip('/').lower()
    if path.endswith(('/share', '/share-links')):
        if asked.get('type', 'server').lower() != 'server':
            return ('', 'that shares something else and not a private server. copy the link in the settings of your server')
        return (f"https://www.roblox.com/share?code={asked['code']}&type=Server", None) if _is_code(asked.get('code')) else ('', 'a part of the link is missing, copy it again')
    code = asked.get('privateserverlinkcode')
    if '/games/' in path + '/':
        place = path.split('/games/', 1)[1].split('/')[0]
        if place != str(MAIN_PLACE_ID):
            return ('', 'that is another game and not bee swarm simulator')
        return (f'https://www.roblox.com/games/{place}?privateServerLinkCode={code}', None) if _is_code(code) else ('', 'that is only the page of the game. the link of your own server is in the settings of that server, the lines above say where')
    return ('', 'that is a page of roblox, but not the link of a private server')

def _is_code(text) -> bool:
    return bool(text) and str(text).isascii() and all((c.isalnum() or c in '-_' for c in str(text)))

def steps(phone: dict, status: dict, missing: list[str] | None, browser: dict, kept: dict, first: bool=True) -> list[dict]:
    there = not status.get('away') and 'accounts' in status
    rows = status.get('accounts') or []
    ours, stacks = ([a for a in rows if lives_there(a)], phone.get('way') == 'stacks')
    inside_the_game = stacks or status.get('rights') == 'adb'
    public = bool(status.get('public') or phone.get('public'))
    out = []

    def step(name: str, title: str, done: bool, line: str, act: str | None=None, waits: bool=False):
        out.append({'id': name, 'title': title, 'state': 'done' if done else 'waits' if waits else 'yours', 'line': line, 'act': None if done else act})
    (_stacks if stacks else _phone)(step, phone, status, there, missing, first)
    made = out[-1]['state'] == 'done'
    reached = there or phone['state'] == 'ok'
    step('accounts', 'your roblox accounts', bool(ours), names(ours) if ours else 'open the game and tap quick log in inside it. no password goes through the helper' if inside_the_game else f"sign in once for every account. {browser['why']}" if browser.get('exe') else browser['why'], 'accounts' if there and made else None)
    without = [a for a in ours if not a.get('has_vip')]
    linked = bool(ours) and (not without) or bool(kept.get('no_link'))
    step('link', 'your private server', linked, 'they play on public servers' if linked and without else 'all accounts join it' if linked else 'one link for all accounts, so they play together and nobody else comes in', 'link' if there else None)
    locked = [a for a in rows if a.get('needs_key')]
    unlocked = [a for a in ours if a.get('presence_age_s') is not None or (a.get('login') or {}).get('state') in ('in', 'waits', 'asks')]
    opened = [a for a in ours if a.get('process')]
    step('key', "delta's key", bool(unlocked or kept.get('played')) and (not locked), 'it is in' if not locked and (unlocked or kept.get('played')) else f"delta asks for its key in the game of {names(locked[:1])}. the helper opens delta's page in your browser, you do the ads there" if locked else 'the game is starting. its window stays grey for about half a minute, that is normal. then delta asks for its key' if opened else 'open the first game. delta asks for its key there', ('key' if locked else None if opened else 'open') if ours else None, waits=bool(opened) and (not locked))
    said = [a.get('login') or {} for a in ours]
    if public or any((x.get('state', 'none') != 'none' or x.get('window') for x in said)):
        asked = [a for a in ours if a.get('consent') or (a.get('login') or {}).get('state') in ('asks', 'waits') or (a.get('login') or {}).get('window')]
        inside = [a for a in ours if (a.get('login') or {}).get('state') == 'in']
        done = bool(ours) and len(inside) == len(ours)
        step('connect', 'log the script in', done, 'logged in with discord' if done else f'{names(asked)}: the question stands at the top of this page' if asked else f'{len(inside)} of {len(ours)} are in. every account does it once, in its open game' if inside else 'the open game asks two things. they come up at the top of this page by themselves, nothing has to be found in the game', 'ask', waits=not asked)
    playing = [a for a in ours if a.get('running')] if public else opened
    step('start', 'start', bool(playing), f"{names(playing)} {('plays' if len(playing) == 1 else 'play')}" if playing else f"in each game choose play for me or by hand, then press start in the menu of bss. on a small screen tap the panel, that opens the menu. after that {('the helper' if stacks else 'the phone')} keeps them going" if opened and public else 'open all games. then choose play for me or by hand in each of them, and press start in the menu of bss' if public else 'opens the game of every account that is switched on', 'open-all' if ours and (not opened) else None, waits=bool(opened))
    if not reached:
        for s in out[1:]:
            s.update(state='done' if s['state'] == 'done' else 'waits', act=None)
    if first:
        return out
    again = {'phone': True, 'delta': there, 'key': bool(locked)}
    return [s for s in out if again.get(s['id']) and s['state'] != 'done']

def _stacks(step, phone: dict, status: dict, there: bool, _missing, _first: bool):
    line, act, waits = {'no-stacks': ('bluestacks is an android in a window on this pc, and your games run in it. it costs nothing', 'get-stacks', False), 'stacks-off': ('one switch in bluestacks lets the helper in. it is the only thing you set there', 'stacks-adb', False), 'stacks-closed': ('bluestacks is closed', 'open-stacks', False), 'stacks-starts': ('its android is starting, that takes about half a minute', None, True), 'no-adb': ('this pc has no adb yet, the small program from google that the helper talks to bluestacks with', 'adb', False)}.get(phone['state'], (phone['words'], None, True))
    step('phone', 'bluestacks', there, phone['name'] if there else line, act, waits)
    rows = status.get('accounts') or []
    new = [a for a in rows if (a.get('stack') or {}).get('state') == 'new' or a.get('installed') is False]
    called = ' and '.join((str((a.get('stack') or {}).get('name') or f"window {a.get('slot')}") for a in new))
    step('delta', 'roblox with delta', there and bool(rows) and (not new), 'delta is in every window' if there and rows and (not new) else f'puts delta and the loader of bss into {called}, about a minute for each' if new else 'one press puts delta and the loader of bss into bluestacks', 'stack_setup' if there else None)

def _phone(step, phone: dict, status: dict, there: bool, missing: list[str] | None, first: bool):
    state = phone['state']
    if there and status.get('rights') != '':
        step('phone', 'your phone', True, phone['name'])
    elif there:
        step('phone', 'your phone', False, 'bss runs there but may do nothing yet. look at its screen: when it asks about root or usb debugging, allow it', 'start')
    elif state in ('ok', 'direct'):
        step('phone', 'your phone', False, f"{phone['name']} is connected. bss doesn't run on it yet" if state == 'ok' and first else f"{phone['name']} is connected, but bss isn't running there. that happens when the phone was restarted" if state == 'ok' else f"nothing answers at {phone['name']}. is the phone on?", 'setup' if state == 'ok' else 'start')
    else:
        step('phone', 'your phone', False, {'no-adb': 'this pc has no adb yet, the small program from google that talks to phones. the helper does everything with it', 'no-device': 'type the address for adb that ugphone shows for your cloud phone. a phone of your own goes with a cable and needs no address', 'choose': 'more than one is connected. which one has the games?'}.get(state, phone['words']), 'adb' if state == 'no-adb' else 'connect', waits=state == 'looking')
    made = there and (not missing)
    step('delta', 'roblox with delta', made, 'the copies are on the phone' if made else "every account gets a copy of roblox of its own, made on the phone from delta's app" if there else 'one copy of roblox for every account', 'copies' if there else None)
