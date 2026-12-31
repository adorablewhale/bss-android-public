import ipaddress
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from bss_android.device import discover_adb_devices, find_adb, run_adb
from pc_helper import bluestacks
from pc_helper.heard import Heard, lasted
from pc_helper.stacks import Stacks
from pc_helper.termux import FILES, ROOT_WORDS, Inside, as_root
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 8775
WAYS = ('phone', 'stacks')
START = f'{FILES}/home/bss-android/bss_android/start_daemon.sh'
HOST_RE = re.compile('(?:\\[[0-9a-f:%.]+\\]|[a-z0-9](?:[a-z0-9.\\-]*[a-z0-9])?)', re.IGNORECASE)
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SECRETS = re.compile('_\\|WARNING:[^\\s\\"\']*|(?i:\\.?ROBLOSECURITY)\\s*[=:]\\s*[^\\s;\\"\',}]+|(?i:privateServerLinkCode|linkCode|code)=[\\w%-]+|\\b(?:KEY|FREE)_[\\w-]{8,}|https?://[\\w.]*discord(?:app)?\\.com/api/[^\\s\\"\']+|[\\w|%+/=.-]{64,}')

def hide(text) -> str:
    return SECRETS.sub('(hidden)', str(text))

def state_dir() -> str:
    here = os.environ.get('BSS_HELPER_DIR')
    if here:
        return here
    before = os.path.join(ROOT_DIR, '.bss-android')
    return before if os.path.isdir(before) else run_dir()

def run_dir() -> str:
    return os.environ.get('BSS_HELPER_DIR') or os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'bss-android')

def any_adb() -> str | None:
    return find_adb() or bluestacks.adb()

class Settings:

    def __init__(self, path: str | None=None):
        self.path = path or os.path.join(state_dir(), 'pc_helper.json')
        self.lock = threading.Lock()
        try:
            with open(self.path, 'r', encoding='utf-8-sig') as f:
                kept = json.load(f)
        except (OSError, ValueError):
            kept = {}
        self.data = kept if isinstance(kept, dict) else {}

    def get(self, name: str):
        return self.data.get(name)

    def set(self, **changes):
        with self.lock:
            self.data = {k: v for k, v in {**self.data, **changes}.items() if v is not None}
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                tmp = self.path + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump(self.data, f, indent=2)
                os.replace(tmp, self.path)
            except OSError:
                pass

def is_near(host: str) -> bool:
    host = host.strip('[]').split('%')[0].lower()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return host == 'localhost' or '.' not in host or host.endswith(('.local', '.lan', '.home.arpa', '.ts.net'))
    return ip.is_loopback or ip.is_link_local or any((ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '100.64.0.0/10', 'fc00::/7') if ip.version == ipaddress.ip_network(n).version))

def tidy_url(text: str) -> tuple[str, str | None]:
    m = re.fullmatch(f'http://({HOST_RE.pattern})(?::(\\d{{1,5}}))?/?', text.strip(), re.IGNORECASE)
    if not m or not 0 < int(m.group(2) or PORT) < 65536:
        return ('', f'that is no address of the phone part. it looks like http://192.168.1.20:{PORT}')
    if not is_near(m.group(1)):
        return ('', 'that address is on the open internet, and your logins would travel there unprotected. use adb, or a vpn such as tailscale')
    return (f'http://{m.group(1).lower()}:{m.group(2) or PORT}', None)

