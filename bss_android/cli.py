import argparse
import contextlib
import difflib
import errno
import io
import json
import os
import re
import sqlite3
import sys
import time
import traceback
import urllib.error
import urllib.request
from . import __version__, boot, load, logbook, look
from .apk_cloner import FULL, CloneError, build_and_install_clones, disk_full, ensure_apk_tools, find_local_apks, get_installed_clones, open_page, sha256_file, tidy, wait_for_new_apk
from .common import _HOME, CONFIG_PATH, DATA_DIR, DELTA_AUTOEXEC, DELTA_WORKSPACE, MAIN_PLACE_ID, MAX_CLONES, PUBLIC_BUILD, REPO_DIR, edit_config, find_account, is_android, like_its_folder, load_config, load_state, rights, run_root, run_sh, save_state
from .cookie_login import export_cookie_from_clone, find_user
from .door import password
from .look import Back, Leave, clean, clock
from .optimize import DELTA_CONFIG_PATH, apply_optimizations, display, ensure_delta_config, restart_first, restore, room_for
from .supervisor import account_change, collect_status, has_login, keep_awake, normalize_vip_uri, places, read_ram, resize_pkg_window, run_server_and_watchdog, sign_in, stop_account, sync_autoexec
PORT = 8775
START = f'{REPO_DIR}/bss_android/start_daemon.sh'.replace('\\', '/')
RESTART_PHONE = 'restart the phone once: android only lets apps into windows after that'
NO_ROOT_LOGIN = "this device gives no root, so bss can't put a login into a game"
T = look.Screen()

class Trouble(SystemExit):

    def __init__(self, what: str, do: str=''):
        super().__init__(f'{what}. {do}' if do else what)
        self.what, self.do = (str(what), do)

