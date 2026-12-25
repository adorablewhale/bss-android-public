import hashlib
import http.client
import io
import json
import os
import re
import subprocess
import tarfile
import threading
import time
import urllib.request
from bss_android.apk_cloner import MARK, NAMES, SMALLEST, inspect_apk
from bss_android.common import PUBLIC_BUILD, VERSION
from bss_android.device import run_adb
from pc_helper import bluestacks
from pc_helper.browsers import reg
from pc_helper.phone import ROOT_DIR, Phone, hide
from pc_helper.setup import ADB_COMMAND
from pc_helper.stacks import PKG
from pc_helper.termux import TERMUX, Inside, Stop
RELEASE = 'https://api.github.com/repos/termux/termux-app/releases/latest'
RELEASE_PAGE = 'https://github.com/termux/termux-app/releases'
FILES = 'https://github.com/termux/termux-app/releases/download/'
PROCESSORS = {'aarch64': 'arm64-v8a', 'x86_64': 'x86_64', 'armv8l': 'armeabi-v7a', 'armv7l': 'armeabi-v7a', 'i686': 'x86', 'i386': 'x86'}
KNOWN_TAG = 'v0.118.3'
KNOWN = {'arm64-v8a': '72fdb596045116bf5ba1b5bdf5b26fddb9acc0bd074ad9f2da9eb0ae85e83a4e', 'armeabi-v7a': '89416397b70f9ff67a0044e8abe6ef82487cd48fcf543e2d23e02688cc541cf0', 'x86_64': '3550e61f4d9eb49b712fd1bd9519dc37085a4d8eb597c57a340f0a64859b7144', 'x86': 'b6a980ac2fbda1c61edc7be389ce69da9a90af8444d27164b5e20b7a22442570'}
SENT = ('bss_android', 'autoexec', 'install.sh', 'accounts.example.json')
LOADER = '/sdcard/Delta/Autoexecute/bss_loader.luau'
BY_HAND = 'do it by hand, the other way below says how'
ENDS = {'setup': ('the phone is set up', 'setting it up'), 'refresh': ("the phone's part is new", "renewing the phone's part"), 'copies': ('the roblox copies are made', 'making the copies'), 'adb': ('adb is on this pc', 'getting adb'), 'stack_setup': ('bluestacks is set up', 'setting up bluestacks')}
PHONE_SAYS = (('USER_RESTRICTED', 'the phone didn\'t allow it. in its developer options switch on "install via usb", then press again'), ('INSUFFICIENT_STORAGE', 'the phone has too little free space'), ('UPDATE_INCOMPATIBLE', 'another termux is on the phone already. uninstall that one and press again'), ('NO_MATCHING_ABIS', "that termux isn't made for this phone's processor"), ('VERIFICATION_FAILURE', "the phone's own check for harmful apps stopped it. allow it on its screen, then press again"))
OTHER_ANDROID = "this delta doesn't run in {label}, that is android {android}. make a new one in bluestacks' multi-instance manager, pie 64-bit, and press again"
CLOSED = "{label} was closed or doesn't answer any more. start it again, wait until its home screen is there, then press again"
HALF = "the delta on this pc isn't whole. delete it, download it again, then press again"
STACK_SAYS = (('INSUFFICIENT_STORAGE', '{label} has too little room. delete apps there that nobody needs, then press again'), ('UPDATE_INCOMPATIBLE', "delta can't replace the roblox in {label}. uninstall that one there, then press again"), ('VERSION_DOWNGRADE', 'the roblox in {label} is newer than the delta on this pc. get the newest delta, then press again'), ('NO_MATCHING_ABIS', OTHER_ANDROID), ('OLDER_SDK', OTHER_ANDROID), ('VERIFICATION_FAILURE', 'the check for harmful apps in {label} stopped it. allow it there, then press again'), ('PARSE_FAILED', HALF), ('INVALID_APK', HALF), ('took too long', '{label} took too long to install delta. is this pc very busy? close other programs, then press again'), ('offline', CLOSED), ('not found', CLOSED), ('error: closed', CLOSED))
STACK_LOOK = f'echo sdk=$(getprop ro.build.version.sdk); echo android=$(getprop ro.build.version.release); echo room=$(df -k /data 2>/dev/null | tail -n 1); p=$(pm path {PKG} 2>/dev/null | head -n 1); p=${{p#package:}}; echo app=$p; if [ -r "$p" ]; then for w in {MARK} AndroidManifest.xml; do if tail -c 9000000 "$p" | grep -q $w; then echo has=$w; break; fi; done; echo $(dumpsys package {PKG} | grep versionName | head -n 1); fi'

