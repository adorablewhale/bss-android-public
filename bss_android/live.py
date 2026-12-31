import collections
import gzip
import itertools
import json
import os
import queue
import re
import secrets
import struct
import subprocess
import threading
import time
import zlib
from .common import VERSION
from .windows import parse_tasks
from .wire import Refused, Socket
PATH = '/api/live/link'
V = 1
H264, STILL = (1, 2)
HEAD = struct.Struct('>BBBBI')
PICTURE = struct.Struct('>IH')
SHORT, RATE, FLOOR = (540, 500000, 125000)
STREAMS = 16

def in_order(sps: bytes) -> bytes:
    start = sps.index(b'\x01') + 2
    bits = ''.join((format(x, '08b') for x in sps[start:].replace(b'\x00\x00\x03', b'\x00\x00')))
    at = 0

    def u(n: int=1) -> int:
        nonlocal at
        at += n
        return int(bits[at - n:at], 2)

    def ue() -> int:
        nonlocal at
        one = bits.index('1', at)
        zeros, at = (one - at, one)
        return u(zeros + 1) - 1

    def as_ue(v: int) -> str:
        b = format(v + 1, 'b')
        return '0' * (len(b) - 1) + b
    try:
        profile = u(8)
        (u(16), ue())
        if profile not in (66, 77, 88):
            if ue() == 3:
                u()
            (ue(), ue(), u())
            if u():
                return sps
        ue()
        kind = ue()
        if kind == 0:
            ue()
        elif kind == 1:
            (u(), ue(), ue(), [ue() for _ in range(ue())])
        refs = ue()
        (u(), ue(), ue())
        if not u():
            u()
        u()
        if u():
            (ue(), ue(), ue(), ue())
        head = bits[:at] + '1' + '0' * 8
        if u():
            if u() and u(8) == 255:
                u(32)
            if u():
                u()
            if u():
                u(4)
                if u():
                    u(24)
            if u():
                (ue(), ue())
            if u():
                u(65)
            rates = 0
            for _ in range(2):
                if u():
                    rates = 1
                    n = ue() + 1
                    (u(8), [(ue(), ue(), u()) for _ in range(n)], u(20))
            u(rates + 1)
            head = bits[:at]
            if u():
                (u(), ue(), ue(), ue(), ue())
                if ue() == 0:
                    return sps
    except ValueError:
        return sps
    out = head + '11' + ''.join(map(as_ue, (0, 0, 11, 11, 0, max(1, refs)))) + '1'
    out += '0' * (-len(out) % 8)
    raw = int(out, 2).to_bytes(len(out) // 8, 'big')
    return sps[:start] + re.sub(b'\\0\\0(?=[\\0-\\3])', b'\x00\x00\x03', raw)

class Splitter:
    MOST = 4 * 1024 * 1024

    def __init__(self):
        self.sps = self.pps = b''
        self.codec = ''
        self.holes = 0
        self._new(b'')
        self.wait = True

    def _new(self, rest: bytes):
        self.buf, self.at, self.nals, self.seen = (rest, 0, [], False)

    def feed(self, data: bytes) -> list[tuple[bool, bytes]]:
        self.buf += data
        out = []
        if not self.nals and len(self.buf) >= 4 and (not self.buf.startswith((b'\x00\x00\x01', b'\x00\x00\x00\x01'))):
            self._hole()
        while True:
            p = self.buf.find(b'\x00\x00\x01', self.at)
            if p < 0 or p + 4 >= len(self.buf):
                self.at = max(self.at, len(self.buf) - 2) if p < 0 else p
                break
            kind = self.buf[p + 3] & 31
            begin = p - 1 if p and (not self.buf[p - 1]) else p
            picture = kind in (1, 5)
            if self.seen and (kind in (6, 7, 8, 9) or (picture and self.buf[p + 4] & 128)):
                rest = self.buf[begin:]
                self.buf = self.buf[:begin]
                out += self._whole()
                self._new(rest)
                continue
            self.nals.append((begin, kind))
            self.seen |= picture
            self.at = p + 3
        if len(self.buf) > self.MOST:
            self._new(b'')
            self._hole()
        return out

    def flush(self) -> list[tuple[bool, bytes]]:
        if not self.seen:
            return []
        out = self._whole()
        self._new(b'')
        return out

    def _hole(self):
        self.holes += 1
        self.wait = True
        p = self.buf.find(b'\x00\x00\x01')
        self.buf = self.buf[max(0, p - (p > 0 and (not self.buf[p - 1]))):] if p >= 0 else self.buf[-3:]

    def _whole(self) -> list[tuple[bool, bytes]]:
        ends = [n[0] for n in self.nals[1:]] + [len(self.buf)]
        for (begin, kind), end in zip(self.nals, ends):
            if kind == 7:
                self.sps = in_order(self.buf[begin:end])
                at = self.sps.index(b'\x01') + 2
                self.codec = 'avc1.' + self.sps[at:at + 3].hex()
            elif kind == 8:
                self.pps = self.buf[begin:end]
        kinds = {k for _, k in self.nals}
        key = 5 in kinds
        if self.wait and (not (key and self.sps and self.pps)):
            return []
        self.wait = False
        if not key:
            return [(False, self.buf)]
        return [(True, self.sps + self.pps + self.buf[next((b for b, k in self.nals if k not in (7, 8, 9))):])]

def _steps(n: int, times: int) -> bytes:
    return bytes((i * n // 256 * times for i in range(256)))
RED, GREEN, BLUE = (_steps(6, 42), _steps(7, 6), _steps(6, 1))
PALETTE = bytes((v for r in range(6) for g in range(7) for b in range(6) for v in (r * 51, g * 255 // 6, b * 51)))

def small(raw: bytes, short: int=320) -> tuple[bytes, int, int]:
    w, h = struct.unpack('<2I', raw[:8])
    if not (0 < w < 10000 and 0 < h < 10000 and (len(raw) >= w * h * 4 + 8)):
        raise ValueError('no picture')
    step = max(1, round(min(w, h) / short))
    px = memoryview(raw)[len(raw) - w * h * 4:].cast('I')
    rows = [px[y * w:(y + 1) * w:step].tobytes() for y in range(0, h, step)]
    wide, high = (len(rows[0]) // 4, len(rows))
    rgba = b''.join(rows)
    dots = sum((int.from_bytes(rgba[i::4].translate(t), 'big') for i, t in enumerate((RED, GREEN, BLUE)))).to_bytes(wide * high, 'big')
    lines = b''.join((b'\x00' + dots[y * wide:(y + 1) * wide] for y in range(high)))

    def part(name: bytes, data: bytes) -> bytes:
        return struct.pack('>I', len(data)) + name + data + struct.pack('>I', zlib.crc32(name + data))
    head = part(b'IHDR', struct.pack('>2I5B', wide, high, 8, 3, 0, 0, 0))
    return (b'\x89PNG\r\n\x1a\n' + head + part(b'PLTE', PALETTE) + part(b'IDAT', zlib.compress(lines, 6)) + part(b'IEND', b''), wide, high)

class Way:

    def __init__(self, command):
        self.command = command

    def open(self, cmd: str) -> subprocess.Popen:
        args, env = self.command(cmd)
        return subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))

    def read(self, cmd: str, timeout: float=10) -> bytes:
        args, env = self.command(cmd)
        try:
            return subprocess.run(args, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL, env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
        except (OSError, subprocess.TimeoutExpired):
            return b''

def over_adb(adb: str, serial: str) -> Way:
    return Way(lambda cmd: ([adb, '-s', serial, 'exec-out', cmd], None))

class Source:

    def __init__(self, name: str, way: Way, accounts: dict[str, int], whole: bool=False, under=tuple):
        self.under = under
        self.name, self.way, self.accounts, self.whole = (name, way, {p: str(a) for p, a in accounts.items() if a}, whole)

    def look(self) -> tuple[tuple[int, int], list[dict]] | None:
        said = self.way.read("dumpsys window displays | grep -m1 -o 'cur=[0-9]*x[0-9]*'" + ('' if self.whole else '; am stack list')).decode('utf-8', 'replace')
        m = re.search('cur=(\\d+)x(\\d+)', said)
        if not m or not int(m[1]) or (not int(m[2])):
            return None
        size = (int(m[1]), int(m[2]))
        if self.whole:
            rows = [{'account': a, 'x': 0, 'y': 0, 'w': 1, 'h': 1} for a in list(self.accounts.values())[:1]]
        else:
            rows = windows(said, size, self.accounts)
        behind = {self.accounts.get(p) for p in self.under()}
        return (size, [{**w, 'under': True} if w['account'] in behind else w for w in rows])

def windows(stack_list: str, size: tuple[int, int], accounts: dict[str, str]) -> list[dict]:
    out, above = ([], [])
    for pkg, task in parse_tasks(stack_list).items():
        left, top, right, bottom = task['bounds']
        left, top, right, bottom = (max(0, left), max(0, top), min(size[0], right), min(size[1], bottom))
        if not task['visible'] or right <= left or bottom <= top:
            continue
        area = (right - left) * (bottom - top)
        hidden = any((max(0, min(right, r) - max(left, x)) * max(0, min(bottom, b) - max(top, y)) > area / 2 for x, y, r, b in above))
        above.append((left, top, right, bottom))
        if pkg in accounts and (not hidden):
            out.append({'account': accounts[pkg], 'x': round(left / size[0], 4), 'y': round(top / size[1], 4), 'w': round((right - left) / size[0], 4), 'h': round((bottom - top) / size[1], 4)})
    return sorted(out, key=lambda w: (w['y'], w['x']))

def fit(size: tuple[int, int], short: int=SHORT) -> tuple[int, int]:
    k = min(1.0, short / min(size))
    return tuple((max(2, round(n * k / 2) * 2) for n in size))

class Recorder:

    def __init__(self, way: Way, size: tuple[int, int], rate: int, limit: int, put):
        self.way, self.want, self.limit, self.put = (way, (size, rate), limit, put)
        self.split = Splitter()
        self.began = self.heard = time.monotonic()
        self.got = self.ended = False
        self.args = f'screenrecord --output-format=h264 --size {size[0]}x{size[1]} --bit-rate {rate} --time-limit {limit} -'
        self.proc = way.open(f'exec {self.args} 2>/dev/null')
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            while (data := os.read(self.proc.stdout.fileno(), 65536)):
                self.put(self, time.monotonic(), data)
        except (OSError, ValueError):
            pass
        self.proc.stdout.close()
        self.put(self, time.monotonic(), b'')

    def stop(self):
        if not self.ended:
            self.way.read(f"pkill -INT -f '[s]{self.args[1:]}'", 5)
        self.proc.kill()
        self.proc.wait(5)

class Capture:
    LIMIT, AHEAD = (170, 6)
    SILENT = 5.0
    LOOK, QUIET, BATCH, EVERY = (3.0, 0.12, 0.1, 3.0)
    THIN, FULL = (0.8, 256 * 1024)
    PATIENCE = 120.0

    def __init__(self, n: int, source: Source, put, rate: int=RATE, still: bool=False):
        self.n, self.source, self.put, self.base, self.rate = (n, source, put, rate, rate)
        self.queue: queue.Queue = queue.Queue()
        self.ending, self.lock = (threading.Event(), threading.Lock())
        self.limits = itertools.cycle(range(self.LIMIT, self.LIMIT + 8))
        self.now: Recorder | None = None
        self.next: Recorder | None = None
        self.seen: tuple | None = None
        self.told = ''
        self.batch: list = []
        self.batch_at = self.key_at = 0.0
        self.batch_key = self.fresh = self.skip = self.hush = self.again = self.single = False
        self.stills = self.only_stills = still
        self.calm, self.patience = (time.monotonic(), self.PATIENCE)
        self.failed = self.shown = 0
        self.pictures = self.bytes = 0
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.ending.set()

    def another(self):
        if time.monotonic() - self.key_at > 2:
            self.again = True

    def slower(self):
        with self.lock:
            self.rate, self.hush, self.again, self.calm = (max(FLOOR, self.rate // 2), True, True, time.monotonic())

    def _run(self):
        try:
            while not self.ending.is_set() and (not self.seen):
                self.seen = self.source.look()
                if not self.seen:
                    self.put(self.n, None, {'kind': 'state', 'stream': self.n, 'state': 'away'})
                    self.ending.wait(self.LOOK)
            threading.Thread(target=self._looks, daemon=True).start()
            if not self.ending.is_set() and (not self.stills):
                self.now = self._record()
            while not self.ending.is_set():
                self._still() if self.stills else self._step()
        finally:
            self.ending.set()
            for rec in (self.now, self.next):
                if rec:
                    self._let_go(rec)

    def _looks(self):
        while not self.ending.wait(self.LOOK):
            self.seen = self.source.look() or self.seen

    def _record(self) -> Recorder | None:
        try:
            return Recorder(self.source.way, fit(self.seen[0]), self.rate, next(self.limits), lambda *a: self.queue.put(a))
        except OSError:
            return None

    @staticmethod
    def _let_go(rec: Recorder):

        def end():
            try:
                rec.stop()
            except (OSError, subprocess.TimeoutExpired):
                pass
        threading.Thread(target=end).start()

    def _step(self):
        try:
            rec, at, data = self.queue.get(timeout=0.05)
        except queue.Empty:
            rec = None
        if rec:
            if data:
                rec.heard, rec.got = (at, True)
                self._take(rec, at, rec.split.feed(data))
            else:
                self._take(rec, at, rec.split.flush())
                rec.ended = True
        now = time.monotonic()
        if self.queue.empty():
            for r in (self.now, self.next):
                if r and now - r.heard > self.QUIET:
                    self._take(r, r.heard, r.split.flush())
        if self.batch and now - self.batch_at >= self.BATCH:
            self._send()
        self._care(now)

    def _take(self, rec: Recorder, at: float, pictures: list[tuple[bool, bytes]]):
        for key, data in pictures:
            if rec is self.next and key:
                old, self.now, self.next = (self.now, rec, None)
                if self.hush:
                    self.batch = []
                self.fresh, self.hush = (True, False)
                if old:
                    self._let_go(old)
            if rec is not self.now or self.hush:
                continue
            if key:
                self.skip = not self.fresh and at - rec.began < 4 and (at - self.key_at < self.THIN)
                if not self.skip:
                    self.fresh, self.key_at, self.failed = (False, at, 0)
            if self.skip or not self.key_at:
                continue
            if key or sum((len(p) for _, _, p in self.batch)) > self.FULL:
                self._send()
            if not self.batch:
                self.batch_at, self.batch_key = (at, key)
            self.batch.append((key, at, data))
            self.pictures += 1

    def _send(self):
        batch, self.batch = ([] if self.hush else self.batch, [])
        self._meta()
        if batch:
            body = b''.join((PICTURE.pack(len(p) | key << 31, min(65535, max(0, int((at - self.batch_at) * 1000)))) + p for key, at, p in batch))
            self._out(H264, self.batch_key, self.batch_at, body)

    def _out(self, kind: int, key: bool, at: float, body: bytes):
        self.bytes += len(body)
        self.put(self.n, key, HEAD.pack(V << 4 | kind, int(key), self.n, 0, int(at * 1000) & 4294967295) + body)

    def _meta(self):
        codec = self.now.split.codec if self.now and (not self.stills) else ''
        meta = {'kind': 'meta', 'v': V, 'stream': self.n, 'codec': codec, 'size': fit(self.seen[0]), 'still': self.stills, 'windows': self.seen[1]}
        said = json.dumps(meta)
        if said != self.told and (codec or self.stills):
            self.told = said
            self.put(self.n, None, meta)

    def _care(self, now: float):
        rec, nxt = (self.now, self.next)
        if nxt and (nxt.ended or (not nxt.got and now - nxt.began > self.SILENT)):
            self._let_go(nxt)
            self.next = nxt = None
            self.single = True
            self.skip = self.skip or self.hush
            self.hush = False
        if nxt:
            return
        if not rec or rec.ended or (not rec.got and now - rec.began > self.SILENT):
            if rec:
                self._let_go(rec)
            self.failed += not (rec and rec.got)
            if self.failed > (1 if self.pictures else 0):
                self.now, self.stills = (None, True)
            else:
                self._anew()
            return
        if self.rate < self.base and now - self.calm > self.patience:
            with self.lock:
                self.rate, self.calm, self.patience = (min(self.base, self.rate * 2), now, self.patience * 2)
        if now - rec.began > 1 and (self.again or now - rec.began > rec.limit - self.AHEAD or rec.want != (fit(self.seen[0]), self.rate)):
            self.again = False
            if self.single:
                try:
                    rec.stop()
                except (OSError, subprocess.TimeoutExpired):
                    pass
                self._anew()
            else:
                self.next = self._record()
        elif not self.batch:
            self._meta()

    def _anew(self):
        self.batch, self.fresh, self.hush, self.again = ([], True, False, False)
        self.now = self._record()

    def _still(self):
        began = time.monotonic()
        way = self.source.way
        raw = way.read('screencap | gzip -1 2>/dev/null', 15)
        try:
            raw = gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else way.read('screencap', 15)
            png, _, _ = small(raw)
        except (ValueError, OSError, EOFError, struct.error):
            png = b''
        now = zlib.crc32(png)
        if png:
            self._meta()
            if now != self.shown or self.again:
                self.shown, self.again = (now, False)
                self._out(STILL, True, began, png)
        else:
            self.put(self.n, None, {'kind': 'state', 'stream': self.n, 'state': 'away'})
        self.ending.wait(max(0.5, self.EVERY - (time.monotonic() - began)))
        if not png and (not self.only_stills):
            self.stills, self.failed = (False, 0)
            self._anew()

class Line:
    PING, MISSED = (45.0, 3)
    IDLE = 2.0
    LATE = 1.0
    MOST = 16 * 60
    ROOM = 32 * 1024
    capture = Capture

    def __init__(self, url: str, auth, sources, tell=lambda what: None):
        self.url, self.auth, self.sources, self.tell = (url, auth, sources, tell)
        self.state = 'off'
        self.closing, self.wake = (threading.Event(), threading.Event())
        self.some = threading.Condition()
        self.out: collections.deque = collections.deque()
        self.captures: dict[int, Capture] = {}
        self.names: list[str] = []
        self.until = 0.0
        self.watched = False
        self.holes: set[int] = set()

    def info(self) -> dict:
        return {'state': self.state, 'watched': bool(self.captures)}

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()

    def close(self):
        self.closing.set()
        self.wake.set()
        self._stop()

    def nudge(self):
        self.wake.set()

    def run(self):
        wait = 5
        while not self.closing.is_set():
            self.wake.clear()
            key, began = (self.auth(), time.monotonic())
            if not key:
                self.state = 'off'
                self.wake.wait(15)
                continue
            try:
                self._session(key)
            except Refused as e:
                self.state = f'the site answered {e.status}'
                wait = 3600 if e.status in (404, 501) else min(900, wait * 2)
            except Exception as e:
                self.state = f'offline ({type(e).__name__})'
                wait = 5 if time.monotonic() - began > 120 else min(300, wait * 2)
            finally:
                self._stop()
            self.wake.wait(wait + secrets.randbelow(4))

    def _session(self, key: str):
        ws = Socket(f'{self.url}?v={V}&version={VERSION}', {'Authorization': f'Bearer {key}'}, room=self.ROOM)
        try:
            self.state = 'connected'
            heard = asked = time.monotonic()
            while not self.closing.is_set() and self.auth() == key:
                if self.captures:
                    self._next(ws)
                    wait = 0.0
                else:
                    wait = min(self.PING, self.IDLE)
                while ws.ready(wait):
                    self._order(ws, ws.recv(20))
                    heard, wait = (time.monotonic(), 0.0)
                now = time.monotonic()
                if now - heard > self.PING * self.MISSED:
                    raise ConnectionError('no answer')
                if now - max(heard, asked) >= self.PING - 1:
                    asked = now
                    ws.send('ping')
                if self.captures and now > self.until:
                    self._stop()
        finally:
            ws.close()

    def _next(self, ws: Socket):
        with self.some:
            if not self.out:
                self.some.wait(0.05)
            if not self.out:
                return
            at, message = self.out.popleft()
            if isinstance(message, bytes) and time.monotonic() - at > self.LATE:
                self.out = collections.deque((m for m in self.out if not isinstance(m[1], bytes)))
                for n, c in self.captures.items():
                    self.holes.add(n)
                    c.slower()
                return
        ws.send_bytes(message) if isinstance(message, bytes) else ws.send(json.dumps(message))

    def put(self, n: int, key: bool | None, message):
        with self.some:
            if key:
                self.holes.discard(n)
            elif key is False and n in self.holes:
                return
            self.out.append((time.monotonic(), message))
            self.some.notify()

    def _order(self, ws: Socket, text: str):
        if text == 'pong':
            return
        try:
            said = json.loads(text)
            op = said.get('op')
        except (ValueError, AttributeError):
            return
        if op == 'start':
            self._start(ws, said.get('accounts'), said.get('still') is True)
        elif op == 'stop':
            self._stop()
        elif op in ('key', 'slower'):
            for n, c in list(self.captures.items()):
                if said.get('stream') in (None, n):
                    c.another() if op == 'key' else c.slower()
        else:
            ws.send(json.dumps({'kind': 'no', 'op': str(op)[:20]}))

    def _start(self, ws: Socket, accounts, still: bool=False):
        wanted = {str(a) for a in accounts} if isinstance(accounts, list) else set()
        there = self.sources()
        mine = [s for s in there if not wanted or wanted & set(s.accounts.values())][:STREAMS]
        ws.send(json.dumps({'kind': 'here', 'v': V, 'accounts': sorted({a for s in there for a in s.accounts.values()}), 'state': 'ok' if there else 'away'}))
        self.until = time.monotonic() + self.MOST
        for s in mine:
            if s.name not in self.names:
                self.names.append(s.name)
        now = {self.names.index(s.name) % STREAMS: s for s in mine}
        for n in [n for n, c in self.captures.items() if n not in now or c.only_stills != still or c.ending.is_set()]:
            self.captures.pop(n).stop()
        rate = max(FLOOR, RATE // max(1, len(now)))
        for n, s in now.items():
            if n in self.captures:
                self.captures[n].base = rate
                self.captures[n].told = ''
            else:
                self.captures[n] = self.capture(n, s, self.put, rate, still)
                self.captures[n].start()
        if now and (not self.watched):
            self.watched = True
            self.tell('somebody looks at the live picture on the website')

    def _stop(self):
        was, self.captures = (self.captures, {})
        for c in was.values():
            c.stop()
        with self.some:
            self.out.clear()
        if was:
            self.watched = False
            self.tell('nobody looks at the live picture any more')
