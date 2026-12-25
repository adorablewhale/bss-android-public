import base64
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import time
import urllib.request
from bss_android.cookie_login import validate_cookie
from pc_helper import priority
LOGIN_PAGE = 'https://www.roblox.com/login'
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])

def _json(port: int, what: str, timeout: float=1.5):
    with _direct.open(f'http://127.0.0.1:{port}/json/{what}', timeout=timeout) as r:
        return json.loads(r.read().decode('utf-8'))

def wait_cdp(port: int, timeout: float=20.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            ws = _json(port, 'version').get('webSocketDebuggerUrl')
            if ws:
                return ws
        except (OSError, ValueError):
            pass
        time.sleep(0.15)
    raise RuntimeError("the browser window didn't start")

class Cdp:

    def __init__(self, url: str, timeout: float=8.0):
        host, port, path = re.fullmatch('ws://([^/:]+):(\\d+)(/.*)', url).groups()
        self.s = socket.create_connection((host, int(port)), timeout=timeout)
        self.buf, self.n = (b'', 0)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f'GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n'.encode())
        while b'\r\n\r\n' not in self.buf:
            self._more()
        head, self.buf = self.buf.split(b'\r\n\r\n', 1)
        if b' 101 ' not in head.split(b'\r\n', 1)[0]:
            raise ConnectionError('the browser refused the connection')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.s.close()

    def _more(self):
        got = self.s.recv(65536)
        if not got:
            raise ConnectionError('the browser closed the connection')
        self.buf += got

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            self._more()
        out, self.buf = (self.buf[:n], self.buf[n:])
        return out

    def _send(self, op: int, body: bytes):
        n, mask = (len(body), os.urandom(4))
        size = bytes([128 | n]) if n < 126 else b'\xfe' + struct.pack('>H', n) if n < 65536 else b'\xff' + struct.pack('>Q', n)
        self.s.sendall(bytes([128 | op]) + size + mask + bytes((b ^ mask[i & 3] for i, b in enumerate(body))))

    def _message(self) -> dict:
        body = b''
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack('>H', self._take(2))[0] if n == 126 else struct.unpack('>Q', self._take(8))[0] if n == 127 else n
            part, op = (self._take(n), a & 15)
            if op == 9:
                self._send(10, part)
            elif op == 8:
                raise ConnectionError('the browser closed the connection')
            elif op in (0, 1, 2):
                body += part
                if a & 128:
                    return json.loads(body.decode('utf-8'))

    def call(self, method: str, params: dict | None=None) -> dict:
        self.n += 1
        self._send(1, json.dumps({'id': self.n, 'method': method, 'params': params or {}}).encode())
        while True:
            msg = self._message()
            if msg.get('id') == self.n:
                return msg.get('result') or {}

def roblox_cookie(ws_url: str) -> str | None:
    with Cdp(ws_url) as c:
        for cookie in c.call('Storage.getCookies').get('cookies') or []:
            domain = (cookie.get('domain') or '').lstrip('.')
            if cookie.get('name') == '.ROBLOSECURITY' and (domain == 'roblox.com' or domain.endswith('.roblox.com')):
                return cookie.get('value') or None
    return None

def close_browser(ws_url: str | None, proc):
    if ws_url:
        try:
            with Cdp(ws_url, timeout=3) as c:
                c._send(1, b'{"id":1,"method":"Browser.close"}')
                proc.wait(timeout=6)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            proc.kill()

def tidy_cookie(text: str) -> tuple[str, str | None]:
    s = re.sub('\\s+', '', str(text or '')).strip('"\'`,;')
    s = re.sub('^(?:cookie:)?\\.?roblosecurity[=:]', '', s, flags=re.IGNORECASE).strip('"\'`,;').split(';', 1)[0]
    if not s:
        return ('', 'paste the cookie first')
    if len(s) < 100 or not re.fullmatch('[\\x21-\\x7e]+', s):
        return ('', "that isn't the whole cookie. it is one long line that starts with _|WARNING:-DO-NOT-SHARE-THIS")
    return (s, None)

def sign_in(profile_dir: str, browser: dict, timeout: float=280, fresh: bool=False, page: str=LOGIN_PAGE, extra: tuple=(), check=validate_cookie, pause: float=1.5) -> dict:
    name = browser.get('name') or 'the browser'
    if not browser.get('exe'):
        return {'ok': False, 'error': browser.get('why') or 'there is no browser for the sign-in window, paste the cookie instead'}
    if fresh:
        shutil.rmtree(profile_dir, ignore_errors=True)
    os.makedirs(profile_dir, exist_ok=True)
    port, ws_url = (free_port(), None)
    try:
        proc = subprocess.Popen([browser['exe'], f'--user-data-dir={profile_dir}', f'--remote-debugging-port={port}', '--no-first-run', '--no-default-browser-check', '--disable-features=Translate,MediaRouter', *extra, page], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=priority.AS_USUAL)
    except OSError:
        return {'ok': False, 'error': f"windows couldn't start {name}. paste the cookie instead"}
    try:
        try:
            ws_url = wait_cdp(port)
        except RuntimeError:
            return {'ok': False, 'error': f'{name} opened no window the helper can read. close every {name} window it opened and try again, or paste the cookie'}
        deadline, silent = (time.time() + timeout, 0)
        tried, tried_at, why = (None, 0.0, None)
        while time.time() < deadline:
            try:
                silent = 0 if any((t.get('type') == 'page' for t in _json(port, 'list'))) else silent + 1
                cookie = roblox_cookie(ws_url) if not silent else None
            except (OSError, ValueError):
                cookie, silent = (None, silent + 1)
            if silent >= 3:
                return {'ok': False, 'error': f'the {name} window was closed before you were signed in'}
            if cookie and (cookie != tried or time.time() - tried_at > 15):
                tried, tried_at = (cookie, time.time())
                who = check(cookie)
                if who.get('ok'):
                    return {'ok': True, 'cookie': cookie, 'userId': who.get('userId'), 'name': who.get('name')}
                why = None if who.get('status') in (401, 403) else "roblox didn't answer when the helper asked whose login it is"
            time.sleep(pause)
        return {'ok': False, 'error': why or 'nobody signed in within five minutes, the window is closed again'}
    finally:
        close_browser(ws_url, proc)