def newer(one: str | None, than: str | None) -> bool:
    a, b = ([int(n) for n in re.findall('\\d+', v or '')] for v in (one, than))
    return bool(a and b) and a > b

def get(url: str, timeout: float=20):
    got = urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'bss-android-helper'}), timeout=timeout)
    if not got.geturl().startswith('https://'):
        got.close()
        raise Stop("github sent the download to an address that isn't protected")
    return got

def pick(release: dict, abi: str, sums: str | None=None) -> dict:
    named = re.compile(f'termux-app_[\\w.+-]*_{re.escape(abi)}\\.apk')
    row = next((a for a in release.get('assets') or [] if named.fullmatch(str(a.get('name'))) and 'apt-android-5' not in a['name']), None)
    if not row or not str(row.get('browser_download_url')).startswith(FILES):
        raise Stop(f'termux has no app for this processor ({abi})')
    name, tag, found = (row['name'], str(release.get('tag_name')), {})
    if re.fullmatch('sha256:[0-9a-f]{64}', str(row.get('digest'))):
        found['github'] = row['digest'][7:]
    for line in (sums or '').splitlines():
        part = line.split()
        if len(part) == 2 and part[1].lstrip('*') == name and re.fullmatch('[0-9a-f]{64}', part[0]):
            found["termux' own list"] = part[0]
    if tag == KNOWN_TAG and abi in KNOWN:
        found['the helper'] = KNOWN[abi]
    if not found:
        raise Stop(f"nobody names a checksum for {name}, so the helper doesn't install it. {BY_HAND}")
    if len(set(found.values())) > 1:
        raise Stop(f"the checksums of {name} don't fit together, so the helper doesn't install it. {BY_HAND}")
    size = row['size'] if isinstance(row.get('size'), int) else 0
    return {'file': name, 'url': row['browser_download_url'], 'size': size, 'mb': round(size / 1000000.0) or None, 'version': tag.lstrip('v'), 'sum': next(iter(found.values())), 'sum_from': ' and '.join(found)}

def downloads() -> str:
    moved = reg('HKCU', 'Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\User Shell Folders', '{374DE290-123F-4565-9164-39C4925E467B}')
    return os.path.expandvars(moved) if moved else os.path.join(os.path.expanduser('~'), 'Downloads')

def delta_page() -> str:
    with open(os.path.join(ROOT_DIR, 'accounts.example.json'), encoding='utf-8') as f:
        return json.load(f)['delta']['android_page']

