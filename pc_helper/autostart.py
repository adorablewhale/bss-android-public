import contextlib
import os
import subprocess
import sys
from pc_helper.start import PORT, ROOT_DIR
RUN = 'Software\\Microsoft\\Windows\\CurrentVersion\\Run'
SWITCHED = 'Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\StartupApproved\\Run'
LONGEST = 259

def name(port: int) -> str:
    return 'bss helper' if port == PORT else f'bss helper {port}'

def command(port: int) -> str:
    quiet = os.path.join(os.path.dirname(sys.executable), 'pythonw.exe')
    return subprocess.list2cmdline([quiet if os.path.isfile(quiet) else sys.executable, os.path.join(ROOT_DIR, 'pc_helper', 'start.py'), *(['--port', str(port)] if port != PORT else [])])

def _read(where: str, what: str):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, where) as k:
            return winreg.QueryValueEx(k, what)[0]
    except OSError:
        return None

def messages_shown() -> bool:
    return _read('Software\\Microsoft\\Windows\\CurrentVersion\\PushNotifications', 'ToastEnabled') != 0

def _write(what: str, line: str):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, what, 0, winreg.REG_SZ, line)

def _drop(where: str, what: str):
    import winreg
    with contextlib.suppress(FileNotFoundError), winreg.OpenKey(winreg.HKEY_CURRENT_USER, where, 0, winreg.KEY_SET_VALUE) as k:
        winreg.DeleteValue(k, what)

def on(port: int) -> bool:
    said = _read(SWITCHED, name(port))
    return bool(_read(RUN, name(port))) and (not (isinstance(said, bytes) and said and said[0] % 2))

def switch(port: int, yes: bool) -> str | None:
    line = command(port)
    if yes and len(line) > LONGEST:
        return "the helper's folder lies too deep for that. move it, for example into your documents, and start it from there"
    try:
        _drop(SWITCHED, name(port))
        _write(name(port), line) if yes else _drop(RUN, name(port))
    except OSError as e:
        return f"windows didn't allow it ({e.strerror or type(e).__name__})"
    return None

def follow(port: int):
    there, line = (_read(RUN, name(port)), command(port))
    if there and there != line and (len(line) <= LONGEST):
        with contextlib.suppress(OSError):
            _write(name(port), line)
