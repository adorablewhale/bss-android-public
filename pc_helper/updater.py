import contextlib
import ctypes
import errno
import hashlib
import http.client
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from bss_android.common import PUBLIC_BUILD
from pc_helper.login import read_up_to
REPO = 'https://github.com/adorablewhale/bss-android-public'
FEED = 'https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/latest.json'
ZIP = REPO + '/releases/download/v{}/bss-helper.zip'
RESTART = 75
EVERY = 6 * 3600
SOON = 1800
VERSION = re.compile('(\\d{1,4})\\.(\\d{1,4})\\.(\\d{1,4})(?:-beta\\.(\\d{1,4}))?')
MAX_ZIP, MAX_OUT, MAX_FILES = (20 * 2 ** 20, 80 * 2 ** 20, 1000)
NAME = re.compile('[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*')
RESERVED = re.compile('(?:con|prn|aux|nul|com\\d|lpt\\d)(?:\\..*)?', re.I)
BOX, SUMS = ('.update', 'SHA256SUMS')
NOT_OURS = (BOX, '.git', '.bss-android', 'accounts.json', 'platform-tools')
NEEDED = ('VERSION', 'run_pc_helper.bat', 'pc_helper/server.py', 'bss_android/common.py')

class Refused(Exception):
    pass

class Half(Refused):
    pass

def order(version: str) -> tuple | None:
    m = VERSION.fullmatch(version) if isinstance(version, str) else None
    return m and (int(m[1]), int(m[2]), int(m[3]), int(m[4]) if m[4] else 10 ** 6)

def newer(a: str, b: str) -> bool:
    a, b = (order(a), order(b))
    return bool(a and b and (a > b))

def restarts() -> bool:
    return os.environ.get('BSS_HELPER_BAT') == '1'

class OnlyGithub(urllib.request.HTTPRedirectHandler):
    max_redirections = 3

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        to = urllib.parse.urlsplit(newurl)
        if to.scheme != 'https' or to.port not in (None, 443) or to.username or (not (to.hostname == 'github.com' or (to.hostname or '').endswith('.githubusercontent.com'))):
            raise Refused('github sent the helper to another site. nothing was loaded')
        return super().redirect_request(req, fp, code, msg, headers, newurl)

def read_feed(raw: bytes) -> dict:
    try:
        d = json.loads(raw)
        version, sha, size, notes = (d['version'], d['sha256'], d['size'], d.get('notes') or [])
        good = order(version) and re.fullmatch('[0-9a-f]{64}', sha) and (type(size) is int) and (0 < size <= MAX_ZIP) and isinstance(notes, list)
    except (ValueError, KeyError, TypeError, AttributeError):
        good = False
    if not good:
        raise Refused("the list of versions on github can't be read")
    if d.get('url') != ZIP.format(version):
        raise Refused('the list of versions on github leads somewhere else. nothing was loaded')
    return {'version': version, 'sha256': sha, 'size': size, 'url': d['url'], 'notes': [''.join((c for c in n if c.isprintable()))[:400] for n in notes[:40] if isinstance(n, str)]}

def is_link(path: str) -> bool:
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, 'st_reparse_tag', 0) in (2684354563, 2684354572)

def at(folder: str, name: str) -> str:
    return os.path.join(folder, *name.split('/'))

def sums(folder: str) -> dict[str, str]:
    out = {}
    try:
        with open(at(folder, SUMS), encoding='utf-8') as f:
            for line in f:
                digest, _, name = line.rstrip('\n').partition('  ')
                if fine_name(name) and re.fullmatch('[0-9a-f]{64}', digest):
                    out[name] = digest
    except (OSError, ValueError):
        return {}
    return out

def version_in(folder: str) -> str | None:
    try:
        with open(at(folder, 'VERSION'), encoding='ascii') as f:
            said = f.read(60).strip()
    except (OSError, ValueError):
        return None
    return said if order(said) else None

def fine_name(name: str) -> bool:
    return bool(NAME.fullmatch(name)) and len(name) < 200 and (not any((p.endswith('.') or RESERVED.fullmatch(p) for p in name.split('/'))))

