import json
import os
import platform
import re
import secrets
import shlex
import shutil
import subprocess
import threading
import time
VERSION = '0.3.3'
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_HOME = os.path.expanduser('~')
if _HOME == '/' and os.path.isdir('/data/data/com.termux/files/home'):
    _HOME = '/data/data/com.termux/files/home'
DATA_DIR = os.environ.get('BSS_ANDROID_DATA') or os.path.join(_HOME, '.bss-android')
CONFIG_PATH = os.environ.get('BSS_ANDROID_CONFIG') or (os.path.join(REPO_DIR, 'accounts.json') if os.path.exists(os.path.join(REPO_DIR, 'accounts.json')) else os.path.join(DATA_DIR, 'accounts.json'))
STATE_PATH = os.path.join(DATA_DIR, 'state.json')
DELTA_DIR = '/sdcard/Delta'
DELTA_WORKSPACE = f'{DELTA_DIR}/Workspace'
DELTA_AUTOEXEC = f'{DELTA_DIR}/Autoexecute'
MAIN_PLACE_ID = 1537690962
MAX_CLONES = 8
_there = os.environ.get('BSS_OVER_ADB', '').rsplit('|', 1)
FAR = [_there[0], '-s', _there[1], 'shell'] if len(_there) == 2 and all(_there) else []
PUBLIC_BUILD = True

def like_its_folder(path: str):
    if not hasattr(os, 'geteuid') or os.geteuid() != 0:
        return
    folder = os.path.dirname(path)
    try:
        at = os.stat(folder)
        os.chown(path, at.st_uid, at.st_gid)
        os.setxattr(path, 'security.selinux', os.getxattr(folder, 'security.selinux'))
    except (AttributeError, OSError):
        pass

def write_private(path: str, text: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    try:
        os.remove(tmp)
    except OSError:
        pass
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 384), 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    like_its_folder(tmp)
    os.replace(tmp, path)

def ensure_dirs():
    for folder in (DATA_DIR, *(os.path.join(DATA_DIR, d) for d in ('work', 'out', 'tools'))):
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
            like_its_folder(folder)

def is_android() -> bool:
    return bool(FAR) or os.path.exists('/system/bin/app_process') or os.path.exists('/data/data/com.termux')

