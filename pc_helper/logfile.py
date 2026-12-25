import io
import os
import sys
import threading
import time
from types import SimpleNamespace
MOST = 512 * 1024

def path(port: int) -> str:
    from pc_helper.phone import run_dir
    return os.path.join(run_dir(), f'helper-{port}.log')
BEGINS = '[bss-android helper] version '

def tail(port: int, lines: int=12) -> list[str]:
    try:
        with open(path(port), encoding='utf-8', errors='replace') as f:
            said = f.read().splitlines()
    except OSError:
        return []
    return said[max([n for n, line in enumerate(said) if BEGINS in line], default=0):][-lines:]

class LogFile(io.TextIOBase):
    encoding, errors = ('utf-8', 'replace')

    def __init__(self, port: int, raw=None):
        from pc_helper import reports
        self.reports, self.path, self.raw = (reports, path(port), raw)
        self.names, self.helper = (reports.this_pc(), None)
        self.lock = threading.RLock()
        self.rest: dict[int, str] = {}

    def writable(self):
        return True

    def write(self, text: str) -> int:
        with self.lock:
            if self.raw:
                try:
                    self.raw.write(text)
                    self.raw.flush()
                except (OSError, ValueError):
                    self.raw = None
            me = threading.get_ident()
            *whole, rest = (self.rest.pop(me, '') + text).split('\n')
            if rest:
                self.rest[me] = rest[-4000:]
            for line in whole:
                self.line(line)
        return len(text)

    def line(self, line: str, ago: float=0):
        if not line.strip():
            return
        try:
            names = self.names
            if self.helper:
                names = self.reports.Reports._names(SimpleNamespace(helper=self.helper, names=names))
            words = ' ' * (len(line) - len(line.lstrip())) + self.reports.clean(line, names)
            with self.lock:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                with open(self.path, 'ab') as f:
                    f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(time.time() - ago))} {words}\n".encode('utf-8', 'replace'))
                    size = f.tell()
                if size > MOST:
                    self._cut()
        except Exception:
            pass

    def _cut(self):
        with open(self.path, 'rb') as f:
            f.seek(-MOST // 2, os.SEEK_END)
            f.readline()
            kept = f.read()
        with open(self.path + '.tmp', 'wb') as f:
            f.write(kept)
        os.replace(self.path + '.tmp', self.path)
current: LogFile | None = None

def begin(port: int):
    global current
    current = LogFile(port, sys.stdout)
    sys.stdout = sys.stderr = current

def hear(who: str, what: str, ago: float=0):
    if current:
        current.line(f'{who}: {what}', ago)