class Phone:
    LOOK_EVERY = 3.0
    CALL_EVERY = 15.0

    def __init__(self, settings: Settings, url: str | None=None, serial: str | None=None):
        self.settings = settings
        self.stacks = Stacks(settings, os.path.join(os.path.dirname(settings.path), 'bluestacks'))
        if settings.get('way') not in WAYS:
            before = 'phone' if any(map(settings.get, ('phone', 'adb', 'setup_done'))) else 'stacks' if settings.get('stacks') else None
            if before or settings.get('way'):
                settings.set(way=before)
        self.way = 'phone' if url or serial else settings.get('way')
        self.url = url or (None if serial or self.way == 'stacks' else settings.get('phone')) or None
        self.serial = serial or (None if self.way == 'stacks' else settings.get('adb')) or None
        self.lock = threading.RLock()
        self.adb: str | None = None
        self.devices: list[dict] = []
        self.port: int | None = None
        self.taken: str | None = None
        self.state = 'looking'
        self.looked = -99.0
        self.tried_connect: dict[str, float] = {}
        self.answer: set[str] = set()
        self.starts: dict[tuple[str, str], float] = {}
        self.away: dict[str, float] = {}
        self.connecting = False
        self.lost: float | None = None
        self.adb_heard, self.heard = (Heard(), Heard())
        self.last: dict = {}
        self.old = False
        self.on_status = lambda status: None
        self.tell = lambda who, what: None

    def find(self, now: bool=False):
        if self.url:
            return
        with self.lock:
            if not now and time.monotonic() - self.looked < self.LOOK_EVERY:
                return
            before = self.state
            self.state, port = self._find()
            if self.state != 'ok':
                self.port = self.taken = None
            else:
                self.port = port
            self.looked = time.monotonic()
            self._changed(before)

    def _changed(self, before: str):
        if self.state == 'ok':
            if self.lost and self.last:
                self.tell('adb', f'it is there again after {lasted(time.time() - self.lost)}')
            self.lost = None
        elif self.lost is None:
            self.lost = time.time()
            if before == 'ok' and self.last:
                self.tell('adb', self.words().split('. ')[0])

    @property
    def on_stacks(self) -> bool:
        return self.way == 'stacks'

    def kept(self, name: str) -> str:
        return 'stacks_' + name if self.on_stacks else name

    def _find(self) -> tuple[str, int | None]:
        if not self.way:
            return ('no-way', None)
        if self.on_stacks and (not bluestacks.look()):
            self.devices = []
            return ('no-stacks', None)
        self.adb = any_adb()
        if not self.adb:
            self.devices = []
            return ('no-adb', None)
        if not self._list_devices():
            return ('adb-broken', None)
        self._bluestacks()
        if self.on_stacks:
            return (self._find_stacks(), None)
        want = self.serial
        if want and ':' in want and (not any((d['serial'] == want and d['state'] == 'device' for d in self.devices))) and (time.monotonic() - self.tried_connect.get(want, -99) > self.CALL_EVERY):
            self.tried_connect[want] = time.monotonic()
            self._call(want, 6)
            self._list_devices()
            self._bluestacks()
        if want:
            mine = next((d for d in self.devices if d['serial'] == want), None)
            if not mine:
                return ('gone', None)
        else:
            phones = [d for d in self.devices if not d.get('stacks')]
            if len(phones) != 1:
                return ('choose' if phones else 'no-device', None)
            mine = phones[0]
        if mine['state'] != 'device':
            return ('unauthorized' if mine['state'] in ('unauthorized', 'authorizing') else 'offline', None)
        port = self._forward(mine['serial'])
        self.taken = mine['serial']
        return ('ok', port) if port else ('adb-broken', None)

    def _list_devices(self) -> bool:
        seen = self.adb_heard.listen(lambda: discover_adb_devices(self.adb), lambda s: s['ok'])
        self.devices = seen['devices']
        return seen['ok']

    def _call(self, serial: str, timeout: float) -> str:
        self.connecting = True
        try:
            if any((d['serial'] == serial and d['state'] == 'offline' for d in self.devices)):
                run_adb(self.adb, 'disconnect', serial, timeout=4)
            return run_adb(self.adb, 'connect', serial, timeout=timeout)[1]
        finally:
            self.connecting = False

    def calls_in(self) -> float | None:
        if self.on_stacks or self.url or (not self.serial) or (':' not in self.serial) or (self.state not in ('gone', 'offline')):
            return None
        return 0.0 if self.connecting else max(0.0, self.CALL_EVERY - (time.monotonic() - self.tried_connect.get(self.serial, -99)))

    def _find_stacks(self) -> str:
        found = bluestacks.look()
        there = {d['stacks']: {'serial': d['serial'], 'name': d['model']} for d in self.devices if d.get('stacks') and d['state'] == 'device'}
        mine = {who: d for who, d in there.items() if self._started(who, d['serial'])}
        self.stacks.coming = {d['stacks'] for d in self.devices if d.get('stacks')} - mine.keys()
        for who, d in self.stacks.on.items():
            if who in mine or who in there or who not in self.answer:
                self.away.pop(who, None)
            elif time.monotonic() - self.away.setdefault(who, time.monotonic()) < self.HICCUP:
                mine[who] = d
        self.stacks.coming -= mine.keys()
        was = {w: d['name'] for w, d in self.stacks.on.items()}
        self.stacks.follow(self.adb, mine, {p['id']: p['name'] for p in found['phones']} if found else {})
        for who in was.keys() ^ mine.keys():
            self.tell('bluestacks', f'{was[who]} was closed' if who in was else f"{mine[who]['name']} is open")
        if mine:
            return 'ok'
        if any((k.get('ready') for k in self.stacks.known().values())) and found and found['adb']:
            return 'ok'
        return 'no-stacks' if not found else 'stacks-off' if not found['adb'] else 'stacks-starts' if any((d.get('stacks') for d in self.devices)) else 'stacks-closed'
    HICCUP, NEVER_SAYS = (20.0, 150.0)

    def _started(self, who: str, serial: str) -> bool:
        if who in self.stacks.on and self.stacks.on[who]['serial'] == serial:
            return True
        since = self.starts.setdefault((who, serial), time.monotonic())
        up = run_adb(self.adb, 'shell', 'getprop sys.boot_completed', serial=serial, timeout=4)[1].split()[-1:] == ['1']
        if up or time.monotonic() - since > self.NEVER_SAYS:
            self.starts.pop((who, serial))
            return True
        return False

    def _one_each(self, phones: list[dict]) -> list[dict]:
        by: dict[int, list[dict]] = {}
        for p in phones:
            by.setdefault(p['port'], []).append(p)
        return [p for same in by.values() for p in (same if len(same) == 1 else [next((p for p in same if p['id'] in self.stacks.on), None) or next((p for p in same if bluestacks.has_window(p)), same[0])])]

    def _bluestacks(self):
        phones = self._one_each(bluestacks.running())
        self.answer = {p['id'] for p in phones}
        self.starts = {k: at for k, at in self.starts.items() if k[0] in self.answer}
        ways = {p['id']: (f"127.0.0.1:{p['port']}", f"emulator-{p['port'] - 1}", f"localhost:{p['port']}") for p in phones}
        known = {d['serial'] for d in self.devices if d['state'] == 'device'}
        new = [w[0] for w in ways.values() if not known & set(w) and time.monotonic() - self.tried_connect.get(w[0], -99) > 15]
        for serial in new:
            self.tried_connect[serial] = time.monotonic()
            run_adb(self.adb, 'connect', serial, timeout=6)
        if new:
            self._list_devices()
        for p in phones:
            same = [d for d in self.devices if d['serial'] in ways[p['id']]]
            if same:
                best = next((d for d in same if d['state'] == 'device'), same[0])
                best.update(model=p['name'], stacks=p['id'])
                self.devices = [d for d in self.devices if d is best or d not in same]
        gone = {s for p in (bluestacks.look() or {'phones': []})['phones'] if p['id'] not in ways for s in (f"127.0.0.1:{p['port']}", f"emulator-{p['port'] - 1}")}
        self.devices = [d for d in self.devices if d['state'] == 'device' or d['serial'] not in gone]

    def _forward(self, serial: str) -> int | None:
        _, rows = run_adb(self.adb, 'forward', '--list')
        for row in rows.splitlines():
            part = row.split()
            if len(part) == 3 and part[0] == serial and (part[2] == f'tcp:{PORT}') and part[1].startswith('tcp:') and part[1][4:].isdigit():
                return int(part[1][4:])
        code, out = run_adb(self.adb, 'forward', 'tcp:0', f'tcp:{PORT}', serial=serial)
        last = out.split()[-1] if out.split() else ''
        return int(last) if code == 0 and last.isdigit() else None

    def close(self):
        with self.lock:
            if self.port and self.taken and self.adb:
                run_adb(self.adb, 'forward', '--remove', f'tcp:{self.port}', serial=self.taken, timeout=4)
            self.port = self.taken = None
            self.stacks.close()

    def base(self) -> str | None:
        return self.url or (f'http://127.0.0.1:{self.port}' if self.port else None)

    def name(self) -> str:
        if self.url:
            return self.url.split('://')[-1]
        if self.on_stacks:
            return ' and '.join((d['name'] for d in self.stacks.on.values())) or 'bluestacks'
        d = next((d for d in self.devices if d['serial'] == (self.taken or self.serial)), None)
        return ((d or {}).get('model') or '').replace('_', ' ') or self.taken or self.serial or ''

    def words(self) -> str:
        if self.on_stacks:
            return {'no-adb': "adb is missing on this pc, so the helper can't talk to bluestacks", 'adb-broken': 'adb on this pc gives no answer. close bluestacks, start it again and wait a moment', 'stacks-closed': 'bluestacks is closed', 'stacks-starts': "bluestacks is there, but its android doesn't answer yet. after a start that takes about half a minute", 'stacks-off': f'bluestacks is on this pc, but adb is off there: {bluestacks.ADB_SWITCH}', 'no-stacks': "bluestacks 5 isn't on this pc"}.get(self.state, 'looking for bluestacks')
        over = bool(self.serial and ':' in self.serial)
        return {'no-adb': "adb is missing on this pc, so the phone can't be found", 'adb-broken': 'adb on this pc gives no answer. unplug the phone, plug it in again and wait a moment', 'gone': f'nobody answers at {self.serial}. is the phone on, and does its app still show this address for adb?' if over else "the phone isn't on its cable any more. plug it in again and unlock it", 'no-way': 'say first where your games run', 'no-device': 'no phone is connected yet', 'choose': 'more than one device is connected, pick the phone first', 'unauthorized': 'the phone asks whether this pc may use it: allow it on its screen', 'offline': 'the phone took the call and then said nothing. mostly that is over after a moment. if it stays, switch adb off and on again on the phone' if over else "the phone is connected but doesn't answer adb. unplug it and plug it in again"}.get(self.state, 'looking for the phone')

    def _open(self, path: str, raw: bytes | None, timeout: float):
        base = self.base()
        if not base:
            self.find()
            base = self.base()
        if not base:
            raise LookupError(self.words())
        return _direct.open(urllib.request.Request(base + path, raw, {'Content-Type': 'application/json'} if raw is not None else {}), timeout=timeout)

    def _failed(self, e: Exception) -> str:
        if isinstance(e, LookupError):
            return str(e)
        slow = isinstance(e, TimeoutError) or isinstance(getattr(e, 'reason', None), TimeoutError)
        if not self.url:
            self.find()
            if self.state != 'ok':
                return self.words()
        if slow:
            return 'the phone took too long to answer'
        if self.url:
            return "the phone doesn't answer. is it on, and does the phone part run there?"
        return "the phone is connected, but the phone part doesn't run there yet"

    def ask(self, path: str, body: dict | None=None, timeout: float=15.0) -> dict:
        if path != '/status':
            return self._ask(path, body, timeout)
        heard = self.heard
        gone = heard.away
        got = heard.listen(lambda: self._ask(path, body, timeout), lambda st: 'accounts' in st or self._is_old(st))
        self.old = self._is_old(got)
        if 'accounts' in got:
            if heard.told and gone:
                self.tell('phone', f'the phone part answers again after {lasted(time.time() - gone)}')
            heard.told, self.last = (False, got)
            self.on_status(got)
        elif heard.away and gone and (not heard.told) and self.last and (time.time() - gone > 10) and (self.url or self.state == 'ok'):
            heard.told = True
            self.tell('phone', heard.words)
        return got

    @staticmethod
    def _is_old(got: dict) -> bool:
        return not got.get('away') and 'accounts' not in got

    def _ask(self, path: str, body: dict | None, timeout: float) -> dict:
        if self.on_stacks:
            self.find()
            return self.stacks.ask(path, body, timeout) if self.state == 'ok' else {'ok': False, 'error': self.words(), 'away': True}
        raw = None if body is None else json.dumps(body).encode('utf-8')
        try:
            try:
                with self._open(path, raw, timeout) as r:
                    text = r.read()
            except urllib.error.HTTPError as e:
                text = e.read()
                if not text.lstrip().startswith(b'{'):
                    return {'ok': False, 'error': f'the phone part answered with error {e.code}'}
        except Exception as e:
            return {'ok': False, 'error': self._failed(e), 'away': True}
        try:
            got = json.loads(text.decode('utf-8'))
        except ValueError:
            got = None
        if not isinstance(got, dict):
            return {'ok': False, 'error': 'something else than the phone part answers there', 'away': True}
        return got

    def picture(self, slot: int | None=None) -> bytes | None:
        if self.on_stacks:
            return self.stacks.picture(slot)
        try:
            with self._open('/screen.png', None, 20) as r:
                png = r.read()
            return png if png.startswith(b'\x89PNG') else None
        except Exception:
            return None

    def choose(self, serial: str) -> dict:
        with self.lock:
            self.find(now=True) if not self.url else self._list()
            if not any((d['serial'] == serial for d in self.devices)):
                return {'ok': False, 'error': "that one isn't connected any more"}
            if any((d['serial'] == serial and d.get('stacks') for d in self.devices)):
                return {'ok': False, 'error': 'that is an emulator on this pc and no phone'}
            self._take(serial)
            return {'ok': self.state == 'ok', **({} if self.state == 'ok' else {'error': self.words()})}

    def _list(self):
        self.adb, self.devices = (any_adb(), [])
        if self.adb:
            self._list_devices()
            self._bluestacks()

    def _anew(self):
        self.heard, self.last, self.lost, self.old = (Heard(), {}, None, False)

    def _take(self, serial: str | None):
        self.close()
        if serial != self.serial or self.url:
            self._anew()
        self.url, self.serial, self.way = (None, serial, 'phone')
        self.settings.set(phone=None, adb=serial, way='phone')
        self.find(now=True)

    def connect(self, address: str) -> dict:
        address = str(address or '').strip()
        if '://' in address:
            url, wrong = tidy_url(address)
            if wrong:
                return {'ok': False, 'error': wrong}
            with self.lock:
                before, self.url = (self.url, url)
                st = self._ask('/status', None, 6)
                if st.get('away') or 'accounts' not in st:
                    self.url = before
                    return {'ok': False, 'error': f'no phone part answers at {url}'}
                self._anew()
                self.way = 'phone'
                self.settings.set(phone=url, way='phone')
            return {'ok': True}
        m = re.fullmatch(f'({HOST_RE.pattern})(?::(\\d{{1,5}}))?', address, re.IGNORECASE)
        if not m or not 0 < int(m.group(2) or 5555) < 65536:
            return {'ok': False, 'error': 'that is no address. an adb address looks like 192.168.1.20:5555'}
        serial = f'{m.group(1)}:{m.group(2) or 5555}'
        with self.lock:
            adb = self.adb = any_adb()
            if not adb:
                self.state = 'no-adb'
                return {'ok': False, 'error': self.words()}
            out = self._call(serial, 12)
            if 'authenticate' in out:
                pass
            elif 'connected to' not in out:
                return {'ok': False, 'error': f"adb can't reach {serial}. is the phone on, and is adb over the network switched on there?"}
            self._take(serial)
            for _ in range(4):
                if self.state in ('ok', 'unauthorized'):
                    break
                time.sleep(0.6)
                self.find(now=True)
        if self.state not in ('ok', 'unauthorized'):
            return {'ok': False, 'error': self.words()}
        if not is_near(m.group(1)):
            return {'ok': True, 'note': "connected. this address is on the open internet: adb doesn't hide what it sends there, your logins included"}
        return {'ok': True}

    def again(self) -> dict:
        if not self.on_stacks and (not self.url) and self.serial and (':' in self.serial):
            res = self.connect(self.serial)
            return {**res, 'note': res.get('note') or 'it is connected'} if res['ok'] else res
        with self.lock:
            if self.on_stacks:
                self.tried_connect.clear()
            self.find(now=True)
        away = self.url and 'accounts' not in self.ask('/status', timeout=5)
        ok = not away if self.url else self.state == 'ok'
        return {'ok': ok, **({'note': 'it is there'} if ok else {'error': self.heard.words if self.url else self.words()})}

    def forget(self) -> dict:
        with self.lock:
            self._take(None)
        return {'ok': True}

    def go(self, way: str, look: bool=True) -> dict:
        if way not in WAYS:
            return {'ok': False, 'error': 'bluestacks or ugphone?'}
        with self.lock:
            if way != self.way:
                self.close()
                self.way = way
                self.url, self.serial = (None, None) if way == 'stacks' else (self.settings.get('phone') or None, self.settings.get('adb') or None)
                self.state, self.looked = ('looking', -99.0)
                self._anew()
                self.settings.set(way=way)
            if look:
                self.find(now=True)
        return {'ok': True}

    def _serial(self) -> str | None:
        self.adb = self.adb or any_adb()
        if not self.adb:
            return None
        if self.url and self.serial and (':' in self.serial):
            run_adb(self.adb, 'connect', self.serial, timeout=5)
        return self.taken or self.serial

    def start_daemon(self) -> dict:
        if self.on_stacks:
            self.stacks.again()
            return {'ok': True}
        if not self.url:
            self.find(now=True)
            if self.state != 'ok':
                return {'ok': False, 'error': self.words()}
        serial = self._serial()
        if not serial:
            return {'ok': False, 'error': self.words() if not self.adb else 'the phone part can only be started over adb, and no adb device is set'}
        there = f'if [ -f {START} ]; then sh {START}; else echo missing; fi'
        how, out = as_root(self.adb, serial, there)
        if how == 'none' and run_adb(self.adb, 'shell', 'pm path com.termux', serial=serial)[1].startswith('package:'):
            try:
                how, out = ('ok', self.inside(serial).as_termux(there, 'start', timeout=90)[1])
            except LookupError as e:
                return {'ok': False, 'error': str(e)}
        words = out.split()
        if 'started' in words:
            return {'ok': True}
        if 'missing' in words or how == 'none':
            return {'ok': False, 'error': "the phone part isn't on the phone yet: set the phone up first"}
        return {'ok': False, 'error': ROOT_WORDS.get(how) or "the phone part didn't start" + (f': {hide(out)[-160:]}' if out else '')}

    def inside(self, serial: str) -> Inside:
        return Inside(self.adb, serial)

    def missing_copies(self, pkgs: list[str]) -> list[str] | None:
        if self.url or self.state != 'ok' or (not self.taken):
            return None
        code, out = run_adb(self.adb, 'shell', 'pm list packages com.roblox', serial=self.taken)
        if code or ('package:' not in out and out):
            return None
        there = {row.split(':', 1)[1].strip() for row in out.splitlines() if row.startswith('package:')}
        return [p for p in pkgs if p not in there]
