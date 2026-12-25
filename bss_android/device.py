import os
import re
import shutil
import subprocess
from .common import is_android, run_root, run_sh
BLUESTACKS_LOCAL_PORTS = (5555, 5565, 5575, 5585)
ADB_STATES = ('device', 'unauthorized', 'offline', 'authorizing', 'connecting', 'recovery', 'sideload', 'bootloader', 'no')

def classify_device(props: dict) -> str:
    blob = ' '.join((str(props.get(k, '')).lower() for k in ('manufacturer', 'brand', 'model', 'product', 'hardware', 'board', 'fingerprint', 'host')))
    if re.search('bluestacks|\\bbst|hd-player|bignox|ldplayer', blob):
        return 'bluestacks'
    if 'ugphone' in blob:
        return 'ugphone'
    return 'android'

def detect_local_device() -> dict:
    if not is_android():
        return {'kind': 'pc', 'is_android': False}
    cmd = "echo manufacturer=$(getprop ro.product.manufacturer); echo brand=$(getprop ro.product.brand); echo model=$(getprop ro.product.model); echo product=$(getprop ro.product.name); echo hardware=$(getprop ro.hardware); echo abi=$(getprop ro.product.cpu.abi); echo release=$(getprop ro.build.version.release); echo sdk=$(getprop ro.build.version.sdk); echo freeform=$(settings get global enable_freeform_support 2>/dev/null); echo memkb=$(awk '/MemTotal/{print $2}' /proc/meminfo 2>/dev/null); echo size=$(wm size 2>/dev/null | tail -n1)"
    out = run_sh(cmd, timeout=10).stdout
    props = {}
    for line in out.splitlines():
        if '=' in line:
            k, v = line.split('=', 1)
            props[k.strip()] = v.strip()
    has_root = run_root('id -u', timeout=8).stdout.strip() == '0'
    mem_mb = int(props['memkb']) // 1024 if props.get('memkb', '').isdigit() else None
    return {'kind': classify_device(props), 'is_android': True, 'model': props.get('model') or '', 'manufacturer': props.get('manufacturer') or '', 'abi': props.get('abi') or '', 'android': props.get('release') or '', 'sdk': int(props['sdk']) if props.get('sdk', '').isdigit() else None, 'ram_mb': mem_mb, 'screen': props.get('size') or '', 'has_root': has_root, 'freeform_enabled': props.get('freeform') == '1'}

def find_adb() -> str | None:
    env = os.environ.get
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    local, home = (env('LOCALAPPDATA', ''), os.path.expanduser('~'))
    named = [env('ADB', ''), os.path.join(here, 'platform-tools', 'adb.exe'), shutil.which('adb') or '']
    named += [os.path.join(env(k, ''), 'platform-tools', 'adb.exe') for k in ('ANDROID_HOME', 'ANDROID_SDK_ROOT') if env(k)]
    named += [os.path.join(local, 'Microsoft', 'WinGet', 'Links', 'adb.exe'), os.path.join(local, 'Android', 'Sdk', 'platform-tools', 'adb.exe'), *(os.path.join(d, 'platform-tools', 'adb.exe') for d in (home, env('SystemDrive', 'C:') + os.sep)), *(os.path.join(env(k, ''), 'BlueStacks_nxt', 'HD-Adb.exe') for k in ('ProgramFiles', 'ProgramFiles(x86)') if env(k))]
    return next((p for p in named if p and os.path.isfile(p)), None)
FOUGHT: list[bool] = []

def run_adb(adb: str, *args: str, serial: str | None=None, timeout: float=8) -> tuple[int, str]:
    try:
        r = subprocess.run([adb, *(['-s', serial] if serial else []), *args], capture_output=True, encoding='utf-8', errors='replace', timeout=timeout, stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        out = ((r.stdout or '') + (r.stderr or '')).strip()
        if "doesn't match this client" in out and (not FOUGHT):
            FOUGHT.append(True)
        return (r.returncode, out)
    except subprocess.TimeoutExpired:
        return (-1, 'adb took too long')
    except OSError as e:
        return (-1, f"adb couldn't be started ({e.strerror or type(e).__name__})")

def parse_adb_devices(output: str) -> list[dict]:
    rows = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith('List of devices'):
            continue
        parts = line.split()
        if len(parts) < 2 or parts[0].startswith('*') or parts[1] not in ADB_STATES:
            continue
        serial, state = (parts[0], parts[1])
        meta = {}
        for tok in parts[2:]:
            if ':' in tok:
                k, v = tok.split(':', 1)
                meta[k] = v
        rows.append({'serial': serial, 'state': state, 'model': meta.get('model', ''), 'product': meta.get('product', ''), 'kind': classify_device({'model': meta.get('model', ''), 'product': meta.get('product', ''), 'host': serial})})
    return rows

def discover_adb_devices(adb_bin: str | None=None, probe_bluestacks_ports: bool=False) -> dict:
    adb = adb_bin or find_adb()
    if not adb:
        return {'ok': False, 'adb': None, 'devices': [], 'error': "adb isn't on this pc"}
    if probe_bluestacks_ports:
        for port in BLUESTACKS_LOCAL_PORTS:
            run_adb(adb, 'connect', f'127.0.0.1:{port}', timeout=2)
    code, out = run_adb(adb, 'devices', '-l', timeout=12)
    if code:
        return {'ok': False, 'adb': adb, 'devices': [], 'error': out[-200:] or 'adb gave no answer'}
    return {'ok': True, 'adb': adb, 'devices': parse_adb_devices(out)}
