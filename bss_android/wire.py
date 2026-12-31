import base64
import hashlib
import os
import select
import socket
import ssl
import struct
import threading
import urllib.parse
MAX_MESSAGE = 1024 * 1024
GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'

class Refused(Exception):

    def __init__(self, status: int):
        super().__init__(f'the site answered {status}')
        self.status = status

class Socket:

    def __init__(self, url: str, headers: dict, timeout: float=20, room: int=0):
        u = urllib.parse.urlsplit(url)
        secure, path = (u.scheme == 'wss', (u.path or '/') + (f'?{u.query}' if u.query else ''))
        raw = socket.create_connection((u.hostname, u.port or (443 if secure else 80)), timeout=timeout)
        if room:
            raw.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, room)
        self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=u.hostname) if secure else raw
        self.lock = threading.Lock()
        self.buf = b''
        key = base64.b64encode(os.urandom(16))
        lines = [f'GET {path} HTTP/1.1', f'Host: {u.netloc}', 'Upgrade: websocket', 'Connection: Upgrade', f'Sec-WebSocket-Key: {key.decode()}', 'Sec-WebSocket-Version: 13', 'User-Agent: bss-android']
        lines += [f'{k}: {v}' for k, v in headers.items()]
        try:
            self.sock.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode())
            while b'\r\n\r\n' not in self.buf:
                self._more()
                if len(self.buf) > 65536:
                    raise ConnectionError('answer too long')
            head, self.buf = self.buf.split(b'\r\n\r\n', 1)
            status = int(head.split(b' ', 2)[1])
            if status != 101:
                raise Refused(status)
            want = base64.b64encode(hashlib.sha1(key + GUID).digest()).lower()
            if want not in head.lower():
                raise ConnectionError('bad handshake')
        except BaseException:
            self.close()
            raise

    def _more(self):
        got = self.sock.recv(65536)
        if not got:
            raise ConnectionError('closed')
        self.buf += got

    def _take(self, n: int) -> bytes:
        while len(self.buf) < n:
            self._more()
        out, self.buf = (self.buf[:n], self.buf[n:])
        return out

    def _frame(self, op: int, data: bytes):
        n = len(data)
        head = bytes([128 | op]) + (bytes([128 | n]) if n < 126 else bytes([128 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([128 | 127]) + struct.pack('>Q', n))
        mask = os.urandom(4)
        pad = (mask * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, 'big') ^ int.from_bytes(pad, 'big')).to_bytes(n, 'big') if n else b''
        with self.lock:
            self.sock.sendall(head + mask + body)

    def send(self, text: str):
        self._frame(1, text.encode('utf-8'))

    def send_bytes(self, data: bytes):
        self._frame(2, data)

    def ready(self, wait: float) -> bool:
        return bool(self.buf or getattr(self.sock, 'pending', int)() or select.select([self.sock], [], [], wait)[0])

    def recv(self, timeout: float) -> str:
        if not self.buf:
            self.sock.settimeout(timeout)
            self._more()
        self.sock.settimeout(20)
        try:
            return self._message()
        except TimeoutError:
            raise ConnectionError('half a message')

    def _message(self) -> str:
        parts = b''
        while True:
            a, b = self._take(2)
            n = b & 127
            if n == 126:
                n = struct.unpack('>H', self._take(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._take(8))[0]
            if n + len(parts) > MAX_MESSAGE:
                raise ConnectionError('message too long')
            data = self._take(n)
            op = a & 15
            if op == 8:
                raise ConnectionError('closed by the site')
            if op == 9:
                self._frame(10, data)
            elif op in (0, 1, 2):
                parts += data
                if a & 128:
                    return parts.decode('utf-8', 'replace')

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
