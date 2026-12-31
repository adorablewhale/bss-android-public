import errno
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from bss_android import device
from bss_android.common import write_private
from pc_helper import bluestacks
from pc_helper.heard import Heard
from pc_helper.watch import TAKEN
PKG = 'com.roblox.client'
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GONE = 180.0
ADB_PORT, OWN_PORT = ('ANDROID_ADB_SERVER_PORT', '5047')
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def launch(args: list[str], env: dict, out: str) -> subprocess.Popen:
    with open(out, 'wb') as f:
        return subprocess.Popen(args, cwd=HERE, env=env, stdin=subprocess.PIPE, stdout=f, stderr=f, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

def plain(e: OSError) -> str:
    if e.errno == errno.ENOSPC or getattr(e, 'winerror', None) in (39, 112):
        return "this pc's disk is full. make some room, then it goes on by itself"
    return f"windows didn't allow it ({e.strerror or type(e).__name__})"

class Watch:
    AGAIN = 6.0

    def __init__(self, folder: str, start=launch):
        self.folder, self._start = (folder, start)
        self.serial, self.proc, self.port, self.password, self.tried = ('', None, 0, '', -99.0)
        self.server = ''
        self.wrong = ''
        self.heard, self.last = (Heard(), {})

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def follow(self, adb: str, serial: str):
        same = self.serial == serial and self.server == os.environ.get(ADB_PORT, '')
        if same and (self.alive() or time.monotonic() - self.tried < self.AGAIN):
            return
        self.stop()
        self.heard, self.last = (Heard(), {})
        self.serial, self.server, self.tried, self.password = (serial, os.environ.get(ADB_PORT, ''), time.monotonic(), secrets.token_urlsafe(32))
        try:
            self._go(adb, serial)
            self.wrong = ''
        except OSError as e:
            self.wrong = plain(e)

    def _go(self, adb: str, serial: str):
        os.makedirs(self.folder, exist_ok=True)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.port = s.getsockname()[1]
        env = {**os.environ, 'BSS_OVER_ADB': f'{adb}|{serial}', 'BSS_ANDROID_DATA': self.folder, 'BSS_ANDROID_CONFIG': os.path.join(self.folder, 'accounts.json'), 'BSS_PASSWORD': self.password, 'PYTHONUTF8': '1', 'PYTHONUNBUFFERED': '1'}
        self.proc = self._start([sys.executable, '-m', 'pc_helper.watch', str(self.port)], env, os.path.join(self.folder, 'daemon.out'))

    def stop(self):
        proc, self.proc = (self.proc, None)
        if proc is None:
            return
        try:
            proc.stdin.close()
            proc.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()

    def open(self, path: str, body: dict | None, timeout: float):
        headers = {'Authorization': f'Bearer {self.password}', 'Content-Type': 'application/json'}
        return _direct.open(urllib.request.Request(f'http://127.0.0.1:{self.port}{path}', None if body is None else json.dumps(body).encode(), headers), timeout=timeout)

    def ask(self, path: str, body: dict | None=None, timeout: float=15.0) -> dict:
        if path != '/status':
            return self._ask(path, body, timeout)
        got = self.heard.listen(lambda: self._ask(path, body, timeout), lambda st: 'accounts' in st)
        self.last = got if 'accounts' in got else self.last
        return got

    def _ask(self, path: str, body: dict | None, timeout: float) -> dict:
        if not self.alive():
            other = self.proc is not None and self.proc.poll() == TAKEN
            return {'ok': False, 'error': self.wrong or ('another copy of the helper on this pc looks after it already, close that one' if other else 'the helper starts to look after it'), 'away': True}
        try:
            try:
                with self.open(path, body, timeout) as r:
                    got = json.load(r)
            except urllib.error.HTTPError as e:
                with e:
                    got = json.load(e)
        except (OSError, ValueError):
            return {'ok': False, 'error': 'it gives no answer yet, one moment', 'away': True}
        return got if isinstance(got, dict) else {'ok': False, 'error': 'it gave an odd answer', 'away': True}

class Stacks:

    def __init__(self, settings, folder: str, start=launch):
        self.settings, self.folder, self._start = (settings, folder, start)
        self.lock = threading.RLock()
        self.adb = ''
        self.on: dict[str, dict] = {}
        self.coming: set[str] = set()
        self.watches: dict[str, Watch] = {}
        self.names: dict[str, str] = {}
        self.left: dict[str, float] = {}
        self.key_slot = 1

    def known(self) -> dict[str, dict]:
        kept = self.settings.get('stacks')
        return {w: k for w, k in kept.items() if isinstance(k, dict) and isinstance(k.get('slot'), int)} if isinstance(kept, dict) else {}

    def note(self, who: str, **changes):
        with self.lock:
            kept = self.known()
            kept[who] = {'slot': max([k['slot'] for k in kept.values()], default=0) + 1, **kept.get(who, {}), **changes}
            self.settings.set(stacks=kept)

    def drop(self, slot: int) -> dict:
        who = self.who(slot)
        with self.lock:
            if not who or who in self.on:
                return {'ok': False, 'error': 'only one that is closed can be taken off the page'}
            self.settings.set(stacks={w: k for w, k in self.known().items() if w != who})
            if who in self.watches:
                self.watches.pop(who).stop()
        return {'ok': True}

    def who(self, slot) -> str | None:
        return next((w for w, k in self.known().items() if k['slot'] == slot), None)

    def _home(self, who: str) -> str:
        return os.path.join(self.folder, who)

    def _file(self, who: str) -> str:
        return os.path.join(self._home(who), 'accounts.json')

    def follow(self, adb: str, on: dict[str, dict], names: dict[str, str] | None=None):
        with self.lock:
            self.adb, self.on = (adb, on)
            self.names.update({w: d['name'] for w, d in on.items()}, **names or {})
            for who in on:
                if who not in self.known():
                    self.note(who)
            if device.FOUGHT and ADB_PORT not in os.environ:
                os.environ[ADB_PORT] = OWN_PORT
                return
            for who, k in self.known().items():
                if who in on and k.get('ready'):
                    self.left.pop(who, None)
                    if who not in self.watches:
                        self.watches[who] = Watch(self._home(who), self._start)
                    if not self.watches[who].alive():
                        try:
                            self.prepare(who)
                        except OSError as e:
                            self.watches[who].wrong = plain(e)
                            continue
                    self.watches[who].follow(adb, on[who]['serial'])
                elif who in self.watches and time.monotonic() - self.left.setdefault(who, time.monotonic()) >= GONE:
                    self.left.pop(who)
                    self.watches.pop(who).stop()

    def prepare(self, who: str):
        if self._config(who):
            return
        if os.path.isfile(self._file(who)):
            os.replace(self._file(who), self._file(who) + '.broken')
        link, pings = ('', None)
        for other in self.known():
            cfg = self._config(other)
            if cfg:
                link = link or str(cfg.get('globalVipLink') or '')
                pings = pings or next((p for p in [os.path.join(self._home(other), 'alerts.json')] if os.path.isfile(p)), None)
        acc = {'slot': 1, 'name': '', 'role': 'main' if self.known().get(who, {}).get('slot', 1) == 1 else 'alt', 'userId': None, 'pkg': PKG, 'enabled': False, 'vipLink': link}
        write_private(self._file(who), json.dumps({'format': 2, 'display': {}, 'supervisor': {}, 'globalVipLink': link, 'accounts': [acc]}, indent=2) + '\n')
        if pings and (not os.path.isfile(os.path.join(self._home(who), 'alerts.json'))):
            shutil.copyfile(pings, os.path.join(self._home(who), 'alerts.json'))

    def _config(self, who: str) -> dict | None:
        try:
            with open(self._file(who), encoding='utf-8') as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return None
        return cfg if isinstance(cfg, dict) and isinstance(cfg.get('accounts'), list) and cfg['accounts'] and all((isinstance(a, dict) for a in cfg['accounts'])) else None

    def again(self, slot: int | None=None):
        with self.lock:
            for who, w in self.watches.items():
                if slot is None or who == self.who(slot):
                    w.stop()
                    w.serial = ''
            self.follow(self.adb, self.on)

    def close(self):
        with self.lock:
            for w in self.watches.values():
                w.stop()
            self.watches.clear()
            self.on = {}

    def _all(self) -> list[tuple[str, Watch]]:
        with self.lock:
            return [(w, self.watches[w]) for w in sorted(self.watches, key=lambda w: self.known().get(w, {}).get('slot', 99)) if w in self.on]

    def _each(self, path: str, body: dict | None, timeout: float) -> dict[str, dict]:
        rows = self._all()
        if len(rows) < 2:
            return {who: w.ask(path, body, timeout) for who, w in rows}
        with ThreadPoolExecutor(len(rows)) as pool:
            return dict(zip([who for who, _w in rows], pool.map(lambda x: x[1].ask(path, body, timeout), rows)))

    def status(self, timeout: float) -> dict:
        got, rows, ram, did = (self._each('/status', None, timeout), [], [], [])
        some = next((st for st in got.values() if 'accounts' in st), {})
        for who, k in sorted(self.known().items(), key=lambda x: x[1]['slot']):
            st = got.get(who, {})
            there, name = ('accounts' in st and bool(st['accounts']), self.names.get(who, who))
            state = 'starting' if who in self.coming else 'closed' if who not in self.on else 'new' if not k.get('ready') else 'ok' if there else 'starting'
            row = st['accounts'][0] if there else {'name': '', 'role': 'alt', 'userId': None, 'pkg': PKG, 'enabled': False, 'installed': None, 'has_cookie': False, 'has_vip': False, 'process': None, 'login': {'state': 'none'}, 'consent': None}
            rows.append({**row, 'update': st.get('update'), 'slot': k['slot'], 'stack': {'id': who, 'name': name, 'state': state, 'signed': bool(k.get('signed') or row.get('userId'))}})
            if there:
                did += [{**d, 'slot': k['slot']} for d in (st.get('watch') or {}).get('did') or []]
                ram += [f'{name}: {line}' if len(got) > 1 else line for line in st.get('ram_summary') or []]
        ram += bluestacks.memory_words()
        looks = [st['watch'] for st in got.values() if st.get('watch') and st['watch'].get('ago') is not None]
        return {'utc': int(time.time()), 'public': True, 'rights': 'adb', 'vip_end': some.get('vip_end'), 'version': some.get('version'), 'ram': some.get('ram') or {}, 'ram_summary': ram, 'keep_awake': some.get('keep_awake'), 'stacks': True, 'accounts': rows, 'watch': {**max(looks, key=lambda w: w['ago'], default={'every': None, 'ago': None}), 'did': did}}

    def _one(self, slot, path: str, body: dict, timeout: float) -> dict:
        who = self.who(slot)
        w = self.watches.get(who) if who in self.on else None
        if w:
            return w.ask(path, body, timeout)
        return {'ok': False, 'error': "that one isn't set up yet" if who in self.on else 'that bluestacks is still starting, one moment' if who in self.coming else 'that bluestacks is closed, start it first'}

    def ask(self, path: str, body: dict | None=None, timeout: float=15.0) -> dict:
        if body is None:
            if path == '/status':
                return self.status(timeout)
            if path == '/key':
                got = self._each(path, None, timeout)
                who = next((w for w, k in got.items() if k.get('busy')), self.who(self.key_slot))
                k = got.get(who) or next(iter(got.values()), {'ok': False, 'error': 'no bluestacks is set up yet', 'away': True})
                n = self.known().get(who, {}).get('slot')
                return {**k, **{f: n for f in ('slot', 'link_slot') if k.get(f)}}
            return next(iter(self._each(path, None, timeout).values()), {'ok': False, 'error': 'no bluestacks is set up yet', 'away': True})
        field = 'account' if path in ('/control', '/consent', '/login-link', '/login', '/command') else 'slot'
        slot = body.get(field)
        if path == '/accounts' and 'globalVipLink' in body:
            return self._link(body['globalVipLink'], timeout)
        if path == '/alerts':
            return self._pings(body, timeout)
        if slot is None:
            got = self._each(path, body, timeout)
            bad = next((r for r in got.values() if not r.get('ok')), None)
            return bad or next(iter(got.values()), {'ok': False, 'error': 'no bluestacks is set up yet'})
        if path == '/key':
            self.key_slot = slot
        return self._one(slot, path, {**body, field: 1}, timeout)

    def _link(self, link: str, timeout: float) -> dict:
        got = self._each('/accounts', {'slot': 1, 'globalVipLink': link}, timeout)
        bad = next((r for r in got.values() if not r.get('ok')), None)
        if bad:
            return bad
        kept = False
        for who in self.known():
            cfg = self._config(who) if who not in got else None
            if cfg:
                kept = True
                from bss_android.supervisor import set_links
                set_links(cfg, None, {'globalVipLink': link})
                write_private(self._file(who), json.dumps(cfg, indent=2) + '\n')
        return {'ok': True} if got or kept else {'ok': False, 'error': 'set bluestacks up first, then the link'}

    def _pings(self, body: dict, timeout: float) -> dict:
        rows = self._all()
        if not rows:
            return {'ok': False, 'error': 'start one of your bluestacks windows first, then save it' if any((k.get('ready') for k in self.known().values())) else 'no bluestacks is set up yet'}
        res = rows[0][1].ask('/alerts', body, timeout)
        if res.get('ok') and (not body.get('test')):
            kept = os.path.join(self._home(rows[0][0]), 'alerts.json')
            for who in self.known():
                if who in self.watches:
                    if who != rows[0][0]:
                        self.watches[who].ask('/alerts', body, timeout)
                elif os.path.isdir(self._home(who)) and os.path.isfile(kept):
                    shutil.copyfile(kept, os.path.join(self._home(who), 'alerts.json'))
        return res

    def picture(self, slot: int | None=None) -> bytes | None:
        rows = [(who, w) for who, w in self._all() if slot is None or who == self.who(slot)]
        try:
            with rows[0][1].open('/screen.png', None, 20) as r:
                png = r.read()
            return png if png.startswith(b'\x89PNG') else None
        except (IndexError, OSError):
            return None
