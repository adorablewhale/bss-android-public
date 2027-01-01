import argparse
import hmac
import json
import os
import re
import secrets
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)
from bss_android import __version__, common
from bss_android.common import PUBLIC_BUILD
from pc_helper import bluestacks, key_page, logfile, priority, setup, start
from pc_helper.connection import Connection
from pc_helper.get_key import GetKey
from pc_helper.browsers import choices as browser_choices, default_browser, open_page, pick_browser as resolve_browser, signin_browser
from pc_helper.onepress import OnePress
from pc_helper.live import Live
from pc_helper.renew import Renew
from pc_helper.phone import WAYS, Phone, Settings, hide, run_dir, state_dir, tidy_url
from pc_helper.reports import Reports
from pc_helper.signin import sign_in, tidy_cookie
WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'web')
MAX_BODY = 64 * 1024
PACKED_PAGE = False
VERSION = getattr(common, 'VERSION', None) or __version__
DOWNLOAD = 'https://github.com/adorablewhale/bss-android-public/releases/latest'
NAMES = {'stacks': 'bluestacks', 'phone': 'ugphone'}
RESTART = 75
FREE = {('GET', '/api/login'), ('POST', '/api/login'), ('GET', '/api/update'), ('POST', '/api/quit')}
INSIDE = {'stacks': "in bluestacks everybody signs in inside the game's own window: open the game and tap quick log in there", 'phone': 'this phone gives no root, so nobody can be signed in from here. open the game and sign in inside its own window'}
MIME = {'.html': 'text/html; charset=utf-8', '.css': 'text/css; charset=utf-8', '.js': 'application/javascript; charset=utf-8', '.woff2': 'font/woff2', '.png': 'image/png', '.svg': 'image/svg+xml'}

def clean(answer):
    if isinstance(answer, dict):
        return {k: hide(v) if k in ('error', 'note', 'detail', 'output') and isinstance(v, str) else clean(v) for k, v in answer.items()}
    return [clean(v) for v in answer] if isinstance(answer, list) else answer

def newer(one, other) -> bool:
    a, b = (re.fullmatch('(\\d+)\\.(\\d+)\\.(\\d+)(?:-beta\\.(\\d+))?', str(v or '')) for v in (one, other))
    a, b = (m and [int(n or 10 ** 6) for n in m.groups()] for m in (a, b))
    return bool(a and b) and a > b

class No(Exception):

    def __init__(self, code: int, words: str, **more):
        super().__init__(words)
        self.code, self.answer = (code, {'ok': False, 'error': words, **more})
ORDERS = {'launch': 'opened, you pressed it', 'stop': 'closed, you pressed it', 'optimize': 'set for games', 'restore': 'put back as it was', 'tile': 'the windows were put side by side', 'awake': 'the switch for the screen was changed', 'sync_script': 'the loader was put in place'}

def ordered(order: dict, res: dict) -> str:
    act = str(order.get('action'))
    if not res.get('ok'):
        return f"not {('opened' if act == 'launch' else 'closed' if act == 'stop' else 'done')}: {res.get('error') or 'android refused it'}"
    return 'closed and opened, you pressed it' if act == 'launch' and order.get('force') else ORDERS.get(act, act)

class HelperServer(ThreadingHTTPServer):
    allow_reuse_address = os.name != 'nt'

    def server_bind(self):
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = ('localhost', self.server_address[1])

    def handle_error(self, request, client_address):
        pass