def ask_daemon(path: str, body: dict | None=None, timeout: float=5, _word: str='') -> dict | None:
    req = urllib.request.Request(f'http://127.0.0.1:{PORT}{path}', None if body is None else json.dumps(body).encode(), {'Authorization': f'Bearer {_word}'} if _word else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            got = json.load(r)
            return got if isinstance(got, dict) else None
    except urllib.error.HTTPError as e:
        with e:
            if e.code == 403 and (not _word):
                return ask_daemon(path, body, timeout, password())
            try:
                return {'ok': False, 'code': e.code, **json.load(e)}
            except (ValueError, TypeError):
                return {'ok': False, 'code': e.code, 'error': f'the phone part answered {e.code}'}
    except (OSError, ValueError):
        return None

def need_rights() -> str:
    try:
        have = rights()
    except TimeoutError:
        have = ''
    if not have:
        raise Trouble('bss gets no root on this phone', "allow termux in the phone's root app (magisk, kernelsu: superuser), then try again. on an emulator without root switch on adb in its settings")
    return have

def config() -> dict:
    try:
        return load_config()
    except json.JSONDecodeError as e:
        raise Trouble(f"accounts.json can't be read, line {e.lineno} is spoiled", f'correct it, or delete it and begin anew: {CONFIG_PATH}') from None

def pick(cfg: dict, selector: str) -> dict:
    acc = find_account(cfg, selector)
    if not acc:
        there = ', '.join((f"{a['slot']} ({a.get('name')})" if a.get('name') else str(a['slot']) for a in cfg.get('accounts', [])))
        raise Trouble(f'there is no account "{clean(selector)[:30]}"', f"these are there: {there or 'none'}")
    return acc

def apps() -> set[str]:
    return set(re.findall('^package:([\\w.]+)', run_root('pm list packages').stdout or '', re.M))

def need_clone(acc: dict):
    if acc['pkg'] not in apps():
        raise Trouble(f"clone {acc['slot']} isn't made yet", 'bss update makes it')

def give_back():
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    for base, _dirs, files in os.walk(DATA_DIR):
        like_its_folder(base)
        for f in files:
            like_its_folder(os.path.join(base, f))
    like_its_folder(CONFIG_PATH)

def overview() -> dict:
    cfg = config()
    said = ask_daemon('/status', timeout=10)
    up = bool(said and 'accounts' in said)
    st = said if up else collect_status(cfg)
    rows = st['accounts']
    if is_android() and any((r.get('installed') is None for r in rows)):
        there = apps() if rights() else None
        for r in rows:
            r['installed'] = r.get('pkg') in there if there else r.get('installed')
    return {'cfg': cfg, 'up': up, 'error': (said or {}).get('error') if not up else None, 'rows': rows, 'ram': st.get('ram') or {}, 'restart': bool(said.get('restart_phone')) if up else restart_first(), 'awake': bool((cfg.get('supervisor') or {}).get('keep_awake', True))}

def called(row: dict) -> str:
    return clean(row.get('name') or f"clone {row.get('slot')}")

def fresh(row: dict) -> bool:
    age = row.get('presence_age_s')
    return bool(row.get('process')) and age is not None and (age < 60)

def state_of(row: dict, up: bool=True) -> tuple[str, str, str]:
    login, doing = (row.get('login') or {}, clean(row.get('doing') or ''))
    if row.get('installed') is False:
        return ('todo', 'not made yet', '')
    if not row.get('has_cookie'):
        return ('todo', 'nobody signed in' + (', but open' if row.get('process') else ''), '')
    if not row.get('process'):
        if row.get('enabled'):
            return ('wait', 'closed, bss starts it again', '') if up else ('todo', 'closed', '')
        return ('todo', 'off', '')
    if row.get('consent'):
        return ('you', 'asks about recordings', 'ask')
    if login.get('state') == 'waits' or login.get('window'):
        return ('you', 'waits for your discord login', 'login')
    if row.get('needs_key'):
        return ('you', "wants delta's key", 'key')
    if not fresh(row):
        return ('wait', 'loading' if row.get('enabled') else 'open, nobody looks after it', '')
    if row.get('visiting'):
        return ('ok', f"on a trip: {clean(row['visiting'])}", '')
    if row.get('disconnected') or row.get('wrongPlace'):
        return ('wait', 'lost the game, joins again', '')
    if doing.startswith('waits for you'):
        return ('you', 'asks you something in its window', 'login')
    if row.get('running') is False:
        return ('you', 'paused: press start in its menu', 'look') if row.get('phase') else ('wait', doing or 'loading', '')
    return ('ok', doing or 'plays', '')

def plays(row: dict) -> bool:
    return fresh(row) and state_of(row)[0] == 'ok'

def short(n) -> str:
    if not isinstance(n, (int, float)):
        return ''
    for size, sign in ((1000000000000000.0, 'q'), (1000000000000.0, 't'), (1000000000.0, 'b'), (1000000.0, 'm'), (1000.0, 'k')):
        if abs(n) >= size:
            v = n / size
            return f'{v:.{(0 if abs(v) >= 100 else 1 if abs(v) >= 10 else 2)}f}{sign}'
    return f'{n:.0f}'

def show_accounts(rows: list[dict], up: bool):
    wide = T.width >= 72
    for row in rows:
        mark, words, _needs = state_of(row, up)
        name, open_ = (called(row), bool(row.get('process')))
        honey = short(row.get('honey')) if open_ and fresh(row) else ''
        rate = f"{short(row['honeyPerHour'])} an hour" if honey and row.get('honeyPerHour') else ''
        sign = T.style(look.MARKS[mark], 'bold' if mark == 'you' else 'grey')
        head = f" {sign} {row.get('slot')}  "
        if wide:
            room = T.width - 6 - 22 - 8 - 17
            words = words if len(words) <= room else look.wrap(words, room - 2)[0] + ' ..'
            tail = f'{honey:>8}' + T.style(f'{rate:>17}', 'grey') if honey else ''
            T.put(head + T.style(f'{name[:20]:<22}', 'bold' if open_ else None) + T.style(f'{words:<{room}}' if tail else words, None if mark in ('you', 'ok') else 'grey') + tail)
            continue
        room = T.width - 6 - len(name) - len(honey)
        T.put(head + T.style(name, 'bold' if open_ else None) + (' ' * room + honey if honey and room > 1 else ''))
        for line in look.wrap(words + (f', {rate}' if rate else ''), T.width - 6):
            T.put(' ' * 6 + T.style(line, None if mark == 'you' else 'grey'))

def sum_up(s: dict):
    n, need = (sum((plays(r) for r in s['rows'])), sum((state_of(r, s['up'])[0] == 'you' for r in s['rows'])))
    ram = s['ram']
    there = sum((bool(r.get('has_cookie') or r.get('process')) for r in s['rows']))
    left = (f'{n} of {there} play' if n else 'nobody plays') + (f", {need} need{('s' if need == 1 else '')} you" if need else '')
    right = f"memory {(ram['total_mb'] - ram['free_mb']) / 1024:.1f} of {ram['total_mb'] / 1024:.1f} gb" if ram.get('total_mb') else ''
    T.pair(left, right, style='bold')
    if s.get('error'):
        T.item('no', f"the phone part doesn't answer: {clean(s['error'])}")
    elif not s['up']:
        T.item('no', "the phone part doesn't run, so nobody looks after the games: bss up")
    if s['restart']:
        T.item('you', RESTART_PHONE)

def cmd_status(_args):
    s = overview()
    T.put()
    sum_up(s)
    T.put()
    show_accounts(s['rows'], s['up'])
    T.put()

def cmd_update(args):
    need_rights()
    copies = getattr(args, 'copies', None)
    try:
        cfg = change_count(copies)[0] if copies is not None else first_clones(config())
        make_clones(cfg, args)
    except CloneError as e:
        raise Trouble("the clones aren't finished", str(e)) from None
    finally:
        give_back()

def make_clones(cfg: dict, args):
    slots = [a for a in cfg['accounts'] if a.get('enabled') or not getattr(args, 'enabled_only', False)]
    have = {c['pkg']: c.get('versionName') for c in get_installed_clones([a['pkg'] for a in slots]) if c.get('installed')}
    path = getattr(args, 'apk', None)
    if path and (not os.path.isfile(path)):
        raise Trouble(f'there is no file {path}', "without --apk bss looks into the phone's downloads")
    if not path:
        found = get_delta(cfg, bool(getattr(args, 'download', False)))
        old = [v for v in have.values() if version(v) > version(found.get('version'))]
        if old:
            raise Trouble(f"the delta in your downloads ({found['version']}) is older than the clones on the phone ({old[0]})", "bss update --download opens delta's page and waits for the newest one")
        path, state = (found['path'], load_state())
        made = state.get('made_from') or {}
        if not getattr(args, 'force', False):
            slots = [a for a in slots if a['pkg'] not in have or (made.get(a['pkg']) or state.get('last_base_sha256')) != found['sha256']]
        if not slots:
            T.item('ok', f'all {len(have)} clones are made from this delta already')
            T.say('for a newer one: bss update --download', 'grey', 3)
            return
    ensure_room()
    n, finished = (len(slots), [])
    with T.busy(f"making {n} {('clone' if n == 1 else 'clones')}", 'about a minute for each, longer on a slow phone. keep termux open on the screen') as b:

        def heard(line: str):
            m = re.match('(building|installing) .*?(\\d+)$', line)
            if m and m.group(1) == 'building':
                note_made(slots[:len(finished)], path)
                finished.append(int(m.group(2)))
            step = 2 * len(finished) - (m.group(1) == 'building') if m else 0
            b.step(step, 1 + 2 * n, re.sub('installing \\S*?(\\d+)$', 'installing clone \\1', line.split(',')[0]))
        try:
            with listening(heard):
                res = build_and_install_clones(path, slots, install=True)
        except CloneError as e:
            raise CloneError(FULL if 'No space left' in str(e) else str(e)) from None
        finally:
            tidy([int(a['slot']) for a in slots])
    note_made(slots, path)
    if is_android():
        missing = sorted((int(a['slot']) for a in cfg['accounts'] if a['pkg'] not in apps()))
        if missing and (not getattr(args, 'enabled_only', False)):
            raise Trouble(f"android doesn't show clone {', '.join(map(str, missing))}", 'try again: bss update')
    T.item('ok', f"{n} {('clone is' if n == 1 else 'clones are')} ready, roblox {res['base'].get('version') or ''}".rstrip())

class Lines(io.TextIOBase):

    def __init__(self, heard):
        self.heard, self.rest = (heard, '')

    def write(self, text: str) -> int:
        *lines, self.rest = (self.rest + text).split('\n')
        for line in filter(None, lines):
            self.heard(line)
        return len(text)

@contextlib.contextmanager
def listening(heard):
    was, T._out = (T._out, T.out)
    try:
        with contextlib.redirect_stdout(Lines(heard)):
            yield
    finally:
        T._out = was

def note_made(slots: list[dict], path: str):
    if slots:
        state, sha = (load_state(), sha256_file(path))
        save_state({**state, 'made_from': {**(state.get('made_from') or {}), **{a['pkg']: sha for a in slots}}})

def version(text) -> tuple[int, ...]:
    return tuple((int(x) for x in re.findall('\\d+', str(text or ''))))

def ensure_room():
    with T.busy('getting the tools that make clones'):
        tools = ensure_apk_tools(download=True)
    if not tools['ok']:
        raise CloneError('missing: ' + ', '.join(tools['missing']))

def get_delta(cfg: dict, newer: bool=False) -> dict:
    delta = cfg.get('delta') or {}
    folder = delta.get('download_dir') or '/sdcard/Download'
    with T.busy(f'looking for delta in {folder}'):
        apks = find_local_apks(folder)
    found = apks[0] if apks and apks[0]['has_delta'] else None
    if found and (not newer):
        T.item('ok', f"found {os.path.basename(found['path'])}" + (f", roblox {found['version']}" if found.get('version') else ''))
        return found
    if apks and (not found):
        name = os.path.basename(apks[0]['path'])
        T.item('no', f"{name} isn't whole, its download stopped halfway" if apks[0].get('error') else f"{name} is roblox without delta, that can't run scripts")
    page = delta.get('android_page')
    if not page:
        raise Trouble(f'there is no delta in {folder}', 'put its apk there, or name it: bss update --apk <file>')
    if open_page(page):
        T.item('next', "delta's page is open in the browser. download delta for android there")
    else:
        T.item('next', "no browser would open delta's page. open it yourself and download delta for android:")
        T.raw(page)
    with T.busy('waiting for it to arrive in the downloads', 'then this goes on by itself. up to 15 minutes, ctrl+c stops it'):
        found = wait_for_new_apk(folder, {a['sha256'] for a in apks}, timeout=900)
    if not found:
        raise Trouble(f"no {('newer ' if newer else '')}delta arrived in {folder}", 'download it, then type bss update')
    T.item('ok', f"{os.path.basename(found['path'])} is here")
    return found

def first_clones(cfg: dict) -> dict:
    if load_state().get('count') == len(cfg['accounts']) or any((a['pkg'] in apps() for a in cfg['accounts'])):
        return cfg
    ram = read_ram()['total_mb']
    n = room_for(ram) or 1
    if ram:
        T.say(f"this phone has {ram / 1024:.1f} gb of memory, enough for about {n} {('game' if n == 1 else 'games')} at once.")
    if sys.stdin and sys.stdin.isatty():
        T.say('every account needs a clone of its own.')
        while True:
            said = T.ask(f'how many clones? enter is {n}:')
            if not said:
                break
            if said.isdigit() and 1 <= int(said) <= MAX_CLONES:
                n = int(said)
                break
            T.say(f'a number from 1 to {MAX_CLONES}', 'grey')
    return set_clones(n)

def set_clones(n: int) -> dict:
    n = max(1, min(MAX_CLONES, n))

    def change(cfg):
        prefix = cfg.get('delta', {}).get('package_prefix', 'com.roblox.clien')
        have = {int(a['slot']): a for a in cfg.get('accounts', [])}
        shared = cfg.get('globalVipLink') or ''
        cfg['accounts'] = [have.get(i) or {'slot': i, 'name': '', 'role': 'alt', 'userId': None, 'pkg': f'{prefix}{i}', 'enabled': False, 'vipLink': shared} for i in range(1, n + 1)]
    cfg = edit_config(change)
    save_state({**load_state(), 'count': n})
    return cfg

def change_count(n: int) -> tuple[dict, list[dict]]:
    if not 1 <= n <= MAX_CLONES:
        raise Trouble(f"{n} clones can't be", f'1 to {MAX_CLONES}')
    gone = [a for a in config()['accounts'] if int(a['slot']) > n]
    on = [a['slot'] for a in gone if a.get('enabled')]
    if on:
        raise Trouble(f"clone {', '.join(map(str, on))} still plays", 'stop first what shall go: ' + ', '.join((f'bss stop {s}' for s in on)))
    return (set_clones(n), gone)

def cmd_clones(args):
    before = len(config()['accounts'])
    if args.count is None:
        room = room_for(read_ram()['total_mb'])
        T.say(f"{before} {('clone' if before == 1 else 'clones')}." + (f' the memory is enough for about {room} at once.' if room else ''))
        T.say('change it: bss clones <number>', 'grey')
        return
    _cfg, gone = change_count(args.count)
    T.item('ok', f"{args.count} {('clone' if args.count == 1 else 'clones')} now")
    if gone:
        T.say('the apps of the others stay on the phone until you uninstall them', 'grey', 3)
    if args.count > before:
        T.say('make the new ones: bss update', 'grey', 3)

def cmd_login(args):
    cfg = config()
    acc = pick(cfg, args.account)
    have = need_rights()
    need_clone(acc)
    if getattr(args, 'app', False):
        take_from_app(acc, have)
        return
    if have != 'root':
        raise Trouble(NO_ROOT_LOGIN, f"sign in inside the game's own window, then type bss login {acc['slot']} --app")
    cookie = getattr(args, 'cookie', None) or None
    if not cookie:
        T.say(f"paste the .ROBLOSECURITY cookie of the account for clone {acc['slot']}. it stays invisible, then press enter.")
        cookie = T.ask('cookie:', hidden=True)
    was_on = bool(acc.get('enabled')) and bool(ask_daemon('/'))
    if was_on:
        ask_daemon('/control', {'action': 'stop', 'account': str(acc['slot'])}, 30)
    try:
        with T.busy('asking roblox whose login this is, and putting it into the clone'):
            res = sign_in(acc, cookie, keep_name=False)
    finally:
        if was_on:
            ask_daemon('/control', {'action': 'launch', 'account': str(acc['slot'])}, 120)
    if not res.get('ok'):
        raise Trouble(f"nobody was signed in: {res.get('error') or 'the login could not be written into the app'}", '' if res.get('error') else f"open the clone once (bss start {acc['slot']}), then try again")
    signed_in(acc, res)

def take_from_app(acc: dict, have: str):
    if have == 'root':
        res = export_cookie_from_clone(acc['pkg'])
        if not res.get('ok'):
            raise Trouble(f"clone {acc['slot']}: {res.get('error')}", f"open it (bss start {acc['slot']}), sign in there, wait half a minute, then try this again")
    else:
        if not (sys.stdin and sys.stdin.isatty()):
            raise Trouble(NO_ROOT_LOGIN, 'type this in termux, it asks for the name of the account')
        res = find_user(T.ask('the roblox name of the account you signed in there:'))
        if not res.get('ok'):
            raise Trouble(str(res.get('error')), f"then again: bss login {acc['slot']} --app")
    edit_config(lambda c: find_account(c, acc['pkg']).update(userId=res['userId'], name=res['name'], signedIn=True))
    signed_in(acc, res)

def signed_in(acc: dict, res: dict):
    T.item('ok', f"clone {acc['slot']} is {clean(res.get('name'))} now")
    twice = [a['slot'] for a in config()['accounts'] if a['pkg'] != acc['pkg'] and a.get('userId') and (a.get('userId') == res.get('userId'))]
    if twice:
        T.item('you', f'clone {twice[0]} has the same account. roblox lets it play in one place only, the other one gets thrown out')
NOT_A_LINK = 'copy it on roblox.com: bee swarm simulator, servers, your private server, the three dots, configure, copy link'

def link_trouble(link: str) -> str | None:
    link = link.strip()
    place, kind = (re.search('/games/(\\d+)', link), re.search('[?&]type=(\\w+)', link))
    if not re.match('(?:https?://)?(?:www\\.|web\\.)?roblox\\.com/|roblox://', link, re.I):
        return 'that is no link of roblox'
    if place and int(place.group(1)) != MAIN_PLACE_ID:
        return 'that link belongs to another game, not to bee swarm simulator'
    if kind and kind.group(1).lower() != 'server':
        return 'that is an invitation, not the link of a private server'
    if not normalize_vip_uri(link):
        return 'that is a page of roblox, but not the link of a private server'
    return account_change({'vipLink': link})[1]

def short_link(link) -> str:
    code = re.search('code=([\\w-]+)', normalize_vip_uri(link) or '', re.I)
    return f'its link ends with {code.group(1)[-4:]}' if code else 'none'

def shared_link(cfg: dict) -> str:
    if 'globalVipLink' in cfg:
        return str(cfg['globalVipLink'] or '')
    links = [a['vipLink'] for a in cfg.get('accounts', []) if not a.get('vipOwn') and normalize_vip_uri(a.get('vipLink'))]
    return max(links, key=links.count, default='')

def set_link(who: str, link: str) -> tuple[dict, list[dict]]:
    link = '' if link.strip().lower() in ('none', 'off', 'remove') else link.strip()
    if link:
        wrong = link_trouble(link)
        if wrong:
            raise Trouble(wrong, NOT_A_LINK)
    pkg = None if who == 'all' else pick(config(), who)['pkg']

    def change(cfg):
        shared = shared_link(cfg)
        if pkg is None:
            cfg['globalVipLink'] = shared = link
        for a in cfg['accounts']:
            if a['pkg'] == pkg:
                a.pop('vipOwn', None)
                a['vipLink'] = link or shared
                if link:
                    a['vipOwn'] = True
            elif pkg is None and (not a.get('vipOwn')):
                a['vipLink'] = shared
    cfg = edit_config(change)
    return (cfg, [a for a in cfg['accounts'] if a.get('vipOwn')] if pkg is None else [])

def cmd_link(args):
    who, link = (args.account, args.link)
    if who is None:
        show_links(config())
        return
    if link is None:
        if re.fullmatch('\\d{1,2}', who) or who == 'all' or find_account(config(), who):
            raise Trouble('the link is missing', f"it goes like this: bss link {who} '<link>'. to take it away: bss link {who} none")
        who, link = ('all', who)
    cfg, kept = set_link(who, link)
    if who == 'all':
        T.item('ok', 'saved, every account joins this private server' if cfg.get('globalVipLink') else 'removed, they join public servers now')
        if kept:
            T.say(f"account {', '.join((str(a['slot']) for a in kept))} kept its own link. bss link {kept[0]['slot']} none gives it this one too", 'grey', 3)
    else:
        acc = pick(cfg, who)
        T.item('ok', f"account {acc['slot']} joins its own private server now" if acc.get('vipOwn') else f"account {acc['slot']} joins the same server as the others" if acc.get('vipLink') else f"account {acc['slot']} joins public servers now")
    T.say('it counts from the next start on', 'grey', 3)

def show_links(cfg: dict):
    shared = shared_link(cfg)
    T.say(f'private server for all accounts: {short_link(shared)}')
    for a in cfg['accounts']:
        if a.get('vipOwn'):
            T.say(f"account {a['slot']} has its own: {short_link(a.get('vipLink'))}")
    if not shared:
        T.say('without one the accounts join public servers', 'grey')

def cmd_start(args):
    cfg = config()
    everybody = args.account == 'all'
    targets = [a for a in cfg['accounts'] if a.get('enabled')] if everybody else [pick(cfg, args.account)]
    if everybody and (not targets):
        targets = [a for a in cfg['accounts'] if has_login(a)]
    if not targets:
        raise Trouble(*('nobody is signed in yet', 'bss login 1 signs the first account in'))
    start_by_daemon(targets, cfg, getattr(args, 'restart', False))

def start_by_daemon(targets: list[dict], cfg: dict, restart: bool):
    if not ask_daemon('/'):
        cmd_up(None)
    failed = 0
    for acc in targets:
        name = f"clone {acc['slot']}" + (f", {clean(acc['name'])}" if acc.get('name') else '')
        with T.busy(f'opening {name}', 'usually 5 to 10 seconds' if T.live or acc is targets[0] else ''):
            res = ask_daemon('/control', {'action': 'launch', 'account': str(acc['slot']), 'force': restart}, timeout=120) or {'error': "the phone part doesn't answer. bss up starts it again"}
        for word in res.get('changed') or []:
            T.say(f'changed on this phone: {word}. bss restore puts it back', 'grey', 3)
        if not res.get('ok'):
            failed += 1
            T.item('no', f"{name} didn't open: {res.get('error') or 'android refused it'}")
        else:
            T.item('ok', f'{name} is open', small=str(res.get('note') or ''))
    if failed == len(targets):
        raise SystemExit(1)
    if restart_first():
        T.item('you', RESTART_PHONE)
    if not (cfg.get('supervisor') or {}).get('keep_awake', True):
        T.item('info', 'when the screen goes off, roblox leaves the game half a minute later. bss awake on keeps it on')
    if not any((normalize_vip_uri(a.get('vipLink')) for a in targets)):
        T.item('info', "without the link of a private server they join public ones. bss link all '<link>' changes that")

def switch(accounts: list[dict], on: bool) -> dict:
    pkgs = {a['pkg'] for a in accounts}

    def change(cfg):
        for a in cfg.get('accounts', []):
            if a.get('pkg') in pkgs:
                a['enabled'] = on
    return edit_config(change)

def cmd_stop(args):
    cfg = config()
    targets = cfg['accounts'] if args.account == 'all' else [pick(cfg, args.account)]
    need_rights()
    was = {a['pkg'] for a in targets if a.get('enabled')}
    switch(targets, False)
    refused = []
    for acc in targets:
        if not stop_account(acc['pkg']):
            refused.append(str(acc['slot']))
        elif args.account != 'all' or acc['pkg'] in was:
            T.item('ok', f"{acc['slot']} {clean(acc.get('name') or '')}".rstrip() + ' is closed and stays closed')
    if refused:
        raise Trouble(f"android didn't close clone {', '.join(refused)}", "close it by hand, bss won't open it again")
    if args.account == 'all' and (not was):
        T.item('ok', 'all games are closed')

def cmd_tile(args):
    need_rights()
    cfg = config()
    on = [a for a in cfg['accounts'] if a.get('enabled')]
    done = 0
    for acc in on[:args.count] if getattr(args, 'count', None) else on:
        bounds = places(cfg, on[:args.count] if getattr(args, 'count', None) else on)[acc['pkg']]
        fine = resize_pkg_window(acc['pkg'], bounds)
        done += fine
        T.item('ok' if fine else 'no', f"clone {acc['slot']} " + ('is in its place' if fine else 'has no window, it is closed or this phone allows no windows'))
    if not on:
        raise Trouble('no account is on', 'bss start opens the games')

def cmd_optimize(_args):
    need_rights()
    res = apply_optimizations(config())
    if not res['ok']:
        raise Trouble(f"android refused some of the settings: {clean(res.get('stderr') or 'it did not say why')[:160]}", 'bss doctor shows what is missing')
    T.item('ok', f"the phone is set up for the games, the screen is {res['display']}")
    for word in res['changed']:
        T.say(f'changed: {word}. bss restore puts it back', 'grey', 3)
    if res.get('restart_phone'):
        T.item('you', RESTART_PHONE)

def cmd_restore(_args):
    need_rights()
    res = ask_daemon('/control', {'action': 'restore'}, 60) or restore()
    if not res.get('ok'):
        raise Trouble(str(res.get('error') or 'android refused it'))
    T.item('ok', "the phone's settings are as they were before bss")

def cmd_awake(args):
    if args.on is None:
        on = bool((config().get('supervisor') or {}).get('keep_awake', True))
        T.say(f"the screen {('stays on' if on else 'may go off')}. change it: bss awake {('off' if on else 'on')}")
        return
    need_rights()
    if not keep_awake(args.on == 'on').get('ok'):
        raise Trouble('android refused to change that', "try again, or set it in android's own settings: display, screen timeout")
    T.item('ok', 'the screen stays on while the phone runs' if args.on == 'on' else 'the screen goes off when android wants it to. the games stop half a minute after that')

def cmd_up(_args):
    have = need_rights()
    with T.busy('starting the phone part', 'usually a few seconds'):
        try:
            r = (run_sh if have == 'adb' else run_root)(f'sh {START}', timeout=60)
        except TimeoutError:
            raise Trouble("root didn't answer", "look at the phone's screen, it may be asking you. then try again") from None
    if 'started' not in (r.stdout or '').split():
        why = clean(' '.join(((r.stdout or '') + (r.stderr or '')).split()))[-300:]
        raise Trouble(f"the phone part didn't start: {why or 'root said no'}", 'bss doctor shows what is missing')
    T.item('ok', 'the phone part runs and looks after the games')

def cmd_down(_args):
    have, ran = (need_rights(), bool(ask_daemon('/')))
    (run_sh if have == 'adb' else run_root)("pkill -f 'bss_android.cli [d]aemon'")
    time.sleep(1 if ran else 0)
    if ask_daemon('/'):
        raise Trouble('the phone part still runs', 'try again. a restart of the phone ends it too')
    T.item('ok', 'the phone part is stopped' if ran else "it wasn't running")
    if ran:
        T.say('open games go on, but nobody looks after them. bss up starts it again', 'grey', 3)

def cmd_boot(_args):
    need_rights()
    res = boot.install()
    if not res['ok']:
        raise Trouble(res['error'])
    T.item('ok', 'bss starts with the phone now', small=res['note'] or f"the file {res['path']} does that")

def find_out(fix: bool=False) -> dict:
    cfg = config()
    try:
        have = rights()
    except TimeoutError:
        have = ''
    problems = []
    if fix and have:
        for step in (None, ensure_delta_config, lambda: sync_autoexec(None)):
            try:
                step and step()
            except (OSError, TimeoutError) as e:
                problems.append(FULL_DISK if disk_full(e) else f'{type(e).__name__}: {e}')
    try:
        tools = ensure_apk_tools(download=fix)
    except (OSError, CloneError) as e:
        tools = {**ensure_apk_tools(download=False), 'error': str(e) or type(e).__name__}

    def there(path: str) -> bool:
        return os.path.isfile(path) or (bool(have) and run_root(f"[ -f '{path}' ] && echo ok").stdout.strip() == 'ok')
    accounts = cfg.get('accounts', [])
    clones = get_installed_clones([a['pkg'] for a in accounts]) if have else [{'pkg': a['pkg']} for a in accounts]
    st = ask_daemon('/status')
    ram = read_ram()['total_mb']
    found = {'version': __version__, 'running': (st or {}).get('version'), 'root': have == 'root', 'rights': have, 'apkTools': tools, 'deltaConfig': there(DELTA_CONFIG_PATH), 'autoexec': there(f'{DELTA_AUTOEXEC}/bss_loader.luau'), 'daemon': bool(st and 'accounts' in st), 'clones': [{'pkg': c['pkg'], 'installed': c.get('installed'), 'version': c.get('versionName')} for c in clones], 'signedIn': [a['slot'] for a in accounts if has_login(a)], 'links': [a['slot'] for a in accounts if normalize_vip_uri(a.get('vipLink'))], 'screen': list(display(cfg)) if have else None, 'ramMb': ram, 'roomFor': room_for(ram), 'boot': boot.installed() if have else None, 'restartPhone': restart_first() if have else False, 'keepAwake': bool((cfg.get('supervisor') or {}).get('keep_awake', True)), 'problems': problems}
    return found
FULL_DISK = "the phone's storage is full"

def in_lines(d: dict) -> list[tuple[bool | None, str]]:
    made = [c for c in d['clones'] if c['installed']]
    tools = d['apkTools']
    old = d['daemon'] and d.get('running') not in (None, d['version'])
    lines = [(None, f"this is bss {d['version']}"), (bool(d['rights']), 'root works' if d['rights'] == 'root' else "no root, so bss uses adb's rights. that is enough, only the accounts have to sign in inside the game's own window" if d['rights'] else "no root. allow termux in the phone's root app (magisk, kernelsu: superuser), then try again. on an emulator switch on adb in its settings"), (tools['ok'], 'the tools that make clones are there' if tools['ok'] else f"missing: {', '.join(tools['missing'])}" + (f" ({tools['error']})" if tools.get('error') else '') + '. bss doctor --fix gets what it can'), (bool(made), f"{len(made)} of {len(d['clones'])} clones are made" if made else 'no clones yet: bss update'), (d['autoexec'] and d['deltaConfig'], 'delta starts the script by itself' if d['autoexec'] and d['deltaConfig'] else "delta doesn't start the script yet: bss doctor --fix"), (bool(d['signedIn']), f"signed in: {', '.join(map(str, d['signedIn']))}" if d['signedIn'] else 'nobody is signed in: bss login 1, or the pc helper'), (bool(d['links']) or None, 'private server link saved' if d['links'] else "no private server link, the games join public servers: bss link all '<link>'"), (d['daemon'] and (not old), f"the phone part that runs is still the one of bss {clean(d['running'])}: bss up" if old else 'the phone part runs' if d['daemon'] else "the phone part doesn't run: bss up"), (bool(d['boot']) or None, 'it starts again after a restart of the phone' if d['boot'] else 'after a restart of the phone type bss, or let it start by itself: bss boot'), (None, f"memory for about {d['roomFor']} {('game' if d['roomFor'] == 1 else 'games')} at once" if d['roomFor'] else "how much memory the phone has isn't known")]
    if d['restartPhone']:
        lines.insert(1, (False, RESTART_PHONE))
    lines[2:2] = [(False, p) for p in d.get('problems') or []]
    if not d['keepAwake']:
        lines.append((None, 'the screen may go off, and the games stop half a minute after that. bss awake on keeps it on'))
    return lines

def cmd_doctor(args):
    if getattr(args, 'json', False):
        print(json.dumps(find_out(bool(getattr(args, 'fix', False))), indent=2))
        return
    with T.busy('looking at everything' + (' and getting what is missing' if getattr(args, 'fix', False) else ''), 'usually 5 to 10 seconds'):
        found = find_out(bool(getattr(args, 'fix', False)))
    for fine, text in in_lines(found):
        T.item('ok' if fine else 'info' if fine is None else 'no', text, None if fine is False else 'grey' if fine is None else None)
    if not getattr(args, 'fix', False) and any((fine is False for fine, _text in in_lines(found))):
        T.say('x is missing. bss alone leads you through it', 'grey')
    if getattr(args, 'fix', False) and (not (found['rights'] and found['apkTools']['ok'] and found['autoexec'] and found['deltaConfig'])):
        raise Trouble('not everything could be fixed', 'the lines with x say what is missing')

def cmd_load(args):
    with T.busy('measuring', '5 seconds') if not getattr(args, 'json', False) else _nothing():
        d = ask_daemon('/load', timeout=30) or load.report([a['pkg'] for a in config()['accounts']])
    if getattr(args, 'json', False) or 'programs' not in d:
        print(json.dumps(d, indent=1))
        return
    cores = max(1, len(d.get('cores_busy_pct') or {}))
    T.say(f"the processor is {d.get('busy', 0) / cores:.0f}% busy, on {cores} cores. who uses it:", 'bold')
    names = {a['pkg']: f"clone {a['slot']}" + (f", {clean(a['name'])}" if a.get('name') else '') for a in config()['accounts']}
    for p in d['programs'][:8]:
        T.pair(clean(names.get(p['name'], p['name']))[:T.width - 12], f"{p['pct'] / cores:.1f}%", 3)

class _nothing:

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

def cmd_log(args):
    try:
        with open(logbook.PATH, encoding='utf-8', errors='replace') as f:
            lines = f.read().splitlines()[-max(1, args.lines):]
    except OSError:
        lines = []
    if not lines:
        T.say('nothing is in the log yet')
    today = time.strftime('%Y-%m-%d ')
    for line in lines:
        when, words = (line[:19].removeprefix(today), line[20:]) if re.match('\\d{4}-\\d\\d-\\d\\d \\d\\d:', line) else ('', line)
        T.table([(when, clean(words))], style='grey')

def cmd_version(_args):
    print(f'bss {__version__}')
    running = (ask_daemon('/') or {}).get('version')
    if running and running != __version__:
        T.say(f'the phone part that runs is still the one of bss {clean(running)}. bss up starts the new one', 'grey')

def cmd_password(_args):
    print(password())

def cmd_sync(args):
    need_rights()
    res = sync_autoexec(getattr(args, 'build', None))
    T.item('ok', 'delta starts the script by itself in every game', small=str(res.get('autoexec') or ''))

def cmd_daemon(args):
    logbook.ALOUD = True
    give_back()
    try:
        run_server_and_watchdog(args.port)
    except OSError as e:
        if e.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        raise Trouble('the phone part runs already', 'bss up starts it again, bss down ends it') from None

def _page(name: str):

    def run(args):
        if not (sys.stdin and sys.stdin.isatty()):
            raise Trouble('this one asks you something', 'type it in termux on the phone')
        from . import menu
        getattr(menu, name)(args.account)
    return run
GROUPS = (('to begin', ('update', 'login', 'link', 'start')), ('when a game waits for you', ('key', 'connect')), ('every day', ('status', 'stop', 'tile', 'awake', 'log')), ('the phone', ('doctor', 'up', 'down', 'boot', 'clones', 'restore')), ('seldom', ('optimize', 'sync-script', 'load', 'password', 'version', 'daemon')))
MEANT = {'run': 'start', 'open': 'start', 'play': 'start', 'launch': 'start', 'restart': 'start --restart', 'close': 'stop', 'kill': 'stop', 'end': 'stop', 'signin': 'login', 'sign': 'login', 'account': 'login', 'accounts': 'status', 'cookie': 'login', 'install': 'update', 'make': 'update', 'clone': 'update', 'upgrade': 'update', 'delta': 'update', 'server': 'link', 'vip': 'link', 'private': 'link', 'discord': 'connect', 'website': 'connect', 'recordings': 'connect', 'check': 'doctor', 'fix': 'doctor --fix', 'logs': 'log', 'info': 'status', 'list': 'status', 'screen': 'awake', 'undo': 'restore', 'reset': 'restore', 'windows': 'tile', 'menu': '', 'home': ''}

class Parser(argparse.ArgumentParser):
    examples: tuple = ()

    def error(self, message: str):
        name = self.prog.removeprefix('bss').strip()
        wrong = re.search("invalid \\w+(?: value| choice)?: '([^']*)'", message) or re.search('unrecognized arguments: (.*)', message)
        what = f'''bss {name} doesn't know what to do with "{clean(wrong.group(1))[:40]}"''' if wrong else f'bss {name} needs one more word'
        raise Trouble(what, f'it goes like this: bss {self.examples[0][0]}' if self.examples else 'bss help shows what there is')

    def print_help(self, file=None):
        T.put()
        T.say(f"bss {self.prog.removeprefix('bss').strip()}: {self.description}", 'bold')
        T.put()
        for typed, words in self.examples:
            T.say(f'bss {typed}'.rstrip())
            T.say(words, 'grey', 5)
        T.put()

def parser() -> tuple[Parser, dict[str, Parser]]:
    p = Parser(prog='bss', add_help=False)
    p.add_argument('--version', action='version', version=f'bss {__version__}')
    sub = p.add_subparsers(dest='cmd', metavar='')
    every = {}

    def add(name: str, run, text: str, *examples: tuple[str, str]):
        s = every[name] = sub.add_parser(name, description=text, allow_abbrev=False)
        s.examples = examples or ((name, text),)
        s.set_defaults(run=run)
        return s
    add('status', cmd_status, 'what every account does')
    dc = add('doctor', cmd_doctor, 'is everything ready, and what to do if not', ('doctor', 'only looks'), ('doctor --fix', "also gets the tools and writes delta's settings"), ('doctor --json', 'for programs'))
    dc.add_argument('--fix', action='store_true')
    dc.add_argument('--json', action='store_true')
    cl = add('clones', cmd_clones, 'how many clones you want', ('clones 4', f'1 to {MAX_CLONES}. bss update makes the new ones'), ('clones', 'how many there are'))
    cl.add_argument('count', nargs='?', type=int)
    u = add('update', cmd_update, "makes the clones from delta's apk", ('update', "takes delta out of the phone's downloads. if it isn't there, its page opens"), ('update --download', "opens delta's page and waits for a newer one"), ('update --copies 4', 'so many clones, without a question'), ('update --apk <file>', 'this file, wherever it is'), ('update --force', 'makes them all again'), ('update --enabled-only', 'only the accounts that are on'))
    u.add_argument('--apk')
    u.add_argument('--copies', type=int)
    u.add_argument('--download', action='store_true')
    u.add_argument('--force', action='store_true')
    u.add_argument('--enabled-only', action='store_true')
    lg = add('login', cmd_login, 'signs an account in', ('login 1', "asks for the cookie of the account and puts it into clone 1. it isn't shown"), ('login 1 --app', 'you have signed in by hand inside clone 1: bss looks who that is'))
    lg.add_argument('account')
    lg.add_argument('--app', action='store_true')
    ln = add('link', cmd_link, 'the private server they join', ("link all '<link>'", 'for every account that has none of its own. mind the quotes'), ("link 2 '<link>'", 'an own one for account 2'), ('link 2 none', 'account 2 takes the one for all again'), ('link', 'shows them'))
    ln.add_argument('account', nargs='?')
    ln.add_argument('link', nargs='?')
    st = add('start', cmd_start, 'opens the games', ('start', 'every account that is on'), ('start 2', 'only account 2'), ('start 2 --restart', 'closes its app first. delta may want a new key then'))
    st.add_argument('account', nargs='?', default='all')
    st.add_argument('--restart', action='store_true')
    sp = add('stop', cmd_stop, 'closes them, and they stay closed', ('stop', 'all of them'), ('stop 2', 'only account 2'))
    sp.add_argument('account', nargs='?', default='all')
    ky = add('key', _page('key'), 'gives delta its key', ('key', 'for the game that wants one'), ('key 2', 'for account 2'))
    ky.add_argument('account', nargs='?')
    co = add('connect', _page('connect'), 'logs an account in on beeswarm67.sbs', ('connect', 'every account whose game asks for it'), ('connect 2', 'only account 2'))
    co.add_argument('account', nargs='?')
    tl = add('tile', cmd_tile, 'puts the windows back into their places')
    tl.add_argument('count', nargs='?', type=int)
    aw = add('awake', cmd_awake, 'whether the screen stays on', ('awake on', 'it stays on, so the games go on'), ('awake off', 'it goes off as android wants it'))
    aw.add_argument('on', nargs='?', choices=('on', 'off'))
    lo = add('log', cmd_log, 'what happened lately', ('log', 'the last 20 lines'), ('log 100', 'the last 100'))
    lo.add_argument('lines', nargs='?', type=int, default=20)
    add('up', cmd_up, 'starts the phone part, or starts it again')
    add('down', cmd_down, 'stops the phone part')
    add('boot', cmd_boot, 'starts bss by itself after the phone restarts')
    add('restore', cmd_restore, "puts the phone's settings back as they were")
    add('optimize', cmd_optimize, 'sets the phone up for the games. bss start does that too')
    ld = add('load', cmd_load, "who uses the phone's processor", ('load', 'takes 5 seconds, changes nothing'), ('load --json', 'for programs'))
    ld.add_argument('--json', action='store_true')
    add('password', cmd_password, 'lets your own programs ask the phone part too')
    add('version', cmd_version, 'which bss this is')
    sy = add('sync-script', cmd_sync, 'writes the file that makes delta start the script')
    dm = add('daemon', cmd_daemon, 'the phone part itself, in this window. bss up starts it in the background')
    dm.add_argument('--port', type=int, default=PORT)
    return (p, every)

def show_help(every: dict[str, Parser], word: str | None=None):
    if word in every:
        every[word].print_help()
        return
    if word:
        raise unknown(word, every)
    T.put()
    T.say("bss alone is the menu. it leads you through everything, you don't need the words below.")
    side = max(map(len, every)) + 2
    for title, names in GROUPS:
        T.put()
        T.say(title, 'bold')
        T.table([(n.ljust(side - 2) if T.width > 50 else n, every[n].description) for n in names if n in every], 3, None)
    T.put()
    T.say('more about one: bss help start', 'grey')
    T.put()

def unknown(word: str, every: dict) -> Trouble:
    near = MEANT.get(word.lower())
    if near is None:
        near = next(iter(difflib.get_close_matches(word.lower(), every, 1, 0.6)), None)
    return Trouble(f'there is no "bss {clean(word)[:30]}"', f"did you mean {f'bss {near}'.strip()}?" if near is not None else 'bss help shows what there is')

def in_words(e: Exception) -> tuple[str, str]:
    if isinstance(e, CloneError):
        return (str(e), '')
    if disk_full(e):
        return (FULL_DISK, 'delete something, then do this again')
    if isinstance(e, TimeoutError):
        return ('android took too long to answer', 'try again. if it stays like that, restart the phone')
    if isinstance(e, FileNotFoundError) and e.filename in ('su', 'adb'):
        return ('this phone has no root, and bss needs it', 'bss doctor says what is possible')
    if isinstance(e, PermissionError):
        return (f"termux may not write {e.filename or 'there'}", 'run the line that installs bss again, it puts that in order')
    if isinstance(e, (urllib.error.URLError, ConnectionError)):
        return ('there was no answer from the internet', 'is the phone online? then try again')
    if isinstance(e, sqlite3.Error):
        return ("roblox's own file with the login couldn't be changed", 'open that clone once, close it, then try again')
    if isinstance(e, ValueError) and 'accounts.json' in str(e):
        return (str(e), f'correct it, or delete it and begin anew: {CONFIG_PATH}')
    if isinstance(e, RuntimeError) and "isn't installed" in str(e):
        return (str(e), '')
    return (f'something in bss went wrong ({type(e).__name__})', 'try again. if it stays, send me what bss log shows, on discord')

def note_down(e: BaseException, doing: str):
    at = ' < '.join((f'{os.path.basename(f.filename)}:{f.lineno}' for f in reversed(traceback.extract_tb(e.__traceback__)[-6:])))
    logbook.log(f'[bss] {doing}: {type(e).__name__}: {str(e)[:300]} at {at}')

def tell(what: str, do: str=''):
    s = look.Screen(sys.stderr, T.env, T._size, live=T._live)
    s.item('no', what, small=do)

def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(errors='replace')
    words = sys.argv[1:]
    try:
        code = run(words)
    except Trouble as e:
        tell(e.what, e.do)
        code = 1
    except (Leave, Back):
        code = 0
    except KeyboardInterrupt:
        T.put()
        tell('stopped', 'nothing is broken, do it again any time')
        code = 130
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        code = 0
    except Exception as e:
        if words[:1] == ['daemon']:
            raise
        note_down(e, ' '.join(words[:1]) or 'menu')
        tell(*in_words(e))
        code = 1
    if code:
        sys.exit(code)

def run(words: list[str]) -> int:
    p, every = parser()
    if not words:
        if sys.stdin and sys.stdin.isatty():
            from . import menu
            menu.run()
        else:
            cmd_status(None)
            T.say('type bss in termux for the menu, bss help for the words', 'grey')
        return 0
    if words[0] in ('help', '-h', '--help'):
        show_help(every, words[1] if len(words) > 1 else None)
        return 0
    if not words[0].startswith('-') and words[0] not in every:
        raise unknown(words[0], every)
    if words[0].startswith('-') and words[0] != '--version':
        raise unknown(words[0].lstrip('-'), every)
    args = p.parse_args(words)
    args.run(args)
    return 0
if __name__ == '__main__':
    from bss_android.cli import main as begin
    begin()