def _run(args: list[str], cmd: str, check: bool, timeout: int, env: dict | None=None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(args, text=True, errors='replace', capture_output=True, timeout=timeout, check=check, env=env, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise TimeoutError(f"'{' '.join(cmd.split()[:2])}' took longer than {timeout} s") from None

def run_sh(cmd: str, check: bool=False, timeout: int=30) -> subprocess.CompletedProcess:
    if FAR:
        return run_root(cmd, check, timeout)
    return _run(['/system/bin/sh', '-c', cmd] if is_android() else ['sh', '-c', cmd], cmd, check, timeout)
_ROOT_ENV: dict | None = None

def root_env() -> dict:
    global _ROOT_ENV
    if _ROOT_ENV is None:
        env = {}
        if is_android() and (not FAR) and hasattr(os, 'geteuid') and (os.geteuid() == 0) and (not os.environ.get('BSS_ANDROID_SU')):
            env = {k: v for k, v in os.environ.items() if k not in ('LD_LIBRARY_PATH', 'LD_PRELOAD')}
            env['PATH'] = '/system/bin:/system/xbin:' + env.get('PATH', '')
            try:
                r = _run(['/system/bin/sh', '-c', 'id -u'], 'id -u', False, 10, env)
                env = env if r.returncode == 0 and r.stdout.strip() == '0' else {}
            except OSError:
                env = {}
        _ROOT_ENV = env
    return _ROOT_ENV
SU_WAYS = (['su', '-c'], ['su', '0', 'sh', '-c'], ['su', 'root', 'sh', '-c'])
ADB_HERE = '127.0.0.1:5555'
LOOK_AGAIN = 60
OVER_ADB = 'su, over adb'
SU_TAKES = 3000
_way: tuple[str, list[str], float] = ('', [], 0.0)
_WAY_LOCK = threading.Lock()

def _su_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in ('LD_LIBRARY_PATH', 'LD_PRELOAD')}

def _over_adb() -> tuple[str, list[str]]:
    adb = shutil.which('adb')
    if not adb:
        return ('', [])
    way = [adb, '-s', ADB_HERE, 'shell']
    try:
        _run([adb, 'connect', ADB_HERE], 'adb connect', False, 10)
        uid = _run([*way, 'id -u'], 'id -u', False, 10).stdout.strip()
        if uid == '2000' and _run([*way, "su -c 'id -u'"], 'id -u', False, 10).stdout.strip() == '0':
            return ('root', [*way, OVER_ADB])
        return ('root' if uid == '0' else 'adb', way) if uid in ('0', '2000') else ('', [])
    except (OSError, TimeoutError):
        return ('', [])

def _over_su() -> tuple[str, list[str]]:
    for way in SU_WAYS:
        try:
            if _run([*way, 'id -u'], 'id -u', False, 20, _su_env()).stdout.strip() == '0':
                return ('root', way)
        except FileNotFoundError:
            break
        except (OSError, TimeoutError):
            continue
    return ('', [])

def _find_way() -> tuple[str, list[str]]:
    looks = (_over_adb, _over_su) if platform.machine().lower() in ('x86_64', 'i686', 'amd64') else (_over_su, _over_adb)
    best = ('', [])
    for look in looks:
        found = look()
        if found[0] == 'root':
            return found
        best = found if found[0] else best
    return best

def _rights() -> tuple[str, list[str]]:
    global _way
    if FAR:
        return ('adb', FAR)
    if root_env():
        return ('root', ['/system/bin/sh', '-c'])
    with _WAY_LOCK:
        if _way[0] != 'root' and (not _way[2] or time.monotonic() - _way[2] > LOOK_AGAIN):
            found = _over_adb() if _way[0] == 'adb' else _find_way()
            _way = (*(found if found[0] else _way[:2]), time.monotonic())
        return (_way[0], _way[1])

def rights() -> str:
    return _rights()[0] if is_android() else ''

def root_command(cmd: str, raw: bool=False) -> tuple[list[str], dict | None]:
    way = _rights()[1] or SU_WAYS[0]
    if way[-1] == OVER_ADB:
        way, cmd = (way[:-1], f'su -c {shlex.quote(cmd)}')
    if way[-1] == 'shell':
        return ([*way[:-1], 'exec-out' if raw else 'shell', cmd], None)
    return ([*way, cmd], root_env() or _su_env())

def _run_from_file(cmd: str, check: bool, timeout: int) -> subprocess.CompletedProcess:
    path = os.path.join(DATA_DIR, 'work', f'root-{secrets.token_hex(6)}.sh')
    write_private(path, cmd + '\n')
    try:
        args, env = root_command(f'/system/bin/sh {shlex.quote(path)}')
        return _run(args, cmd, check, timeout, env)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass

def run_root(cmd: str, check: bool=False, timeout: int=30) -> subprocess.CompletedProcess:
    if is_android():
        args, env = root_command(cmd)
        if args[0] == 'su' and len(cmd.encode('utf-8')) > SU_TAKES:
            return _run_from_file(cmd, check, timeout)
        return _run(args, cmd, check, timeout, env)
    return run_sh(f'su -c {shlex.quote(cmd)}', check=check, timeout=timeout)

def carry(src: str, dst: str, timeout: int=300) -> bool:
    kind, way = _rights()
    if kind == 'adb':
        return _run([*way[:-1], 'push' if src.startswith('/data/data/com.termux/') else 'pull', src, dst], 'adb push', False, timeout).returncode == 0
    return run_root(f'cp -p {shlex.quote(src)} {shlex.quote(dst)}', timeout=timeout).returncode == 0
PKG_RE = re.compile('[A-Za-z][\\w.]*', re.ASCII)

def checked(cfg: dict) -> dict:
    if not isinstance(cfg, dict) or not all((isinstance(a, dict) for a in cfg.get('accounts', []))):
        raise ValueError("accounts.json: this isn't how it has to look, see accounts.example.json")
    for a in cfg.get('accounts', []):
        if a.get('pkg') and (not PKG_RE.fullmatch(str(a['pkg']))):
            raise ValueError(f"accounts.json: the pkg of slot {a.get('slot')} isn't the name of an app")
    return cfg

def load_config() -> dict:
    ensure_dirs()
    path = CONFIG_PATH
    if not os.path.exists(path):
        example = os.path.join(REPO_DIR, 'accounts.example.json')
        if os.path.exists(example):
            with open(example, 'r', encoding='utf-8') as f:
                data = json.load(f)
            save_config(data, path)
            return data
        return {'delta': {}, 'display': {}, 'supervisor': {}, 'accounts': []}
    with open(path, 'r', encoding='utf-8') as f:
        return checked(json.load(f))

def save_config(data: dict, path: str | None=None):
    write_private(path or CONFIG_PATH, json.dumps(data, indent=2) + '\n')
_CONFIG_LOCK = threading.RLock()

def edit_config(change) -> dict:
    with _CONFIG_LOCK:
        cfg = load_config()
        tidy_old(cfg)
        change(cfg)
        save_config(checked(cfg))
        return cfg

def load_state() -> dict:
    ensure_dirs()
    if not os.path.exists(STATE_PATH):
        return {}
    try:
        with open(STATE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}

def save_state(state: dict):
    ensure_dirs()
    write_private(STATE_PATH, json.dumps(state, indent=2) + '\n')

def account_root_name(user_id: int | None) -> str:
    return f'bss-public-{int(user_id or 0)}'

def account_workspace_dir(user_id: int | None) -> str:
    return f'{DELTA_WORKSPACE}/{account_root_name(user_id)}'

def tidy_old(cfg: dict) -> dict:
    if cfg.get('format') == 2:
        return cfg
    cfg['format'] = 2
    if cfg.get('display') == {'width': 720, 'height': 1280, 'density': 200}:
        cfg['display'] = {}
    for a in cfg.get('accounts', []):
        if str(a.pop('cookie', '') or '').strip():
            a['signedIn'] = True
        if not a.get('userId'):
            a.update(userId=None, enabled=False)
    return cfg

def find_account(cfg: dict, selector: str | int) -> dict | None:
    s = str(selector).strip().lower()
    if not s:
        return None
    accounts = cfg.get('accounts', [])
    for acc in accounts:
        if s == str(acc.get('slot', '')):
            return acc
    for acc in accounts:
        if s in (str(acc.get('name', '')).lower(), str(acc.get('pkg', '')).lower(), str(acc.get('userId', ''))):
            return acc
    return None