class Helper:

    def __init__(self, phone: Phone, profiles: str, signin=sign_in, site=None, updater=None):
        self.phone, self.profiles, self.signin = (phone, profiles, signin)
        self.site, self.updater = (site, updater)
        self.lock = threading.Lock()
        self.run = secrets.token_hex(4)
        self.stop, self.again, self.replaced = (lambda: None, False, False)
        self.updating, self.told_site = (False, None)
        self.touched = 0.0
        self.tried: dict[str, float] = {}
        self.opening: dict[int, str] = {}
        self.logs: list[dict] = []
        self.signing = {'busy': False, 'slot': None, 'browser': '', 'ok': None, 'error': None, 'name': None, 'n': 0}
        self.onepress = OnePress(phone, os.path.join(state_dir(), 'downloads'), self.log)
        self.getkey = GetKey(phone, self.log, browser=self.chosen_browser)
        self._login_waited: set[int] = set()
        self.rights: str | None = None
        self.on_alerts_saved = lambda data: None
        self.extras = dict
        self.deeds: dict[str, None] = {}
        phone.on_status, phone.tell = (self.hear, self.log)
        self.connection = Connection(self)
        self.get = {'/api/look': self.look, '/api/setup-check': self.setup_check, '/api/login': self.who, '/api/update': self.update_state, '/api/delta-key': lambda _: phone.ask('/key', timeout=6), '/api/alerts': lambda _: phone.ask('/alerts', timeout=6), '/api/phone-plan': lambda _: {'ok': True, **self.onepress.plan()}, '/api/phone-setup': lambda _: {'ok': True, 'job': self.onepress.snapshot()}, '/api/delta-apk': self.onepress.delta_look, '/api/connection': self.connection.tell}
        self.post = {'/api/signin': self.sign, '/api/paste-cookie': self.paste, '/api/account': self.account, '/api/control': self.control, '/api/delta-key': self.key, '/api/alerts': self.alerts, '/api/daemon-start': self.start_part, '/api/phone': self.pick_phone, '/api/setup': self.skip, '/api/phone-setup': self.set_up, '/api/link-check': self.link_check, '/api/consent': self.consent, '/api/login-link': self.login_link, '/api/get-key': self.getkey.ask, '/api/way': self.way, '/api/browser': self.set_browser, '/api/login': self.log_in, '/api/update': self.update, '/api/restart': self.restart, '/api/window': self.window, '/api/connection': self.connection.again, '/api/here': lambda _: {'ok': True}}
        self.renewal = Renew(self)
        self.post['/api/renew'] = self.renewal.answer
        self.reports = Reports(self)
        if self.reports:
            self.get['/api/reports'], self.post['/api/reports'] = (self.reports.tell, self.reports.answer)
        self.live = Live(self)
        if self.live:
            self.get['/api/live'], self.post['/api/live'] = (self.live.tell, self.live.answer)

    @property
    def games(self) -> str:
        return 'bluestacks' if self.phone.on_stacks else 'phone'

    def allowed(self) -> bool:
        return self.site is not None and self.site.allowed() is True

    def who(self, _data=None) -> dict:
        st = self.site.state() if self.site else {'state': 'in'}
        self._agree(st)
        link = str(st.get('link') or '')
        return {'ok': True, 'needed': True, 'allowed': self.allowed(), 'version': VERSION, 'run': self.run, 'way': self.phone.way, 'site_way': st.get('way'), 'link': link if link.startswith(setup.SITE) else None, **{k: st.get(k) for k in ('state', 'person', 'code', 'until', 'error')}}

    def log_in(self, data) -> dict:
        do = {'start': 'start', 'cancel': 'cancel', 'check': 'check', 'logout': 'logout'}.get(str(data.get('do')))
        if not self.site or not do:
            return {'ok': False, 'error': 'nobody logs in here' if not self.site else 'log in, stop, look again or log out?'}
        st = getattr(self.site, do)()
        if do == 'logout':
            self.told_site = None
        if do != 'check':
            self.log('helper', {'start': 'a login with discord was begun', 'cancel': 'that login was stopped', 'logout': 'logged out'}[do])
        return {**self.who(), 'ok': not (do == 'start' and st.get('error')), 'error': st.get('error')}

    def _agree(self, st: dict):
        said, mine = (next((w for w, name in NAMES.items() if name == st.get('way')), None), self.phone.way)
        if said and (not mine) and self.site and self.allowed():
            self.phone.go(said, look=False)
            self.log('helper', f"your games run {('in bluestacks' if said == 'stacks' else 'on ugphone')}, as you said on the site")
        elif mine and st.get('state') == 'in' and (not st.get('way')):
            self._tell(mine)

    def _tell(self, way: str, change: bool=False):
        if self.site and (change or self.told_site != way):
            self.told_site = way
            threading.Thread(target=self.site.say_way, args=(NAMES[way], change), daemon=True).start()

    def update_state(self, _data=None) -> dict:
        if not self.updater:
            return {'ok': True, 'own': True, 'version': VERSION}
        st = self.updater.state()
        return {'ok': True, 'own': False, **{k: st.get(k) for k in ('newest', 'ready', 'error', 'restart', 'before', 'why')}, 'version': st.get('version') or VERSION, 'download': DOWNLOAD, 'itself': self.itself, 'soon': self.itself and bool(st.get('itself')), 'notes': [str(n)[:200] for n in st.get('notes') or []][:8], 'busy': bool(st.get('busy') or self.updating), 'new': newer(st.get('newest'), VERSION)}

    def update(self, data) -> dict:
        do = data.get('do')
        if not self.updater or do not in ('check', 'apply', 'back', 'itself'):
            return {'ok': False, 'error': 'this helper gets no updates from here' if not self.updater else 'look, install or go back?'}
        if do == 'itself':
            self.phone.settings.set(updates_itself=None if data.get('on') is True else False)
            self.log('update', 'new versions go in by themselves' if self.itself else 'new versions wait for a press')
            return self.update_state()
        if do == 'check':
            self.updater.check()
            return self.update_state()
        if self.busy_with():
            raise No(409, self.busy_with())
        with self.lock:
            if self.updating:
                return {'ok': False, 'error': 'it is at work already'}
            self.updating = True
        threading.Thread(target=self._update, args=(do,), daemon=True).start()
        return self.update_state()

    def _update(self, do: str):
        try:
            if getattr(self.updater, do)().get('restart'):
                while self.busy_with():
                    time.sleep(0.5)
                self._again()
        except Exception as e:
            self.log('helper', f'update: it broke off ({type(e).__name__})')
        finally:
            self.updating = False

    @property
    def itself(self) -> bool:
        return self.phone.settings.get('updates_itself') is not False
    QUIET, LOOK, AGAIN = (180, 20, 3600)

    def quiet(self) -> bool:
        return not (self.updating or self.busy_with() or self.opening or self.getkey.snapshot()['busy'] or (self.touched and time.monotonic() - self.touched < self.QUIET) or (self.site and self.site.state().get('state') == 'waiting'))

    def renew(self):
        while True:
            time.sleep(self.LOOK)
            try:
                if self.itself and self.quiet():
                    self._renew()
            except Exception as e:
                self.log('update', f'it broke off ({type(e).__name__})')

    def _first(self, what: str) -> bool:
        now, at = (time.monotonic(), self.tried.get(what))
        if at is not None and now - at < self.AGAIN:
            return False
        self.tried[what] = now
        return True

    def _renew(self):
        st = self.updater.state()
        if st.get('itself') and self._first(st['newest']):
            with self.lock:
                if self.updating:
                    return
                self.updating = True
            self.log('update', f"version {st['newest']} goes in by itself, the games go on")
            return self._update('apply')
        if st.get('restart') or not self.allowed():
            return
        if self.phone.on_stacks:
            return self.onepress.loaders()
        there = self.phone.ask('/status', timeout=5)
        if newer(VERSION, there.get('version')) and self.phone.settings.get('phone_skip') != VERSION and self._first(f'phone {VERSION}'):
            if not self.phone.ask('/key', timeout=6).get('busy'):
                self.onepress.refresh(lambda: self.phone.settings.set(phone_skip=VERSION))
            else:
                self.tried.pop(f'phone {VERSION}')

    def busy_with(self) -> str | None:
        job = self.onepress.job
        return 'it is setting something up, wait until that is done' if job['busy'] else 'somebody signs in to roblox right now, finish that first' if self.signing['busy'] else None

    def restart(self, _data) -> dict:
        if self.updating or self.busy_with():
            raise No(409, self.busy_with() or 'it is installing something right now, wait until that is done')
        self._again()
        return {'ok': True}

    def _again(self):
        self.again = True
        self.log('helper', 'it starts again')
        threading.Timer(0.3, self.stop).start()

    def chosen_browser(self) -> dict | None:
        return resolve_browser(self.phone.settings.get('browser'))

    def browser_list(self) -> list[dict]:
        chosen = self.chosen_browser()
        chosen_name = (chosen or {}).get('name', '').lower()
        return [{'name': b['name'], 'default': b['default'], 'can_sign_in': b['can_sign_in'], 'selected': b['name'].lower() == chosen_name} for b in browser_choices()]

    def set_browser(self, data) -> dict:
        want = str(data.get('browser') or '').strip().lower()
        if not want:
            self.phone.settings.set(browser=None)
            chosen = self.chosen_browser()
            self.log('helper', f"browser: {(chosen or {}).get('name') or 'default'}")
            return {'ok': True, 'browser': (chosen or {}).get('name') or ''}
        found = next((b for b in browser_choices() if b['name'].lower() == want), None)
        if not found:
            return {'ok': False, 'error': f"{want} isn't installed on this pc"}
        self.phone.settings.set(browser=None if found['default'] else found['name'])
        self.log('helper', f"browser: {found['name']}")
        return {'ok': True, 'browser': found['name']}

    def log(self, who: str, what: str, ago: float=0, told: str | None=None):
        line = {'utc': int(time.time() - ago), 'who': hide(who)[:60], 'what': hide(what)[:300]}
        with self.lock:
            at = len(self.logs)
            while ago and at and (self.logs[at - 1]['utc'] > line['utc']):
                at -= 1
            self.logs.insert(at, line)
            del self.logs[:-200]
        logfile.hear(who, told or what, ago)
        if self.reports:
            self.reports.hear(who, told or what, ago)

    def hear(self, st: dict):
        watch = st.get('watch')
        for d in (watch.get('did') if isinstance(watch, dict) else None) or []:
            if isinstance(d, dict) and isinstance(d.get('ago'), (int, float)) and d.get('what') and (str(d.get('id')) not in self.deeds):
                self.deeds[str(d['id'])] = None
                self.log(f"slot {d['slot']}" if d.get('slot') else self.games, str(d['what']), max(0.1, d['ago']))
        for old in list(self.deeds)[:-400]:
            self.deeds.pop(old, None)

    def called(self, who: str) -> str:
        rows = self.phone.last.get('accounts') or []
        a = next((a for a in rows if who == f"slot {a.get('slot')}"), None)
        return str((a or {}).get('name') or ((a or {}).get('stack') or {}).get('name') or who)

    def last_deeds(self, n: int) -> list[dict]:
        with self.lock:
            return [{**line, 'who': self.called(line['who'])} for line in self.logs[-n:][::-1]]

    def look(self, _data) -> dict:
        me = self.who()
        st = self.phone.ask('/status', timeout=5)
        if not st.get('away') and 'accounts' not in st:
            st = {'ok': False, 'error': st.get('error') or 'the part of bss on the phone is too old for this helper', 'old': True}
        self.rights = st.get('rights', self.rights)
        for a in st.get('accounts') or []:
            login = a.get('login')
            if isinstance(login, dict) and (not str(login.get('link', setup.SITE)).startswith(setup.SITE)):
                a['login'] = {'state': 'none'}
            slot = a.get('slot')
            if isinstance(login, dict) and isinstance(slot, int):
                st_login = login.get('state')
                if st_login == 'waits' or login.get('window'):
                    self._login_waited.add(slot)
                elif st_login == 'in' and slot in self._login_waited:
                    self._login_waited.discard(slot)
                    threading.Thread(target=key_page.close_site_tabs, args=(('beeswarm67.sbs',), '^connected(\\s|$|-)|beeswarm67\\.sbs', self.chosen_browser), daemon=True).start()
        if self.phone.on_stacks:
            self._remember(st.get('accounts') or [])
        behind = not self.phone.on_stacks and (bool(st.get('old')) or newer(VERSION, st.get('version')))
        with self.lock:
            return {**st, **self.extras(), 'public': True, 'phone': self.phone.name(), 'state': self.phone.state, 'log': [{**line, 'who': self.called(line['who'])} for line in self.logs[-60:]], 'signing': dict(self.signing), 'job': self.onepress.job['count'], 'way': self.phone.way, 'getkey': self.getkey.snapshot(), 'behind': behind, 'renew': self.renewal.tell(st), 'opening': {str(n): words for n, words in self.opening.items()}, 'me': me}

    def _remember(self, rows: list[dict]):
        known = self.phone.stacks.known()
        for a in rows:
            there = a.get('stack') or {}
            kept = known.get(there.get('id'))
            if kept is None:
                continue
            if there['state'] == 'ok':
                player = str(a.get('name') or '') if a.get('userId') else None
                if kept.get('player') != player:
                    self.phone.stacks.note(there['id'], player=player)
            elif kept.get('player'):
                a['name'], there['signed'] = (kept['player'], True)
        for a in rows:
            twin = next((o for o in rows if o is not a and a.get('name') and (o.get('name') == a['name']) and a.get('stack') and o.get('stack')), None)
            if twin and (a['stack'].get('signed') or a.get('userId')):
                a['stack']['twin'] = twin['stack']['name']

    def setup_check(self, _data) -> dict:
        self.phone.find()
        st = self.phone.ask('/status', timeout=5)
        kept, call = (self.phone.settings, self.phone.kept)
        known = {k: kept.get(call(k)) for k in ('setup_done', 'no_link', 'played')}
        rows = [a for a in st.get('accounts') or [] if setup.in_use(a)]
        missing = None
        if 'accounts' in st:
            pkgs = [a['pkg'] for a in rows or st['accounts'][:1] if a.get('pkg')]
            told = {a['pkg']: a['installed'] for a in st['accounts'] if a.get('pkg') and isinstance(a.get('installed'), bool)}
            missing = [p for p in pkgs if not told[p]] if told and all((p in told for p in pkgs)) else None if known['setup_done'] else self.phone.missing_copies(pkgs)
            if not known['played'] and any((a.get('presence_age_s') is not None and setup.lives_there(a) for a in rows)):
                known['played'] = True
                kept.set(**{call('played'): True})
        self.rights = st.get('rights', self.rights)
        choice = self.phone.settings.get('browser')
        browser = signin_browser(choice) if choice else signin_browser()
        state = 'direct' if self.phone.url else self.phone.state
        phone = {'way': self.phone.way, 'state': state, 'words': st.get('error') or self.phone.words(), 'name': self.phone.name(), 'public': True}
        done = bool(known['setup_done'])
        steps = setup.steps(phone, st, missing, browser, known, first=not done)
        if not done and all((s['state'] == 'done' for s in steps)):
            kept.set(**{call('setup_done'): True})
            done, steps = (True, [])
        mine = default_browser()
        return {'ok': True, 'done': all((s['state'] == 'done' for s in steps)), 'first': not done, 'steps': steps, 'rights': self.rights, 'phone': {'state': state, 'name': self.phone.name(), 'picked': self.phone.taken or self.phone.serial, 'devices': [{k: d[k] for k in ('serial', 'state', 'model')} for d in self.phone.devices if not d.get('stacks')]}, 'windows': [{'slot': k['slot'], 'name': self.phone.stacks.names.get(w, w), 'on': w in self.phone.stacks.on, 'ready': bool(k.get('ready')), 'who': k.get('player') or ''} for w, k in sorted(self.phone.stacks.known().items(), key=lambda x: x[1]['slot'])] if self.phone.on_stacks else [], 'windows_new': [{'id': p['id'], 'name': p['name']} for p in (bluestacks.look() or {'phones': []})['phones'] if p['id'] not in self.phone.stacks.known()] if self.phone.on_stacks else [], 'other_ready': bool(kept.get('setup_done' if self.phone.on_stacks else 'stacks_setup_done')), 'browser': {'name': browser['name'], 'why': browser['why'], 'ready': bool(browser['exe']), 'own': browser['own'], 'default': mine['name'] if mine else '', 'choices': self.browser_list()}, 'install': {'line': setup.INSTALL, 'adb': setup.ADB_COMMAND, 'adb_page': setup.ADB_PAGE, 'stacks_page': setup.STACKS_PAGE}, 'servers_page': setup.SERVERS_PAGE, 'room': max(1, min(8, (int((st.get('ram') or {}).get('total_mb') or 0) - 1500) // 1600)) if (st.get('ram') or {}).get('total_mb') else None}

    @staticmethod
    def slot(data: dict) -> int | None:
        try:
            n = int(data.get('slot'))
        except (TypeError, ValueError):
            return None
        return n if 1 <= n <= 99 else None

    def sign(self, data) -> dict:
        out = [int(a['slot']) for a in self.phone.last.get('accounts') or [] if a.get('logged_out')]
        if data.get('all') is True and (not out):
            return {'ok': False, 'error': 'nobody is logged out'}
        slot = out[0] if data.get('all') is True else self.slot(data)
        if not slot:
            return {'ok': False, 'error': 'pick an account slot first'}
        if self.phone.on_stacks:
            return {'ok': False, 'error': INSIDE['stacks']}
        choice = self.phone.settings.get('browser')
        browser = signin_browser(choice) if choice else signin_browser()
        if not browser['exe']:
            return {'ok': False, 'error': browser['why']}
        there = self.phone.ask('/status', timeout=6)
        if there.get('away') or there.get('rights') == 'adb':
            return {'ok': False, 'error': there['error'] if there.get('away') else INSIDE['phone']}
        with self.lock:
            if self.signing['busy']:
                return {'ok': False, 'error': f"a sign-in window is already open, for slot {self.signing['slot']}"}
            self.signing.update(busy=True, slot=slot, browser=browser['name'], ok=None, error=None, name=None)
        threading.Thread(target=self._sign_in_turn, args=(out if data.get('all') is True else [slot], browser, data.get('fresh') is True), daemon=True).start()
        return {'ok': True, 'browser': browser['name'], 'why': browser['why']}

    def _sign_in_turn(self, slots: list[int], browser: dict, fresh: bool):
        for i, slot in enumerate(slots):
            with self.lock:
                self.signing.update(slot=slot)
            if not self._sign(slot, browser, fresh, more=i + 1 < len(slots)):
                break

    def _sign(self, slot: int, browser: dict, fresh: bool, more: bool=False) -> bool:
        row = next((a for a in self.phone.last.get('accounts') or [] if a.get('slot') == slot), {})
        back = bool(row.get('logged_out')) and (not fresh)
        profile = os.path.join(self.profiles, f'slot_{slot}')
        try:
            res = self.signin(profile, browser, fresh=fresh)
            if res.get('ok') and back and row.get('userId') and (res.get('userId') != row['userId']):
                shutil.rmtree(profile, ignore_errors=True)
                res = {'ok': False, 'error': f"that was {res.get('name')}, but slot {slot} belongs to {row.get('name')}. nothing was changed, press sign in again"}
            if res.get('ok'):
                put = self.phone.ask('/login', {'account': slot, 'cookie': res['cookie']}, timeout=60)
                res = {'ok': bool(put.get('ok')), 'name': res.get('name'), 'error': None if put.get('ok') else f"signed in as {res.get('name')}, but the phone didn't take it: {put.get('error') or 'it gave no reason'}. press sign in again, it needs no password now"}
        except Exception as e:
            res = {'ok': False, 'error': f'the sign-in broke off ({type(e).__name__})'}
        self.log(f'slot {slot}', f"signed in as {res.get('name')}" if res['ok'] else f"sign-in failed: {res['error']}")
        if res['ok'] and back:
            self.phone.ask('/control', {'action': 'launch', 'account': slot, 'force': False}, timeout=30)
        with self.lock:
            self.signing.update(busy=more and res['ok'], ok=res['ok'], error=hide(res['error']) if res.get('error') else None, name=res.get('name'), n=self.signing['n'] + 1)
        return res['ok']

    def paste(self, data) -> dict:
        if self.phone.on_stacks:
            return {'ok': False, 'error': INSIDE['stacks']}
        slot = self.slot(data)
        cookie, wrong = tidy_cookie(data.get('cookie'))
        if wrong or not slot:
            return {'ok': False, 'error': wrong or 'pick an account slot first'}
        if self.phone.ask('/status', timeout=6).get('rights') == 'adb':
            return {'ok': False, 'error': INSIDE['phone']}
        res = self.phone.ask('/login', {'account': slot, 'cookie': cookie}, timeout=60)
        if res.get('status') in (401, 403) or 'invalid/expired' in str(res.get('error')):
            res = {'ok': False, 'error': "roblox doesn't know that login any more. copy the cookie again, and don't sign out afterwards"}
        self.log(f'slot {slot}', f"signed in as {res.get('name')}" if res.get('ok') else f"cookie not taken: {res.get('error')}")
        return res

    def account(self, data) -> dict:
        sent = {k: data[k] for k in ('slot', 'role', 'enabled', 'notMine') if k in data}
        for k in ('vipLink', 'globalVipLink'):
            if k in data:
                sent[k], wrong = ('', None) if data[k] == '' else setup.link_words(data[k])
                if wrong:
                    return {'ok': False, 'error': wrong}
        res = self.phone.ask('/accounts', sent)
        if res.get('ok') and (sent.get('vipLink') or sent.get('globalVipLink')):
            self.phone.settings.set(**{self.phone.kept('no_link'): None})
        self.log(f"slot {data.get('slot', 'all')}", 'settings saved' if res.get('ok') else f"not saved: {res.get('error')}")
        return res

    def link_check(self, data) -> dict:
        link, wrong = setup.link_words(data.get('link'))
        return {'ok': True, 'fine': not wrong, 'words': wrong or f"that is a private server of bee swarm, its link ends with {link.split('&type')[0][-4:]}"}

    def consent(self, data) -> dict:
        slots, yes, version = (data.get('slots'), data.get('yes'), data.get('version'))
        if not isinstance(yes, bool) or not isinstance(slots, list) or (not slots) or (not all((isinstance(n, int) and (not isinstance(n, bool)) for n in slots))):
            return {'ok': False, 'error': 'yes or no, and for which account?'}
        done, wrong = ([], None)
        for n in dict.fromkeys(slots[:20]):
            res = self.phone.ask('/consent', {'account': n, 'version': version, 'yes': yes})
            self.log(f'slot {n}', f"recordings: {('yes' if yes else 'no')}" if res.get('ok') else f"the answer didn't arrive: {res.get('error')}")
            if res.get('ok'):
                done.append(n)
            else:
                wrong = res.get('error') or "the phone didn't take it"
        return {'ok': not wrong, 'done': done, **({'error': wrong} if wrong else {})}

    def login_link(self, data) -> dict:
        slot = self.slot(data)
        if slot:
            self._login_waited.add(slot)
        res = self.phone.ask('/login-link', {'account': slot}) if slot else {'ok': False, 'error': 'for which account?'}
        self.log(f'slot {slot}', 'asked for the link to log in with discord' if res.get('ok') else f"no link: {res.get('error')}")
        return res

    def set_up(self, data) -> dict:
        kind = data.get('kind')
        if kind not in (('adb', 'stack_setup') if self.phone.on_stacks else ('adb', 'setup', 'copies')):
            return {'ok': False, 'error': "that isn't something the helper can set up"}
        n = data.get('copies')
        return self.onepress.start(kind, n if isinstance(n, int) and (not isinstance(n, bool)) else 0, data.get('from_pc') is True)

    def control(self, data) -> dict:
        order = {k: data[k] for k in ('action', 'account', 'force', 'count') if k in data}
        if self.phone.on_stacks and order.get('action') == 'launch':
            who = self.phone.stacks.who(order.get('account'))
            if who and who not in self.phone.stacks.on:
                return self._open_window(order['account'], who, order if self.phone.stacks.known()[who].get('ready') else None)
        res = self.phone.ask('/control', order, timeout=60)
        self.log(f"slot {data['account']}" if data.get('account') else self.games, ordered(order, res))
        return res if res.get('ok') or res.get('error') else {**res, 'error': 'android refused that. ' + ('is delta installed in that window?' if self.phone.on_stacks else 'are the copies of roblox installed?')}
    WINDOW_TAKES = 180.0

    def window(self, data) -> dict:
        if not self.phone.on_stacks:
            return {'ok': False, 'error': "that isn't something for a phone"}
        slot, stacks = (self.slot(data), self.phone.stacks)
        if data.get('do') == 'drop':
            res = stacks.drop(slot)
            self.log('bluestacks', res.get('error') or f'window {slot} was taken off the page')
            return res
        if data.get('do') == 'show':
            who = stacks.who(slot)
            wrong = bluestacks.show_one(stacks.names.get(who, who)) if who else "the helper doesn't know that window"
            return {'ok': False, 'error': wrong} if wrong else {'ok': True, 'note': 'it is in front of the others now'}
        ids = [p['id'] for p in (bluestacks.look() or {'phones': []})['phones']]
        who = stacks.who(slot) if slot else next((i for i in ids if i == data.get('id')), None) if data.get('id') else next(iter(ids), None)
        if data.get('do') != 'open' or not who:
            return {'ok': False, 'error': "the helper doesn't know that window. start bluestacks yourself, then it finds it"}
        return self._open_window(slot or 0, who, None)

    def _open_window(self, slot: int, who: str, then: dict | None) -> dict:
        with self.lock:
            if slot in self.opening:
                return {'ok': False, 'error': 'that window is starting already'}
            self.opening[slot] = 'bluestacks is starting, that takes about half a minute'
        wrong = None if who in self.phone.stacks.on else bluestacks.open_one(who)
        if wrong:
            self._opened(slot)
            self.log('bluestacks', wrong)
            return {'ok': False, 'error': wrong}
        self.log(f'slot {slot}' if slot else 'bluestacks', 'its window is starting')
        threading.Thread(target=self._after_window, args=(slot, who, then), daemon=True).start()
        return {'ok': True, 'note': 'bluestacks is starting. ' + ('its game opens after that' if then else 'this page goes on by itself')}

    def _after_window(self, slot: int, who: str, then: dict | None, pause: float=1.0):
        try:
            until = time.monotonic() + self.WINDOW_TAKES
            while time.monotonic() < until and self.phone.on_stacks:
                self.phone.find()
                watch = self.phone.stacks.watches.get(who)
                if who in self.phone.stacks.on and (not then or (watch and 'accounts' in watch.ask('/status', timeout=5))):
                    if then:
                        res = self.phone.ask('/control', then, timeout=60)
                        self.log(f'slot {slot}', ordered(then, res))
                    return
                time.sleep(pause)
            self.log('bluestacks', "its android didn't answer in time. look at its window")
        except Exception as e:
            self.log('bluestacks', f'it broke off ({type(e).__name__})')
        finally:
            self._opened(slot)

    def _opened(self, slot: int):
        with self.lock:
            self.opening.pop(slot, None)

    def key(self, data) -> dict:
        res = self.phone.ask('/key', {k: data.get(k) for k in ('kind', 'slot', 'key')}, timeout=10)
        self.log(f"slot {data.get('slot')}", res.get('error') or ('reading the link for a delta key' if data.get('kind') == 'link' else 'typing a delta key in'))
        return res

    def alerts(self, data) -> dict:
        res = self.phone.ask('/alerts', {k: data[k] for k in ('webhook', 'user', 'on', 'test') if k in data}, timeout=15)
        if res.get('ok') and (not data.get('test')):
            self.on_alerts_saved(data)
        self.log('discord pings', res.get('error') or ('test sent' if data.get('test') else 'saved'))
        return res

    def start_part(self, _data) -> dict:
        res = self.phone.start_daemon()
        self.log(self.games, f"not started: {res['error']}" if not res['ok'] else 'the helper looks after the windows anew' if self.phone.on_stacks else 'the phone part was started')
        return res

    def pick_phone(self, data) -> dict:
        if self.phone.way != 'phone':
            raise No(409, 'your games run in bluestacks. to use a phone go to settings, where your games run' if self.phone.on_stacks else 'say first where your games run', way=self.phone.way)
        res = self.phone.forget() if data.get('forget') else self.phone.choose(str(data['serial'])) if data.get('serial') else self.phone.connect(data.get('address'))
        self.log('phone', res.get('error') or (f'the helper is connected to {self.phone.name()} now' if self.phone.name() else 'the helper forgot which phone it was'))
        return res

    def way(self, data) -> dict:
        want, had, change = (data.get('way'), self.phone.way, data.get('change') is True)
        if want not in WAYS:
            return {'ok': False, 'error': 'bluestacks or ugphone?'}
        if had and want != had:
            if not change:
                raise No(409, f"your games run {('in bluestacks' if had == 'stacks' else 'on ugphone')}. that is changed in settings, where your games run", way=had)
            if self.busy_with():
                raise No(409, self.busy_with(), way=had)
            self.getkey.halt.set()
        res = self.phone.go(want)
        if res['ok']:
            self._tell(want, change)
        self.log('helper', res.get('error') or f"the games run {('in bluestacks' if self.phone.on_stacks else 'on ugphone')}")
        return res

    def skip(self, data) -> dict:
        if data.get('skip') != 'link':
            return {'ok': False, 'error': "that step can't be skipped"}
        self.phone.settings.set(**{self.phone.kept('no_link'): True})
        return {'ok': True}

    def follow(self):
        for part in (self.site, self.updater, self.reports, self.live, self.renewal):
            if part:
                threading.Thread(target=part.follow, daemon=True).start()
        if self.updater:
            threading.Thread(target=self.renew, daemon=True).start()
        while not self.allowed():
            time.sleep(1)
        self.getkey.follow()

def make_handler(helper: Helper, token: str):

    class Handler(BaseHTTPRequestHandler):
        timeout = 60

        def log_message(self, fmt, *args):
            pass

        def _send(self, code: int, raw: bytes, mime: str, **headers):
            self.send_response(code)
            for k, v in {'Content-Type': mime, 'Content-Length': str(len(raw)), 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Cross-Origin-Resource-Policy': 'same-origin', 'Referrer-Policy': 'no-referrer', **headers}.items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(raw)

        def _json(self, code: int, obj: dict):
            self._send(code, json.dumps(clean(obj)).encode('utf-8'), 'application/json')

        def stranger(self, path: str) -> str | None:
            port = self.server.server_address[1]
            ours = (f'127.0.0.1:{port}', f'localhost:{port}')
            if (self.headers.get('Host') or '').lower() not in ours:
                return 'wrong host'
            origin = self.headers.get('Origin')
            if origin is not None and origin not in [f'http://{h}' for h in ours]:
                return 'wrong origin'
            if path.startswith('/api/') and self.headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin'):
                return 'wrong origin'
            return None

        def _answer(self, run):
            path = self.path.split('?', 1)[0]
            try:
                why = self.stranger(path)
                if why:
                    self._json(403, {'ok': False, 'error': why})
                elif path.startswith('/api/') and ('GET' if self.command == 'HEAD' else self.command, path) not in FREE and (not helper.allowed()):
                    self._json(401, {'ok': False, 'login': True, 'error': 'log in with discord first'})
                else:
                    run(path)
            except No as no:
                self._json(no.code, no.answer)
            except (ConnectionError, TimeoutError):
                pass
            except Exception as e:
                helper.log('helper', f'{path[:40]}: {type(e).__name__}: {e}', told=f'{path[:40]}: {type(e).__name__}')
                try:
                    self._json(500, {'ok': False, 'error': 'something broke in the helper, its log below says what'})
                except OSError:
                    pass

        def do_GET(self):
            self._answer(self._get)
        do_HEAD = do_GET

        def do_POST(self):
            try:
                self.length = int(self.headers.get('Content-Length') or '')
            except ValueError:
                self.length = -1
            try:
                self.body = self.rfile.read(self.length) if 0 <= self.length <= MAX_BODY else b''
            except (ConnectionError, TimeoutError):
                return
            self._answer(self._post)

        def _get(self, path: str):
            if path == '/api/screenshot.png':
                png = helper.phone.picture()
                if png:
                    self._send(200, png, 'image/png')
                else:
                    self._json(503, {'ok': False, 'error': 'no picture'})
            elif path in helper.get:
                self._json(200, helper.get[path]({}))
            else:
                self._file('index.html' if path == '/' else path[1:])

        def _file(self, name: str):
            if name not in os.listdir(WEB_DIR) or os.path.splitext(name)[1] not in MIME:
                self._json(404, {'ok': False, 'error': 'unknown page'})
                return
            with open(os.path.join(WEB_DIR, name), 'rb') as f:
                raw = f.read()
            script = "script-src 'self' 'unsafe-eval'" if PACKED_PAGE else "script-src 'self'; require-trusted-types-for 'script'; trusted-types 'none'"
            self._send(200, raw, MIME[os.path.splitext(name)[1]], **{'Content-Security-Policy': f"default-src 'none'; {script}; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'", 'X-Frame-Options': 'DENY'} if name.endswith('.html') else {})

        def _post(self, path: str):
            if not 0 <= self.length <= MAX_BODY:
                self._json(413 if self.length > 0 else 411, {'ok': False, 'error': 'that is too much for this page' if self.length > 0 else 'nothing was sent'})
                return
            if path == '/api/quit':
                if not hmac.compare_digest(self.headers.get('X-Helper-Token') or '', token):
                    self._json(403, {'ok': False, 'error': 'only another copy of the helper may close this one'})
                    return
                self._json(200, {'ok': True})
                helper.replaced = True
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if (self.headers.get('Content-Type') or '').split(';')[0].strip().lower() != 'application/json':
                self._json(415, {'ok': False, 'error': 'that is no json'})
                return
            try:
                data = json.loads(self.body.decode('utf-8') or '{}')
            except ValueError:
                data = None
            if not isinstance(data, dict):
                self._json(400, {'ok': False, 'error': 'that is no json'})
            elif path in helper.post:
                helper.touched = time.monotonic()
                self._json(200, helper.post[path](data))
            else:
                self._json(404, {'ok': False, 'error': 'unknown route'})
    return Handler

def token_path(port: int) -> str:
    return os.path.join(run_dir(), f'helper-{port}.token')

def bind_server(port: int, handler) -> HelperServer:
    try:
        return HelperServer(('127.0.0.1', port), handler)
    except OSError:
        pass
    try:
        with open(token_path(port), 'r', encoding='ascii') as f:
            token = f.read().strip()
    except (OSError, ValueError):
        token = ''
    try:
        req = urllib.request.Request(f'http://127.0.0.1:{port}/api/quit', data=b'{}', method='POST', headers={'X-Helper-Token': token, 'Content-Type': 'application/json'})
        urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=4).read()
    except (OSError, ValueError):
        pass
    for _ in range(10):
        time.sleep(0.4)
        try:
            return HelperServer(('127.0.0.1', port), handler)
        except OSError:
            continue
    raise SystemExit(f"[bss-android helper] the page can't open, because something else on this pc sits in its place (port {port}). another helper? close it with quit in the menu of its icon near the clock, an older one by its black window, and start this again. there is none? restart the pc. or start it with --port {port + 1}, then the page is there")

def login_and_updates(log) -> tuple:
    try:
        from pc_helper.login import SiteLogin
        from pc_helper.updater import Updater
    except ImportError as e:
        raise SystemExit(f"[bss-android helper] {e.name or 'a file'} is missing here, so the helper can't start. get it once more: {DOWNLOAD}") from None
    return (SiteLogin(state_dir(), VERSION, log), Updater(ROOT_DIR, state_dir(), VERSION, log))

def make_server(port: int, phone: Phone, profiles: str | None=None, signin=sign_in, site=None, updater=None) -> HelperServer:
    helper = Helper(phone, profiles or os.path.join(state_dir(), 'pc_profiles'), signin, site, updater)
    if site is None:
        helper.site, helper.updater = login_and_updates(helper.log)
    token = secrets.token_urlsafe(32)
    srv = bind_server(port, make_handler(helper, token))
    srv.helper, helper.stop = (helper, srv.shutdown)
    path = token_path(srv.server_address[1])
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='ascii') as f:
            f.write(token)
    except OSError:
        pass
    return srv

def main():
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, 'reconfigure'):
            out.reconfigure(errors='replace')
    p = argparse.ArgumentParser(description='bss android, the page on the pc')
    p.add_argument('--port', type=int, default=8780)
    p.add_argument('--phone', default=os.environ.get('BSS_ANDROID_URL'), help="address of the phone part, only when adb doesn't lead to it")
    p.add_argument('--adb', default=os.environ.get('BSS_ANDROID_ADB'), help='adb serial or address of the phone')
    p.add_argument('--no-browser', action='store_true', help="don't open the page")
    args = p.parse_args()
    if args.phone:
        args.phone, wrong = tidy_url(args.phone)
        if wrong:
            raise SystemExit(f'[bss-android helper] {wrong}')
    if start.needed():
        sys.exit(start.begin(args.port, sys.argv[1:], page=not args.no_browser))
    alone = start.hidden()
    if alone:
        logfile.begin(args.port)
    if not priority.lower():
        print("[bss-android helper] windows didn't let the helper run below the games. it goes on as any program")
    phone = Phone(Settings(), args.phone, args.adb)
    srv = make_server(args.port, phone)
    icon = None
    if srv.helper.reports:
        srv.helper.reports.crashes()
    threading.Thread(target=srv.helper.follow, daemon=True).start()
    port = srv.server_address[1]
    url = f'http://127.0.0.1:{port}'
    if alone:
        from pc_helper import tray
        logfile.current.helper = srv.helper
        print(f'{logfile.BEGINS}{VERSION}, its page is on port {port}')
        icon = tray.begin(srv.helper, port)
    else:
        print(f'[bss-android helper] the page is on {url}. nothing has to be typed here\n[bss-android helper] keep this window open: the page ends with it, and so does looking after games in bluestacks')
    if not alone and (not args.no_browser) and (os.environ.get('BSS_HELPER_AGAIN') != '1') and (not open_page(url)):
        print(f'[bss-android helper] open {url} in your browser')
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if icon:
            icon.close()
        srv.server_close()
        for part in (srv.helper.live, srv.helper.reports, srv.helper.site, srv.helper.updater):
            if part:
                part.close()
        phone.close()
    if srv.helper.replaced:
        print('[bss-android helper] the helper was started once more, and that one goes on' + ('' if alone else '. this window can be closed'))
    if srv.helper.again and os.environ.get('BSS_HELPER_BAT') == '1':
        sys.exit(RESTART)
    if srv.helper.again:
        try:
            sys.exit(subprocess.call([sys.executable, '-m', 'pc_helper.server', *sys.argv[1:]], cwd=ROOT_DIR, env={**os.environ, 'BSS_HELPER_AGAIN': '1'}))
        except KeyboardInterrupt:
            pass
if __name__ == '__main__':
    main()
