import ctypes
import http.client
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
SITE = 'https://beeswarm67.sbs'
WAYS = ('pc', 'bluestacks', 'ugphone')
AGAIN = 'log in again'
FILE = 'site-login.bin'
ALONE = 24 * 3600
SKEW = 300
EVERY = 6 * 3600
SOON = (20, 60, 300, 900, 1800)
TWICE = 10
MAX_ANSWER = 64 * 1024
SILENT = "beeswarm67.sbs doesn't answer. is this pc online?"
KEY = re.compile('bsh_[A-Za-z0-9_-]{20,60}')
FOREVER = float('inf')

class Stay(urllib.request.HTTPRedirectHandler):

    def redirect_request(self, *_a, **_k):
        return None

def read_up_to(answer, limit: int, seconds: float) -> bytes:
    out, end = (bytearray(), time.monotonic() + seconds)
    while (part := answer.read1(65536)):
        out += part
        if len(out) > limit:
            raise OSError('the answer is too long')
        if time.monotonic() > end:
            raise TimeoutError('the answer takes too long')
    return bytes(out)

class _Blob(ctypes.Structure):
    _fields_ = [('size', ctypes.c_uint32), ('data', ctypes.POINTER(ctypes.c_char))]

def _windows(name: str, raw: bytes) -> bytes | None:
    if os.name != 'nt' or not raw:
        return None
    try:
        run = getattr(ctypes.WinDLL('crypt32'), name)
        run.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(_Blob)]
        free = ctypes.WinDLL('kernel32').LocalFree
        free.argtypes, free.restype = ([ctypes.c_void_p], ctypes.c_void_p)
        given, ours = (_Blob(len(b), ctypes.cast(ctypes.create_string_buffer(b, len(b)), ctypes.POINTER(ctypes.c_char))) for b in (raw, b'bss helper login'))
        out = _Blob()
        if not run(given, None, ours, None, None, 1, out):
            return None
        try:
            return ctypes.string_at(out.data, out.size)
        finally:
            free(out.data)
    except (OSError, AttributeError):
        return None

def seal(raw: bytes) -> bytes | None:
    return _windows('CryptProtectData', raw)

def unseal(raw: bytes) -> bytes | None:
    return _windows('CryptUnprotectData', raw)

def _number(v) -> float:
    return float(v) if isinstance(v, (int, float)) and (not isinstance(v, bool)) and (0 < v < 100000000000.0) else 0.0

def _word(v, most: int=60) -> str | None:
    return ''.join((c for c in v if c.isprintable())).strip()[:most] or None if isinstance(v, str) else None

