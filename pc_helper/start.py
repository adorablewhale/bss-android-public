import argparse
import contextlib
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if __name__ == '__main__':
    sys.path[0] = ROOT_DIR
BAT = 'run_pc_helper.bat'
PORT = 8780
WAITS = 180.0
OFTEN = 600.0
_direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def hidden() -> bool:
    os.environ.pop('BSS_HELPER_UP', None)
    return bool(os.environ.pop('BSS_HELPER_HIDDEN', None))

def needed() -> bool:
    return os.name == 'nt' and os.environ.get('BSS_HELPER_BAT') == '1' and (not os.environ.get('BSS_HELPER_HIDDEN')) and os.path.isfile(os.path.join(ROOT_DIR, BAT))

def who(port: int) -> dict | None:
    try:
        socket.create_connection(('127.0.0.1', port), 0.5).close()
        with _direct.open(f'http://127.0.0.1:{port}/api/login', timeout=5) as r:
            got = json.loads(r.read(1 << 16))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return got if isinstance(got, dict) and isinstance(got.get('run'), str) else None

def up_file(port: int) -> str:
    from pc_helper.phone import run_dir
    return os.path.join(run_dir(), f'helper-{port}.up')

def system(name: str) -> str:
    return os.path.join(os.environ.get('SystemRoot') or 'C:\\Windows', 'System32', name)

def batch(args: list[str]) -> str:
    words = [f'"{a}"' if re.search('[&|<>^()]', a) and (not re.search('[\\s"]', a)) else subprocess.list2cmdline([a]) for a in args]
    return ' '.join([system('cmd.exe'), '/d', '/c', f'.\\{BAT}', *words])

def show(port: int):
    from pc_helper.browsers import open_page
    url = f'http://127.0.0.1:{port}'
    if not open_page(url):
        print(f'\n  no browser opened. type this into yours: {url}\n  this window closes in two minutes, the helper stays.', flush=True)
        time.sleep(120)

def begin(port: int, args: list[str], page: bool=True) -> int:
    from pc_helper import logfile
    from pc_helper.server import VERSION, newer
    again, fell, up = (os.environ.get('BSS_HELPER_AGAIN') == '1', bool(os.environ.get('BSS_HELPER_FELL')), up_file(port))
    if fell and (not ran_long(up)):
        print('\n'.join(['', *logfile.tail(port), '']), flush=True)
        return 1
    there = who(port)
    if there and (not newer(VERSION, there.get('version'))):
        print('\n  the helper runs already, its icon is near the clock.' + (' its page opens.' if page else ''), flush=True)
        if page:
            show(port)
        return 0
    print('\n  the helper starts. this window closes by itself as soon as it runs.', flush=True)
    with contextlib.suppress(OSError):
        os.remove(up)
    env = {**{k: v for k, v in os.environ.items() if k != 'BSS_HELPER_FELL'}, 'BSS_HELPER_HIDDEN': '1', 'BSS_HELPER_UP': up, 'PYTHONIOENCODING': 'utf-8:replace'}
    p = subprocess.Popen(batch(args), cwd=ROOT_DIR, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW)
    said: list[bytes] = []
    ear = threading.Thread(target=lambda: said.extend(iter(p.stdout.readline, b'')), daemon=True)
    ear.start()
    until, slow = (time.monotonic() + WAITS, time.monotonic() + 20)
    while time.monotonic() < until:
        now = who(port)
        if now and now['run'] != (there or {}).get('run'):
            with contextlib.suppress(OSError):
                os.makedirs(os.path.dirname(up), exist_ok=True)
                with open(up, 'w', encoding='ascii') as f:
                    f.write(str(p.pid))
            if page and (not again):
                show(port)
            return 0
        if p.poll() is not None:
            break
        if slow and time.monotonic() > slow:
            slow = 0
            print('  it takes a little longer. at the first start windows looks into every file.', flush=True)
        time.sleep(0.2)
    else:
        said.append(b"[bss-android helper] the helper was started, but its page didn't answer for three minutes. this pc may be too busy: close other programs\n")
        subprocess.run([system('taskkill.exe'), '/t', '/f', '/pid', str(p.pid)], capture_output=True, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        p.wait()
    ear.join(3)
    if not ear.is_alive():
        p.stdout.close()
    if p.returncode:
        print('\n' + b''.join(said).decode('utf-8', 'replace').strip(), flush=True)
    return p.returncode

def ran_long(up: str) -> bool:
    try:
        return time.time() - os.path.getmtime(up) > OFTEN
    except OSError:
        return False

def with_windows(args: list[str]):
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument('--port', type=int, default=PORT)
    if begin(p.parse_known_args(args)[0].port, args, page=False):
        subprocess.Popen(batch([*args, '--no-browser']), cwd=ROOT_DIR, creationflags=subprocess.CREATE_NEW_CONSOLE)
if __name__ == '__main__':
    with_windows(sys.argv[1:])