class OnePress:

    def __init__(self, phone: Phone, folder: str, log=lambda who, what: None, fetch=get):
        self.phone, self.folder, self.log, self.fetch = (phone, folder, log, fetch)
        self.lock = threading.Lock()
        self.job = {'busy': False, 'kind': None, 'step': '', 'n': 0, 'of': 0, 'pct': None, 'hint': '', 'lines': [], 'ok': None, 'error': None, 'count': 0}
        self.seen: dict[str, tuple[float, dict]] = {}
        self.found: tuple[float, str, dict] | None = None
        self.answers_in = 40
        self.looked_into: dict[tuple, dict] = {}
        self.versions: dict[str, tuple[float, str | None]] = {}
        self.pause = 0.5

    def look(self, serial: str, fresh: bool=False) -> dict:
        at, kept = self.seen.get(serial, (-99.0, {}))
        if not fresh and time.monotonic() - at < 10:
            return kept
        code, out = run_adb(self.phone.adb, 'shell', f'echo cpu=$(uname -m); echo abis=$(getprop ro.product.cpu.abilist); echo sdk=$(getprop ro.build.version.sdk); echo android=$(getprop ro.build.version.release); echo termux=$(pm path {TERMUX} 2>/dev/null | head -n 1)', serial=serial, timeout=15)
        rows = dict((row.strip().split('=', 1) for row in out.splitlines() if '=' in row))
        if code or not rows.get('sdk', '').isdigit():
            return {}
        abis = [a.strip() for a in rows.get('abis', '').split(',') if a.strip()]
        real = PROCESSORS.get(rows.get('cpu', ''))
        there = {'abi': next((a for a in ([real] if real in abis or not abis else []) + abis if a in KNOWN), None), 'sdk': int(rows['sdk']), 'android': rows.get('android', ''), 'termux': rows.get('termux', '').startswith('package:')}
        self.seen[serial] = (time.monotonic(), there)
        return there

    def release(self, abi: str) -> dict:
        if self.found and self.found[1] == abi and (time.monotonic() - self.found[0] < 600):
            return self.found[2]
        try:
            with self.fetch(RELEASE) as r:
                rel = json.load(r)
            listed = next((a for a in rel.get('assets') or [] if str(a.get('name')).endswith('_sha256sums') and 'apt-android-5' not in a['name']), None)
            sums = None
            if listed and str(listed.get('browser_download_url')).startswith(FILES):
                with self.fetch(listed['browser_download_url']) as r:
                    sums = r.read(20000).decode('ascii', 'replace')
        except (OSError, ValueError, AttributeError):
            name = f'termux-app_{KNOWN_TAG}+github-debug_{abi}.apk'
            rel, sums = ({'tag_name': KNOWN_TAG, 'assets': [{'name': name, 'browser_download_url': f"{FILES}{KNOWN_TAG}/{name.replace('+', '%2B')}"}]}, None)
        self.found = (time.monotonic(), abi, pick(rel, abi, sums))
        return self.found[2]

    def plan(self) -> dict:
        self.phone.find()
        serial = self.phone.taken
        there = self.look(serial) if serial else {}
        if not there:
            return {'ready': False, 'words': '', 'check': '', 'error': None}
        out = {'ready': True, 'termux': there['termux'], 'check': '', 'error': None}
        rest = "python, java and a few tools from termux' own servers (some hundred mb)"
        try:
            t = self._which(there)
            if t:
                out['words'] = f"this gets termux {t['version']}{(', ' + str(t['mb']) + ' mb,' if t['mb'] else '')} from its github page, installs it on the phone, and lets it fetch {rest}. the phone part itself comes from this pc. it takes a few minutes, and nothing has to be typed"
                out['check'] = f"termux is only installed when its checksum is right ({t['sum'][:12]}…, from {t['sum_from']})"
            else:
                out['words'] = f'termux is on the phone already. this puts the phone part into it and lets it fetch {rest}. it takes a few minutes, and nothing has to be typed'
        except Stop as e:
            out.update(ready=False, words='', error=str(e))
        return out

    def _which(self, there: dict) -> dict | None:
        if there['sdk'] < 24:
            raise Stop(f"this is android {there['android']}, and termux needs 7 or newer")
        if there['termux']:
            return None
        if not there['abi']:
            raise Stop(f"the helper doesn't know this phone's processor. {BY_HAND}")
        return self.release(there['abi'])

    def delta(self) -> dict | None:
        try:
            files = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(downloads()) if e.name.lower().endswith('.apk') and NAMES.search(e.name) and e.is_file()]
        except OSError:
            return None
        for key in sorted((f for f in files if f[1] > SMALLEST), reverse=True)[:5]:
            if key not in self.looked_into:
                try:
                    got = inspect_apk(key[2])
                except OSError:
                    continue
                self.looked_into[key] = {'path': key[2], 'name': os.path.basename(key[2]), 'mb': round(key[1] / 1000000.0), 'version': got['version'], 'wrong': None if got['has_delta'] else "isn't whole" if got.get('error') else 'has no delta in it'}
            if not self.looked_into[key]['wrong']:
                return self.looked_into[key]
        return None

    def not_delta(self) -> str:
        last = max(((k[0], f) for k, f in self.looked_into.items() if f['wrong'] and os.path.isfile(k[2])), key=lambda x: x[0], default=None)
        return f"the file {last[1]['name']} in your downloads {last[1]['wrong']}, download it from delta's page again" if last else ''

    def older(self, apk: dict) -> list[str]:
        on = self.phone.stacks.on if self.phone.on_stacks else {}
        out = []
        for who, info in on.items():
            at, version = self.versions.get(who, (-99.0, None))
            if time.monotonic() - at > 60:
                try:
                    version = self._stack_look(info)['version']
                except Stop:
                    version = None
                self.versions[who] = (time.monotonic(), version)
            if newer(apk['version'], version):
                out.append(info['name'])
        return out

    def delta_look(self, _data=None) -> dict:
        found = self.delta()
        return {'ok': True, 'page': delta_page(), 'file': found and {k: found[k] for k in ('name', 'mb', 'version')}, 'wrong': '' if found else self.not_delta(), 'older': self.older(found) if found else []}

    def snapshot(self, _data=None) -> dict:
        with self.lock:
            return {**self.job, 'lines': [dict(line) for line in self.job['lines']]}

    def _step(self, text: str, hint: str=''):
        with self.lock:
            self.job.update(step=text, hint=hint, pct=None, n=self.job['n'] + 1)

    def start(self, kind: str, copies: int=0, from_pc: bool=False) -> dict:
        if kind == 'adb':
            serial = ''
        elif kind == 'stack_setup':
            self.phone.find(now=True)
            if not self.phone.on_stacks or not self.phone.stacks.on:
                return {'ok': False, 'error': self.phone.words() if self.phone.state != 'ok' else 'start bluestacks first'}
            serial = ''
        else:
            self.phone.find(now=True)
            serial = self.phone.taken or ''
            if not serial:
                return {'ok': False, 'error': 'this goes over adb, and the phone is reached by its address only' if self.phone.url else self.phone.words()}
        if kind == 'copies' and (not 1 <= copies <= 8):
            return {'ok': False, 'error': '1 to 8 copies'}
        apk = self.delta() if from_pc else None
        if from_pc and (not apk):
            return {'ok': False, 'error': "delta isn't among this pc's downloads any more"}
        with self.lock:
            if self.job['busy']:
                return {'ok': False, 'error': 'it is at work already'}
            self.job.update(busy=True, kind=kind, step='looking at bluestacks' if kind == 'stack_setup' else 'looking at the phone', n=0, of=0, pct=None, hint='', lines=[], ok=None, error=None)
        threading.Thread(target=self._run, args=(kind, serial, copies, apk), daemon=True).start()
        return {'ok': True}

    def refresh(self, failed) -> bool:
        serial = self.phone.taken
        try:
            if not serial or self.phone.inside(serial).way() != 'root':
                return False
        except Stop:
            return False
        with self.lock:
            if self.job['busy']:
                return False
            self.job.update(busy=True, kind='refresh', step='looking at the phone', n=0, of=3, pct=None, hint='', lines=[], ok=None, error=None)
        self._run('refresh', serial, 0, None)
        if not self.job['ok'] and any((line['ours'] and 'one before is back' in line['text'] for line in self.job['lines'])):
            failed()
        return bool(self.job['ok'])

    def loaders(self):
        mine, known = (self.loader()[1], self.phone.stacks.known())
        for who, info in dict(self.phone.stacks.on).items():
            if known.get(who, {}).get('ready') and known[who].get('loader') != mine:
                code, _ = run_adb(self.phone.adb, 'push', self.loader()[0], LOADER, serial=info['serial'], timeout=60)
                if not code:
                    self.phone.stacks.note(who, loader=mine)
                    self.log('bluestacks', f"the loader in {info['name']} is new, its game takes it at its next start")

    @staticmethod
    def loader() -> tuple[str, str]:
        path = os.path.join(ROOT_DIR, 'autoexec', 'bss_loader.luau')
        with open(path, 'rb') as f:
            return (path, hashlib.sha256(f.read()).hexdigest())

    def _run(self, kind: str, serial: str, copies: int, apk: dict | None):
        why = None
        try:
            if kind == 'adb':
                self._adb()
            elif kind == 'stack_setup':
                self._stack_setup(apk)
            elif kind == 'setup':
                self._setup(serial)
            elif kind == 'refresh':
                self._refresh(serial)
            else:
                self._copies(serial, copies, apk)
        except Stop as e:
            why = hide(e)
        except Exception as e:
            why = f'it broke off ({type(e).__name__})'
        self.seen.clear()
        self.versions.clear()
        who = 'this pc' if kind == 'adb' else 'bluestacks' if kind == 'stack_setup' else 'phone'
        self.log(who, ENDS[kind][0] if why is None else f'{ENDS[kind][1]}: {why}')
        with self.lock:
            self.job.update(busy=False, ok=why is None, error=why, hint='', pct=None, count=self.job['count'] + 1)

    def _stack_look(self, info: dict) -> dict:
        code, out = run_adb(self.phone.adb, 'shell', STACK_LOOK, serial=info['serial'], timeout=30)
        rows = dict((row.strip().split('=', 1) for row in out.splitlines() if '=' in row))
        if code or not rows.get('sdk', '').isdigit():
            raise Stop(f"{info['name']} gives no answer. is its window open? wait until its home screen is there, then press again")
        room = re.search('(\\d+)\\s+\\d+%', rows.get('room', ''))
        return {'android': rows.get('android', ''), 'app': bool(rows.get('app')), 'version': rows.get('versionName') or None, 'delta': {MARK: True, 'AndroidManifest.xml': False}.get(rows.get('has', '')), 'free_mb': int(room[1]) // 1024 if room else None}

    def _stack_setup(self, apk: dict | None):
        on, known = (dict(self.phone.stacks.on), self.phone.stacks.known())
        if not on:
            raise Stop('bluestacks is closed. start it, wait until its home screen is there, then press again')
        todo = [(w, d) for w, d in on.items() if not known.get(w, {}).get('ready') or (apk and newer(apk['version'], self._stack_look(d)['version']))] or list(on.items())
        wrong = []
        for i, (who, info) in enumerate(todo):
            with self.lock:
                self.job.update(of=4 * len(todo), n=4 * i)
            try:
                self._one_stack(who, info, apk)
            except Stop as e:
                wrong.append(str(e))
        little = bluestacks.memory()
        if little and little[1] < 2 * bluestacks.TIGHT:
            self._line(f'[bss] this pc has only {little[1] / 1024:.1f} gb of memory left. when bluestacks stutters or closes by itself, close other programs or play with fewer accounts')
        if wrong:
            raise Stop('. '.join(wrong))

    def _one_stack(self, who: str, info: dict, apk: dict | None):
        serial, label = (info['serial'], info['name'])
        self._step(f'looking for delta in {label}')
        there = self._stack_look(info)
        if there['app'] and there['delta'] is False:
            raise Stop(f'the roblox in {label} has no delta in it. uninstall it there, then press again')
        if not there['app'] or (apk and newer(apk['version'], there['version'])):
            apk = apk or self.delta()
            if not apk:
                raise Stop(f"delta isn't in {label} yet. {self.not_delta() or 'download delta for android first, then press again'}")
            if there['free_mb'] is not None and there['free_mb'] < 3 * apk['mb']:
                raise Stop(f"{label} has {there['free_mb'] / 1024:.1f} gb of room and delta needs about {3 * apk['mb'] / 1024:.1f}. delete apps there that nobody needs, then press again")
            self._step(f"installing {apk['name']} ({apk['mb']} mb) into {label}", 'this takes about a minute')
            self._install(serial, apk['path'], f"bluestacks didn't install delta into {label}", [(w, s.format(label=label, android=there['android'])) for w, s in STACK_SAYS])
            self._line(f"[bss] {apk['name']} is in {label} now")
        else:
            self._line(f'[bss] delta is in {label} already' + (f", version {there['version']}" if there['version'] else ''))
        self._step(f"putting bss's loader into {label}")
        self._stack_files(serial, label)
        self._step(f'waiting until bss answers for {label}')
        self.phone.stacks.note(who, ready=True, loader=self.loader()[1])
        until, said = (time.monotonic() + self.answers_in, '')
        while True:
            self.phone.find(now=True)
            w = self.phone.stacks.watches.get(who)
            got = w.ask('/status', timeout=5) if w else {'error': f'{label} was closed meanwhile, start it again'}
            if 'accounts' in got:
                break
            said = got.get('error') or said
            if time.monotonic() > until:
                raise Stop(f"{label} is set up, but bss doesn't answer for it yet ({said}). close the helper and start it again")
            time.sleep(self.pause)
        self._line(f'[bss] {label} is ready')

    def _stack_files(self, serial: str, label: str):

        def order(*args, timeout=30) -> str:
            code, out = run_adb(self.phone.adb, *args, serial=serial, timeout=timeout)
            if code:
                raise Stop(f"{label} didn't take the files of bss ({hide(' '.join(out.split()))[-120:]}). is it still open? press again")
            return out
        for right in ('READ', 'WRITE'):
            run_adb(self.phone.adb, 'shell', f'pm grant {PKG} android.permission.{right}_EXTERNAL_STORAGE', serial=serial, timeout=15)
        settings = '/sdcard/Delta/Internals/Settings'
        order('shell', f'mkdir -p /sdcard/Delta/Autoexecute {settings}')
        order('push', self.loader()[0], LOADER, timeout=60)
        try:
            cfg = json.loads(order('shell', f'cat {settings}/.deltaconfig.json 2>/dev/null || true'))
        except ValueError:
            cfg = {}
        mine = os.path.join(self.folder, '.deltaconfig.json')
        os.makedirs(self.folder, exist_ok=True)
        with open(mine, 'w', encoding='utf-8', newline='\n') as f:
            json.dump({**(cfg if isinstance(cfg, dict) else {}), 'AutoExecute': True, 'SelectedUI': 'OLD'}, f)
        order('push', mine, f'{settings}/.deltaconfig.json')

    def _setup(self, serial: str):
        there = self.look(serial, fresh=True)
        if not there:
            raise Stop('the phone gives no answer over adb')
        app = self._which(there)
        inside = self.phone.inside(serial)
        with self.lock:
            self.job['of'] = 6 if app else 4
        if app:
            self._step(f"getting termux from github ({app['mb'] or 35} mb)")
            apk = self._download(app)
            self.log('phone', f"termux {app['version']}: loaded from github, the checksum is right")
            self._step('installing termux', 'if the phone asks whether that is all right, allow it on its screen')
            self._install(serial, apk)
        else:
            for right in ('READ', 'WRITE'):
                run_adb(self.phone.adb, 'shell', f'pm grant {TERMUX} android.permission.{right}_EXTERNAL_STORAGE', serial=serial)
        self._step('bringing the phone part over')
        base = inside.base()
        if inside.at_work() != 'setup':
            self._send(serial, base)
        self._step('opening termux. it unpacks itself the first time', 'leave the phone alone for a moment, the helper types there')
        self._work(inside, 'setup', f'mkdir -p "$HOME/.bss-android/from-pc" && cd "$HOME/.bss-android/from-pc" && rm -rf files && tar -xf {base}/phone-part.tar && bash files/install.sh && rm -rf files', lambda: self._step('installing the phone part, that takes a few minutes', 'if the phone asks something, about root or about files, allow it there'))
        run_adb(self.phone.adb, 'shell', f'rm -f {base}/phone-part.tar', serial=serial)
        self._step('waiting until the phone part answers')
        until = time.monotonic() + self.answers_in
        while 'accounts' not in self.phone.ask('/status', timeout=5):
            if time.monotonic() > until:
                raise Stop('it is installed, but it doesn\'t answer yet. press "start the phone part"')
            time.sleep(Inside.PAUSE)

    def _refresh(self, serial: str):
        inside = self.phone.inside(serial)
        base = inside.base()
        self._step("bringing the phone's part over", 'the games go on')
        if inside.at_work() not in (None, 'refresh'):
            raise Stop('something is still going on in termux')
        if not inside.at_work():
            self._send(serial, base)
        self._step('putting it in place', 'the games go on')
        self._work(inside, 'refresh', f'mkdir -p "$HOME/.bss-android/from-pc" && cd "$HOME/.bss-android/from-pc" && rm -rf files && tar -xf {base}/phone-part.tar && bash files/install.sh --files && rm -rf files', lambda: None)
        run_adb(self.phone.adb, 'shell', f'rm -f {base}/phone-part.tar', serial=serial)
        self._step('waiting until it answers', 'the games go on')
        until = time.monotonic() + self.answers_in
        while self.phone.ask('/status', timeout=5).get('version') != VERSION:
            if time.monotonic() > until:
                raise Stop("it doesn't answer yet")
            time.sleep(self.pause)
        self.phone.ask('/control', {'action': 'sync_script'}, timeout=60)

    def _copies(self, serial: str, copies: int, apk: dict | None):
        with self.lock:
            self.job['of'] = 3 if apk else 2
        if apk:
            self._step(f"copying {apk['name']} to the phone ({apk['mb']} mb)")
            there = '/sdcard/Download/delta-from-pc.apk'
            code, out = run_adb(self.phone.adb, 'push', apk['path'], there + '.part', serial=serial, timeout=900)
            if code or run_adb(self.phone.adb, 'shell', f'mv {there}.part {there} && echo moved', serial=serial)[1].strip() != 'moved':
                raise Stop(f"delta didn't get to the phone: {hide(' '.join(out.split()))[-160:]}")
        self._step('asking termux', 'leave the phone alone for a moment, the helper may type there')
        self._work(self.phone.inside(serial), 'copies', f'bss update --copies {int(copies)}', lambda: self._step(f"making {copies} {('copies' if copies > 1 else 'copy')} of roblox with delta in them", 'that takes a minute or two for each' if apk else "if delta isn't among the phone's downloads, its page opens in the phone's browser. download delta there, the rest goes by itself"))

    def _adb(self):
        with self.lock:
            self.job['of'] = 1
        self._step('getting adb from google', 'windows may ask whether that is all right')
        cmd = [*ADB_COMMAND.split(), '-e', '--source', 'winget', '--accept-source-agreements', '--accept-package-agreements', '--disable-interactivity']
        try:
            r = subprocess.run(cmd, capture_output=True, encoding='utf-8', errors='replace', timeout=600, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except FileNotFoundError:
            raise Stop("this windows has no winget. get adb from google's page and unpack it beside the helper") from None
        except subprocess.TimeoutExpired:
            raise Stop('that took too long. is this pc online?') from None
        for row in (r.stdout or '').splitlines():
            self._line(row)
        self.phone.find(now=True)
        if self.phone.state == 'no-adb':
            raise Stop("winget didn't install it, the lines above say why. google's page has it too: unpack it beside the helper")

    def _download(self, file: dict) -> str:
        path = os.path.join(self.folder, file['file'])
        half = path + '.part'

        def right(at: str) -> bool:
            h = hashlib.sha256()
            with open(at, 'rb') as f:
                while (part := f.read(1 << 20)):
                    h.update(part)
            return h.hexdigest() == file['sum']
        if os.path.isfile(path):
            if right(path):
                return path
            os.remove(path)
        os.makedirs(self.folder, exist_ok=True)
        try:
            with self.fetch(file['url'], timeout=60) as r, open(half, 'wb') as f:
                size, got = (file['size'] or int(r.headers.get('Content-Length') or 0), 0)
                while (part := r.read(1 << 18)) and got <= (file['size'] or 400000000.0):
                    f.write(part)
                    got += len(part)
                    if size:
                        with self.lock:
                            self.job['pct'] = min(100, round(100 * got / size))
        except (OSError, http.client.HTTPException) as e:
            raise Stop(f"github didn't send termux ({getattr(e, 'code', None) or type(e).__name__}). is this pc online? press again") from None
        if got < size:
            os.remove(half)
            raise Stop('termux arrived only in part, so it was deleted and nothing was installed. is this pc online? press again')
        if not right(half):
            os.remove(half)
            raise Stop(f"what arrived isn't termux as it was published: its checksum is another one. it was deleted and nothing was installed. press again, or {BY_HAND}")
        os.replace(half, path)
        return path

    def _install(self, serial: str, apk: str, wrong: str="android didn't install termux", says=PHONE_SAYS):
        code, out = run_adb(self.phone.adb, 'install', '-r', '-g', apk, serial=serial, timeout=300)
        if code == 0 and 'Success' in out:
            return
        for word, said in says:
            if word in out:
                raise Stop(said)
        raise Stop(wrong + (f": {hide(' '.join(out.split()))[-160:]}" if out else ''))

    def _send(self, serial: str, base: str):
        path = os.path.join(self.folder, 'phone-part.tar')
        os.makedirs(self.folder, exist_ok=True)
        pack(path)
        run_adb(self.phone.adb, 'shell', f'mkdir -p {base} && chmod 777 {base}', serial=serial)
        code, out = run_adb(self.phone.adb, 'push', path, f'{base}/phone-part.tar', serial=serial, timeout=120)
        if code:
            raise Stop(f"the files didn't get to the phone: {hide(' '.join(out.split()))[-160:]}")
        run_adb(self.phone.adb, 'shell', f'chmod 644 {base}/phone-part.tar', serial=serial)

    def _work(self, inside: Inside, name: str, cmd: str, began):
        last = ''

        def told(row: str):
            nonlocal last
            last = self._line(row) or last
        code, _ = inside.as_termux(cmd, name, began=began, told=told)
        if code:
            raise Stop(last or "it didn't work, the lines above say why")

    def _line(self, row: str) -> str:
        text = re.sub('\\x1b\\[[0-9;?]*[A-Za-z]', '', row.rstrip().rsplit('\r', 1)[-1]).rstrip()
        if not text.strip():
            return ''
        ours = text.startswith('[bss] ')
        text = hide(text.removeprefix('[bss] '))[:300]
        with self.lock:
            self.job['lines'].append({'text': text, 'ours': ours})
            del self.job['lines'][:-200]
            part = re.fullmatch('step (\\d+) of (\\d+): (.+)', text) if ours else None
            if part and 0 < int(part[1]) <= int(part[2]):
                self.job.update(step=part[3], pct=round(100 * (int(part[1]) - 1) / int(part[2])))
        return text if ours else ''

def pack(path: str, root: str=ROOT_DIR):
    with tarfile.open(path, 'w', format=tarfile.USTAR_FORMAT) as tar:

        def add(name: str):
            with open(os.path.join(root, name), 'rb') as f:
                raw = f.read()
            if name.endswith(('.sh', '.py', '.luau', '.json')):
                raw = raw.replace(b'\r\n', b'\n')
            info = tarfile.TarInfo('files/' + name.replace(os.sep, '/'))
            info.size, info.mode, info.mtime = (len(raw), 493 if name.endswith('.sh') else 420, int(time.time()))
            tar.addfile(info, io.BytesIO(raw))
        for part in SENT:
            full = os.path.join(root, part)
            if os.path.isfile(full):
                add(part)
            for base, dirs, names in os.walk(full):
                dirs[:] = sorted((d for d in dirs if d != '__pycache__'))
                for n in sorted(names):
                    if not n.endswith(('.pyc', '.tmp')):
                        add(os.path.relpath(os.path.join(base, n), root))