class SiteLogin:
    TIMEOUT = 10
    ASK = (3, 60, 5)

    def __init__(self, folder: str, version: str, log=lambda who, what: None, site: str=SITE, opener=None):
        if not re.fullmatch('https://[a-z0-9.-]+(:\\d+)?|http://(127\\.0\\.0\\.1|localhost):\\d+', site):
            raise ValueError('the login needs a site with https')
        self.path, self.version, self.log, self.site = (os.path.join(folder, FILE), version, log, site)
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay)
        self.lock = threading.RLock()
        self.starting = threading.Lock()
        self.closing = threading.Event()
        self.key = self.person = self.way = self.error = None
        self.pair: dict | None = None
        self.silent = False
        self.ok = 0.0
        self.age, self.since = (FOREVER, time.monotonic())
        self.raw = b''
        with self.lock:
            self._read()

    def _now_old(self) -> float:
        return self.age + time.monotonic() - self.since

    def allowed(self) -> bool:
        with self.lock:
            return bool(self.key) and self._now_old() < ALONE

    def state(self) -> dict:
        with self.lock:
            out = {'state': 'out', 'person': None, 'code': None, 'link': None, 'until': None, 'way': self.way, 'error': self.error}
            if self.pair:
                return {**out, 'state': 'waiting', **{k: self.pair[k] for k in ('code', 'link', 'until')}}
            if not self.key:
                return out
            old = self._now_old()
            if old < ALONE and (not self.silent):
                return {**out, 'state': 'in', 'person': self.person}
            return {**out, 'state': 'resting', 'person': self.person, 'until': int(time.time() + ALONE - old) if old < ALONE else None}

    def _open_file(self) -> tuple[bytes, dict]:
        try:
            with open(self.path, 'rb') as f:
                raw = f.read(MAX_ANSWER)
        except OSError:
            return (b'', {})
        try:
            kept = json.loads(unseal(raw) or b'')
        except ValueError:
            kept = {}
        return (raw, kept if isinstance(kept, dict) and isinstance(kept.get('key'), str) and KEY.fullmatch(kept['key']) else {})

    def _read(self):
        raw, kept = self._open_file()
        if not kept or raw == self.raw:
            return
        self.raw, self.key, self.person = (raw, kept['key'], _word(kept.get('person')))
        self.way = kept.get('way') if kept.get('way') in WAYS else None
        now, ok, seen = (time.time(), _number(kept.get('ok')), _number(kept.get('seen')))
        self.ok, self.since = (ok, time.monotonic())
        self.age = max(0.0, now - ok) if ok and seen >= ok and (now >= seen - SKEW) else FOREVER
        self.silent = False

    def _write(self):
        old = self._now_old()
        kept = {'key': self.key, 'person': self.person, 'way': self.way, 'ok': self.ok, 'seen': self.ok + (0 if old == FOREVER else old)}
        raw = seal(json.dumps(kept).encode())
        tmp = f'{self.path}.{os.getpid()}.tmp'
        try:
            if not raw:
                raise OSError("windows doesn't seal it")
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(tmp, 'wb') as f:
                f.write(raw)
            for n in range(10):
                try:
                    os.replace(tmp, self.path)
                    break
                except PermissionError:
                    if n == 9:
                        raise
                    time.sleep(0.05)
            self.raw = raw
        except OSError as e:
            self.log('login', f"it couldn't be saved ({type(e).__name__}), so it only holds until the helper is closed")
            try:
                os.remove(tmp)
            except OSError:
                pass

    def _yes(self, answer: dict):
        self.person, self.way = (_word(answer.get('person')), answer.get('way') if answer.get('way') in WAYS else None)
        self.ok, self.age, self.since, self.silent, self.error = (time.time(), 0.0, time.monotonic(), False, None)
        self._write()

    def _forget(self, why: str | None):
        gone, self.key, self.raw = (self.key, None, b'')
        self.person, self.way, self.age, self.silent, self.error = (None, None, FOREVER, False, why)
        kept = self._open_file()[1]
        if kept and kept['key'] != gone:
            self.error = None
            self._read()
            return
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass
        except OSError as e:
            self.log('login', f"its file couldn't be removed ({type(e).__name__}): {FILE} in the helper's folder")

    def _ask(self, path: str, body: dict | None=None, key: str | None=None) -> tuple[int, dict]:
        headers = {'User-Agent': f'bss-helper/{self.version}', 'Accept': 'application/json', **({'Content-Type': 'application/json'} if body is not None else {}), **({'Authorization': f'Bearer {key}'} if key else {})}
        req = urllib.request.Request(self.site + path, None if body is None else json.dumps(body).encode(), headers, method='GET' if body is None else 'POST')
        try:
            try:
                answer = self.opener.open(req, timeout=self.TIMEOUT)
            except urllib.error.HTTPError as e:
                answer = e
            with answer:
                said = json.loads(read_up_to(answer, MAX_ANSWER, self.TIMEOUT))
                return (answer.status, said) if isinstance(said, dict) else (0, {})
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            return (0, {})

    def _no(self, status: int, said: dict, otherwise: str) -> str:
        return SILENT if not status else status not in (400, 401, 404) and _word(said.get('error'), 200) or otherwise

    def _refused(self, status: int, said: dict) -> bool:
        return status == 401 and said.get('error') == AGAIN

    def _link(self, said: dict) -> dict | None:
        link, code, secret, seconds = (said.get(k) for k in ('link', 'code', 'secret', 'seconds'))
        if not isinstance(link, str) or not re.fullmatch(re.escape(self.site) + '/go#[A-Za-z0-9_.-]{20,2000}', link):
            return None
        if not isinstance(code, str) or not re.fullmatch('[A-Z0-9]{4}', code) or (not isinstance(secret, str)) or (not re.fullmatch('[A-Za-z0-9_.-]{20,500}', secret)):
            return None
        seconds = min(600, max(30, _number(seconds) or 600))
        return {'link': link, 'code': code, 'secret': secret, 'until': int(time.time() + seconds), 'made': time.monotonic(), 'seconds': seconds}

    def start(self) -> dict:
        with self.starting:
            if self.key and (not self.allowed()):
                self.check()
            with self.lock:
                if self.allowed() or (self.pair and time.monotonic() - self.pair['made'] < TWICE):
                    return self.state()
            status, said = self._ask('/api/pair', {'kind': 'helper'})
            pair = self._link(said) if status == 200 else None
            with self.lock:
                self.pair = pair
                self.error = None if pair else 'the site sent something that is no link of its own. nothing was opened' if status == 200 else self._no(status, said, 'the site makes no links right now, try again in a few minutes')
            if pair:
                threading.Thread(target=self._wait, args=(pair,), daemon=True, name='helper login').start()
            else:
                self.log('login', self.error)
        return self.state()

    def cancel(self) -> dict:
        with self.lock:
            self.pair = self.error = None
        return self.state()

    def _over(self, pair: dict, why: str):
        with self.lock:
            if self.pair is pair:
                self.pair, self.error = (None, why)
                self.log('login', why)

    def _wait(self, pair: dict):
        often, first, later = self.ASK
        pause = often
        while not self.closing.wait(pause):
            if self.pair is not pair:
                return
            old = time.monotonic() - pair['made']
            status, said = self._ask('/api/pair/claim', {'secret': pair['secret']})
            if status == 200:
                return self._take(pair, said)
            if status == 410:
                return self._over(pair, 'that link is too old, or it was used already. press log in again')
            if old > pair['seconds'] + often:
                return self._over(pair, 'nobody pressed connect in time. press log in again')
            pause = (often if old < first else later) * (3 if status == 429 else 1)

    def _take(self, pair: dict, said: dict):
        key = said.get('key')
        if said.get('kind') != 'helper' or not isinstance(key, str) or (not KEY.fullmatch(key)):
            return self._over(pair, 'the site answered with something else than a login for the helper. press log in again')
        with self.lock:
            wanted = self.pair is pair and (not self.closing.is_set())
            if wanted:
                self.pair, self.key = (None, key)
                self._yes(said)
                self.log('login', f"logged in on beeswarm67.sbs as {self.person or 'somebody without a name'}")
        if not wanted:
            self._ask('/api/helper/logout', {}, key)

    def _heard(self, key: str, status: int, said: dict) -> bool:
        with self.lock:
            if self.key != key:
                return False
            if self._refused(status, said):
                self._forget("beeswarm67.sbs doesn't know this login any more. log in again")
                self.log('login', self.error or 'another window of the helper logged in anew')
                return False
            return status == 200

    def check(self) -> dict:
        with self.lock:
            self._read()
            key = self.key
        if not key:
            return self.state()
        status, said = self._ask('/api/helper/me?version=' + urllib.parse.quote(self.version, safe=''), key=key)
        good = self._heard(key, status, said) and 'person' in said
        with self.lock:
            if self.key == key and good:
                self._yes(said)
            elif self.key == key:
                if not self.silent:
                    self.log('login', f"beeswarm67.sbs gives no answer ({status or 'nothing came back'}). the helper goes on for a day after its last one")
                self.silent, self.error = (True, SILENT if not status else 'beeswarm67.sbs has a problem right now. this goes on by itself')
                self._write()
        return self.state()

    def follow(self):
        failed = 0
        while not self.closing.is_set():
            failed = failed + 1 if self.check()['state'] == 'resting' else 0
            due = time.monotonic() + (SOON[min(failed, len(SOON)) - 1] if failed else EVERY)
            while (left := (due - time.monotonic())) > 0:
                if self.closing.wait(min(left, 30)):
                    return

    def logout(self) -> dict:
        with self.lock:
            self._read()
            key, self.pair = (self.key, None)
            if key:
                self._forget(None)
        if key:
            status, said = self._ask('/api/helper/logout', {}, key)
            self.log('login', 'logged out')
            if status != 200 and (not self._refused(status, said)):
                with self.lock:
                    self.error = "logged out on this pc, but the site didn't hear it. take this helper back in your settings on beeswarm67.sbs"
        return self.state()

    def say_way(self, way: str, change: bool=False) -> dict:
        with self.lock:
            key = self.key
        if not key or way not in WAYS[1:]:
            return {**self.state(), 'ok': False}
        status, said = self._ask('/api/helper/way', {'way': way, 'change': change is True}, key)
        good = self._heard(key, status, said)
        with self.lock:
            stands = way if good else said.get('way') if status == 409 else None
            if self.key == key and stands in WAYS and (stands != self.way):
                self.way = stands
                self._write()
        return {**self.state(), 'ok': good}

    def close(self):
        self.closing.set()
