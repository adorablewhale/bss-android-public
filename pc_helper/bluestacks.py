import ctypes
import json
import os
import re
import socket
import subprocess
import time
from pc_helper import priority
from pc_helper.browsers import reg
ADB_SWITCH = 'in bluestacks open the settings (the gear), then advanced, and switch on android debug bridge'
KEY = re.compile('bst\\.(?:instance\\.(\\w+)\\.(display_name|adb_port|status\\.adb_port)|(enable_adb_access))="([^"]*)"')
_kept: dict = {'at': None, 'found': None}

def settings_file() -> str:
    folder = reg('HKLM', 'SOFTWARE\\BlueStacks_nxt', 'UserDefinedDir') or os.path.join(os.environ.get('ProgramData') or 'C:\\ProgramData', 'BlueStacks_nxt')
    return os.path.join(folder, 'bluestacks.conf')

def parse(text: str) -> dict:
    phones: dict[str, dict] = {}
    adb = False
    for m in map(KEY.fullmatch, map(str.strip, text.splitlines())):
        if not m:
            continue
        who, what, _switch, value = m.groups()
        if not who:
            adb = value == '1'
            continue
        p = phones.setdefault(who, {'id': who, 'name': who, 'port': None})
        if what == 'display_name':
            p['name'] = value.strip()[:40] or who
        elif value.isdigit() and 0 < int(value) < 65536 and (what.startswith('status') or not p['port']):
            p['port'] = int(value)
    return {'adb': adb, 'phones': [p for p in phones.values() if p['port']]}

def look() -> dict | None:
    path = settings_file()
    try:
        at = (path, os.stat(path).st_mtime_ns)
        if _kept['at'] != at:
            with open(path, encoding='utf-8', errors='replace') as f:
                _kept.update(found=parse(f.read()), at=at)
    except OSError:
        return None
    return _kept['found']

def answers(port: int, timeout: float=0.25) -> bool:
    try:
        socket.create_connection(('127.0.0.1', port), timeout=timeout).close()
        return True
    except OSError:
        return False

def running() -> list[dict]:
    found = look()
    return [p for p in found['phones'] if answers(p['port'])] if found and found['adb'] else []
TIGHT = 1200

def memory() -> tuple[int, int] | None:

    class State(ctypes.Structure):
        _fields_ = [('size', ctypes.c_ulong), ('load', ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ('total', 'free', 'p1', 'p2', 'v1', 'v2', 'v3'))]
    state = State(size=ctypes.sizeof(State))
    try:
        return (state.total >> 20, state.free >> 20) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(state)) else None
    except AttributeError:
        return None

def memory_words() -> list[str]:
    m = memory()
    return [f'this pc: ram {m[0] - m[1]:,} of {m[0]:,} mb used, {m[1]:,} mb free' + (', too little for another game. close other programs, or one bluestacks' if m[1] < TIGHT else '')] if m else []
PLAYER = 'HD-Player.exe'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

def _program(name: str) -> str | None:
    folder = reg('HKLM', 'SOFTWARE\\BlueStacks_nxt', 'InstallDir') or os.path.join(os.environ.get('ProgramFiles') or 'C:\\Program Files', 'BlueStacks_nxt')
    path = os.path.join(folder, name)
    return path if os.path.isfile(path) else None

def player() -> str | None:
    return _program(PLAYER)

def adb() -> str | None:
    return _program('HD-Adb.exe')

def open_one(who: str) -> str | None:
    path = player()
    if not path:
        return "the helper doesn't find the program of bluestacks on this pc. start it yourself"
    try:
        subprocess.Popen([path, '--instance', who], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=priority.AS_USUAL)
    except OSError:
        return "windows didn't start bluestacks. start it yourself"
    return None

def windows_of(who: str, only: bool) -> list[int]:
    ask = f"""Get-CimInstance Win32_Process -Filter "Name='{PLAYER}'" | Select-Object ProcessId, CommandLine | ConvertTo-Json -Compress"""
    try:
        r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-Command', ask], capture_output=True, encoding='utf-8', errors='replace', timeout=30, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
        got = json.loads(r.stdout or '[]')
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    rows = [(int(p['ProcessId']), str(p.get('CommandLine') or '')) for p in (got if isinstance(got, list) else [got]) if p.get('ProcessId')]
    mine = [pid for pid, line in rows if re.search(f'--instance[ =]\\"?{re.escape(who)}\\"?(?:\\s|$)', line)]
    return mine or ([rows[0][0]] if only and len(rows) == 1 and ('--instance' not in rows[0][1]) else [])

def titles() -> dict[str, int]:
    out: dict[str, int] = {}
    try:
        user = ctypes.windll.user32
        kind = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    except AttributeError:
        return out

    def one(window, _):
        text = ctypes.create_unicode_buffer(120)
        window = ctypes.c_void_p(window)
        if user.IsWindowVisible(window) and user.GetWindowTextW(window, text, 120):
            out.setdefault(text.value.strip()[:40], window.value)
        return True
    user.EnumWindows(kind(one), None)
    return out

def has_window(phone: dict) -> bool:
    return phone['name'] in titles()

def show_one(name: str) -> str | None:
    at = titles().get(name[:40])
    if not at:
        return "the helper doesn't see that window. it may be closed"
    user, window = (ctypes.windll.user32, ctypes.c_void_p(at))
    if user.IsIconic(window):
        user.ShowWindow(window, 9)
    for above in (-1, -2):
        user.SetWindowPos(window, ctypes.c_void_p(above), 0, 0, 0, 0, 1 | 2 | 16 | 64)
    user.FlashWindow(window, True)
    return None

def close_one(who: str, port: int | None, only: bool, wait: float=45, pause: float=1.0) -> str | None:
    pids = windows_of(who, only)
    if not pids:
        return "the helper can't tell which window that is. close bluestacks yourself, wait a moment and start it again"
    try:
        subprocess.run(['taskkill', '/PID', str(pids[0])], capture_output=True, timeout=20, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired):
        pass
    until = time.monotonic() + wait
    while time.monotonic() < until:
        if not (port and answers(port)) and (not windows_of(who, only)):
            return None
        time.sleep(pause)
    return 'bluestacks is still open. if it asks whether to close, say yes. or close it yourself and start it again'