def unpack(raw: bytes, folder: str, version: str):
    bad = Refused("the file from github isn't built like a version of the helper. nothing was changed")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            rows = z.infolist()
            names = [i.filename for i in rows]
            if len(rows) > MAX_FILES or sum((i.file_size for i in rows)) > MAX_OUT or len({n.lower() for n in names}) != len(names):
                raise bad
            for i in rows:
                mode = i.external_attr >> 16
                if i.is_dir() or not fine_name(i.filename) or i.filename.split('/')[0].lower() in NOT_OURS or (stat.S_IFMT(mode) not in (0, stat.S_IFREG)):
                    raise bad
                if i.flag_bits & 1 or i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise bad
            for i in rows:
                with z.open(i) as f:
                    data = f.read(i.file_size + 1)
                if len(data) != i.file_size:
                    raise bad
                os.makedirs(os.path.dirname(at(folder, i.filename)), exist_ok=True)
                with open(at(folder, i.filename), 'xb') as f:
                    f.write(data)
    except (zipfile.BadZipFile, zlib.error, NotImplementedError, EOFError, ValueError, RuntimeError, FileExistsError, FileNotFoundError, NotADirectoryError) as e:
        raise bad from e
    known = sums(folder)
    if set(known) != set(names) - {SUMS} or any((n not in known for n in NEEDED)) or version_in(folder) != version or any((hash_of(at(folder, n)) != h for n, h in known.items())):
        raise bad

def hash_of(path: str) -> str:
    with open(path, 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()

def patiently(do, *args, seconds: float=4.0):
    end = time.monotonic() + seconds
    while True:
        try:
            return do(*args)
        except PermissionError:
            if time.monotonic() > end:
                raise
            time.sleep(0.1)

def write_flag(path: str, text: str):
    with open(path, 'w', encoding='ascii') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())

@contextlib.contextmanager
def alone(path: str):
    busy = Refused('another window of the helper is installing something right now')
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p]
        kernel.CreateFileW.restype, kernel.CloseHandle.argtypes = (ctypes.c_void_p, [ctypes.c_void_p])
        held = kernel.CreateFileW(path, 1073741824, 0, None, 4, 128, None)
        if held in (None, ctypes.c_void_p(-1).value):
            code = ctypes.get_last_error()
            raise busy if code == 32 else OSError(code, "the lock can't be made")
        try:
            yield
        finally:
            kernel.CloseHandle(held)
    else:
        import fcntl
        with open(path, 'w', encoding='ascii') as f:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise busy from None
            yield

