import base64
import json
import re
import shlex
import threading
import time
from .common import DELTA_WORKSPACE, run_root
KNOWN = ('presence.json', 'agent-state.json', 'control/state.json', 'consent-open.json', 'consent.json', 'login.json', 'login-open.json', 'last-disconnect.json')
SIEVE = 'tr \'\\r\\n\' \'  \' < %s | sed -E \'s/"(secret|key)"[[:space:]]*:[[:space:]]*"([^"\\\\]|\\\\.)*\\\\?("|$)/"\\1":"hidden"/g\''
TIMES = ('utc', 'at', 'made', 'ends', 'ok', 'decidedAt')
_lock = threading.Lock()
_folders: dict[str, tuple[float, dict[str, str]]] = {}
_apps: list = [-99.0, None]
_clock: list = [-99.0, 0.0]

def _posix(path: str) -> str:
    return path.replace('\\', '/')

def _sh(cmd: str, timeout: int=15) -> str:
    try:
        return run_root(cmd, timeout=timeout).stdout or ''
    except (OSError, TimeoutError):
        return ''

def _folder(folder: str, fresh: bool) -> dict[str, str]:
    with _lock:
        at, kept = _folders.get(folder, (-99.0, {}))
        if not fresh and time.monotonic() - at < 0.8:
            return kept
    out = _sh(f"""cd {shlex.quote(folder)} 2>/dev/null && for f in {' '.join(KNOWN)}; do [ -f $f ] && echo && echo "@@ $f" && {SIEVE % '$f'}; done; echo""")
    kept = {m[1]: m[2] for m in re.finditer('^@@ (\\S+)\\r?\\n(.*)$', out, re.M)}
    with _lock:
        if len(_folders) > 30:
            _folders.clear()
        _folders[folder] = (time.monotonic(), kept)
    return kept

def read(path: str, fresh: bool=False) -> str:
    path = _posix(path)
    for name in KNOWN:
        if path.startswith(DELTA_WORKSPACE + '/') and path.endswith('/' + name):
            return _folder(path[:-len(name) - 1], fresh).get(name, '')
    return _sh(f'[ -f {shlex.quote(path)} ] && {SIEVE % shlex.quote(path)}')

def proc(name: str) -> str:
    return _sh(f'cat /proc/{name}')

def read_json(path: str) -> dict | list | None:
    for fresh in (False, True):
        text = read(path, fresh)
        if not text.strip():
            return None
        try:
            got = json.loads(text)
        except ValueError:
            time.sleep(0.1)
            continue
        off = behind()
        if off and isinstance(got, dict):
            got.update({k: got[k] - off for k in TIMES if isinstance(got.get(k), (int, float)) and (not isinstance(got[k], bool))})
        return got
    return None

def write(path: str, text: str) -> bool:
    path = _posix(path)
    b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
    folder, new, old = (shlex.quote(p) for p in (path.rsplit('/', 1)[0], path + '.tmp', path))
    return run_root(f'mkdir -p {folder} && echo {b64} | base64 -d > {new} && mv -f {new} {old}').returncode == 0

def names(folder: str) -> list[str]:
    return _sh(f'ls -1 {shlex.quote(_posix(folder))} 2>/dev/null').split('\n')

def has_app(pkg: str | None) -> bool | None:
    if time.monotonic() - _apps[0] > 15:
        out = _sh('pm list packages com.roblox; echo end')
        _apps[:] = (time.monotonic(), {row.strip()[8:] for row in out.splitlines() if row.startswith('package:')} if 'end' in out.split() else None)
    return None if _apps[1] is None else pkg in _apps[1]

def behind() -> float:
    if time.monotonic() - _clock[0] > 60:
        before = time.time()
        out = _sh('date +%s').strip()
        if out.isdigit():
            off = int(out) + 0.5 - (before + time.time()) / 2
            _clock[1] = off if abs(off) > 3 else 0.0
        _clock[0] = time.monotonic()
    return _clock[1]

def now() -> float:
    return time.time() + behind()

def free_gb(path: str) -> float | None:
    m = re.search('\\s(\\d+)\\s+\\d+%', _sh(f'df -k {shlex.quote(_posix(path))}'))
    return int(m[1]) / 1024 ** 2 if m else None

def size_mb(folder: str, *subs: str) -> float:
    m = re.findall('^(\\d+)\\s+total', _sh('du -ck ' + ' '.join((f'{shlex.quote(_posix(folder))}/{s}/*.jsonl' for s in subs)) + ' 2>/dev/null', 30), re.M)
    return int(m[-1]) / 1024 if m else 0.0