class Updater:
    TIMEOUT = 15
    DOWNLOAD = 300

    def __init__(self, program_folder: str, state_folder: str, version: str, log=lambda who, what: None, opener=None, feed: str=FEED):
        self.program, self.kept, self.version, self.log, self.feed = (os.path.realpath(program_folder), os.path.realpath(state_folder), version, log, feed)
        self.box = os.path.join(self.program, BOX)
        self.opener = opener or urllib.request.build_opener(urllib.request.ProxyHandler({}), OnlyGithub())
        self.lock = threading.Lock()
        self.closing = threading.Event()
        self.found: dict | None = None
        self.busy = self.restart = False
        self.error: str | None = None
        self.why = self._why()
        self.before = self._before()

    def _why(self) -> str | None:
        folder = self.program
        while True:
            if os.path.exists(os.path.join(folder, '.git')):
                return 'this folder belongs to a git checkout, so git brings the new versions'
            up = os.path.dirname(folder)
            if up == folder:
                break
            folder = up
        if version_in(self.program) is None or any((n not in sums(self.program) for n in NEEDED)):
            return "this folder isn't a whole copy of the helper. get the zip once by hand"
        return None

    def _before(self) -> str | None:
        there = version_in(os.path.join(self.box, 'old'))
        return there if there != self.version else None

    def state(self) -> dict:
        with self.lock:
            new = self.found
            ready = bool(new and newer(new['version'], self.version) and (not self.why) and (not self.restart))
            return {'version': self.version, 'newest': new and new['version'], 'notes': list(new['notes']) if new and newer(new['version'], self.version) else [], 'ready': ready, 'itself': ready and restarts() and (self._skipped() != new['version']), 'busy': self.busy, 'error': self.error, 'restart': self.restart, 'before': None if self.why or self.restart else self.before, 'why': self.why}

    def _skipped(self) -> str | None:
        try:
            with open(os.path.join(self.box, 'skip'), encoding='ascii') as f:
                return f.read(60).strip()
        except (OSError, ValueError):
            return None

    def _get(self, url: str, limit: int, seconds: float) -> bytes:
        req = urllib.request.Request(url, headers={'User-Agent': f'bss-helper/{self.version}', 'Cache-Control': 'no-cache'})
        try:
            with self.opener.open(req, timeout=self.TIMEOUT) as answer:
                return read_up_to(answer, limit, seconds)
        except urllib.error.HTTPError as e:
            e.close()
            raise Refused('there is no such version on github yet, try again in a few minutes' if e.code == 404 else f'github has a problem right now ({e.code}), try again later') from None
        except (OSError, http.client.HTTPException, ValueError):
            raise Refused("github doesn't answer. is this pc online?") from None

    def _changed(self) -> bool:
        there = version_in(self.program)
        return bool(there) and there != self.version

    def check(self) -> dict:
        try:
            found, error = (read_feed(self._get(self.feed, 64 * 1024, 30)), None)
        except Refused as e:
            found, error = (None, str(e))
        with self.lock:
            tell = found and newer(found['version'], self.version) and ((self.found or {}).get('version') != found['version'])
            self.found, self.error = (found or self.found, error if not self.busy else self.error)
            self.restart = self.restart or (not self.why and self._changed())
        if tell:
            self.log('update', f"version {found['version']} is there")
        return self.state()

    def follow(self):
        self.proven()
        while not self.closing.is_set():
            due = time.monotonic() + (EVERY if not self.check()['error'] else SOON)
            while (left := (due - time.monotonic())) > 0:
                if self.closing.wait(min(left, 30)):
                    return

    def proven(self):
        with contextlib.suppress(OSError):
            os.remove(os.path.join(self.box, 'untried'))
        if self._skipped() == self.version:
            with contextlib.suppress(OSError):
                os.remove(os.path.join(self.box, 'skip'))

    def close(self):
        self.closing.set()

    def apply(self) -> dict:
        return self._install(self._new)

    def back(self) -> dict:
        return self._install(self._old)

    def _install(self, get) -> dict:
        with self.lock:
            idle = not (self.why or self.busy or self.restart)
            if idle:
                self.busy, self.error = (True, None)
        if not idle:
            return self.state()
        error, done = (None, None)
        try:
            done = get()
        except Refused as e:
            error, done = (str(e), isinstance(e, Half))
        except PermissionError as e:
            what = os.path.basename(e.filename2 or e.filename or '') or 'its folder'
            error = f"windows doesn't let the helper change {what}. close whatever has it open, or move the helper's folder to your documents. nothing was changed"
        except OSError as e:
            error = 'there is no room left on this drive. nothing was changed' if e.errno == errno.ENOSPC else f"the files couldn't be written ({e.strerror or type(e).__name__}). nothing was changed"
        with self.lock:
            self.busy, self.error, self.restart, self.before = (False, error, bool(done), self._before())
        self.log('update', error or f'version {done} is in place, the helper starts again')
        return self.state()

    @contextlib.contextmanager
    def _folder(self):
        if is_link(self.box):
            raise Refused(f"{BOX} in the helper's folder leads somewhere else. delete it and try again")
        os.makedirs(self.box, exist_ok=True)
        with alone(os.path.join(self.box, 'lock')):
            old, aside = (os.path.join(self.box, 'old'), os.path.join(self.box, 'aside'))
            if os.path.isdir(aside):
                shutil.rmtree(aside) if os.path.isdir(old) else os.rename(aside, old)
            self._clear('new', 'now')
            try:
                yield (old, aside)
            except BaseException:
                with contextlib.suppress(OSError):
                    self._clear('new', 'now')
                raise
            with contextlib.suppress(OSError):
                self._clear('new', 'aside')

    def _clear(self, *names):
        for n in names:
            path = os.path.join(self.box, n)
            if os.path.isdir(path):
                patiently(shutil.rmtree, path)

    def _new(self) -> str:
        with self._folder() as (old, aside):
            if self._changed():
                return version_in(self.program)
            found = read_feed(self._get(self.feed, 64 * 1024, 30))
            with self.lock:
                self.found = found
            if not newer(found['version'], self.version):
                raise Refused('this is the newest version already')
            raw = self._get(found['url'], found['size'], self.DOWNLOAD)
            if len(raw) != found['size']:
                raise Refused('the download broke off. try again')
            if hashlib.sha256(raw).hexdigest() != found['sha256']:
                raise Refused("the file from github isn't the one that was published. nothing was changed")
            new = os.path.join(self.box, 'new')
            unpack(raw, new, found['version'])
            self._starts(new)
            skip = os.path.join(self.box, 'skip')
            write_flag(skip, f"{found['version']}\n")
            try:
                self._swap(new, old, aside)
            except BaseException:
                with contextlib.suppress(OSError):
                    os.remove(skip)
                raise
            return found['version']

    def _old(self) -> str:
        with self._folder() as (old, aside):
            if self._changed():
                return version_in(self.program)
            version = version_in(old)
            if not version or version == self.version or any((n not in sums(old) for n in NEEDED)):
                raise Refused('there is no version before this one here')
            self._starts(old)
            self._swap(old, old, aside)
            with contextlib.suppress(OSError):
                write_flag(os.path.join(self.box, 'skip'), f'{self.version}\n')
            return version

    def _starts(self, folder: str):
        code = 'import sys; sys.path.insert(0, sys.argv[1]); import pc_helper.server'
        try:
            r = subprocess.run([sys.executable, '-I', '-B', '-c', code, folder], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=90, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            fine = r.returncode == 0
        except subprocess.TimeoutExpired:
            fine = False
        if not fine:
            raise Refused(f"the other version doesn't start with your python ({sys.version_info[0]}.{sys.version_info[1]}). nothing was changed")

    def _swap(self, source: str, old: str, aside: str):
        new, now = (sums(source), sums(self.program))
        coming, here = ([*sorted(new), SUMS], [n for n in [*sorted(now), SUMS] if os.path.isfile(at(self.program, n))])
        for name in {*coming, *here}:
            self._ours(name)
        copy = os.path.join(self.box, 'now')
        for name in here:
            os.makedirs(os.path.dirname(at(copy, name)), exist_ok=True)
            shutil.copyfile(at(self.program, name), at(copy, name))
        if os.path.isdir(old):
            patiently(os.rename, old, aside)
            source = aside if source == old else source
        patiently(os.rename, copy, old)
        swapping = os.path.join(self.box, 'swapping')
        write_flag(swapping, f'{self.version}\n')
        done = []
        try:
            for name in coming:
                self._put(at(source, name), name)
                done.append(name)
        except OSError as e:
            if not self._undo(done, here, old, aside, swapping):
                raise Half("a file couldn't be changed, and the ones before it couldn't be put back. start the helper again, then it is as it was") from e
            raise
        for name in set(here) - set(coming):
            with contextlib.suppress(OSError):
                patiently(os.remove, at(self.program, name), seconds=1)
        for part in {n.split('/')[0] for n in {*coming, *here} if '/' in n}:
            for base, dirs, _files in os.walk(at(self.program, part)):
                if '__pycache__' in dirs:
                    dirs.remove('__pycache__')
                    shutil.rmtree(os.path.join(base, '__pycache__'), ignore_errors=True)
        patiently(os.replace, swapping, os.path.join(self.box, 'untried'))

    def _ours(self, name: str):
        path = self.program
        for part in name.split('/'):
            path = os.path.join(path, part)
            if is_link(path):
                raise Refused(f"{part} in the helper's folder is a link to somewhere else. nothing was changed")
        kept, program, path = (os.path.normcase(p) + os.sep for p in (self.kept, self.program, path))
        if kept.startswith(program) and kept != program and path.startswith(kept):
            raise Refused('the new version wants to write into your settings. nothing was changed')

    def _put(self, source: str, name: str):
        step, there = (os.path.join(self.box, 'step'), at(self.program, name))
        shutil.copyfile(source, step)
        os.makedirs(os.path.dirname(there), exist_ok=True)
        patiently(os.replace, step, there)

    def _undo(self, done: list, here: list, old: str, aside: str, swapping: str) -> bool:
        try:
            for name in done:
                if name in here:
                    self._put(at(old, name), name)
                else:
                    with contextlib.suppress(OSError):
                        os.remove(at(self.program, name))
        except OSError:
            return False
        with contextlib.suppress(OSError):
            os.remove(swapping)
            if os.path.isdir(aside):
                shutil.rmtree(old)
                os.rename(aside, old)
        return not os.path.exists(swapping)
