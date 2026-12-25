import os
import shlex
from .common import REPO_DIR, _HOME, rights, run_root
SERVICE_D = '/data/adb/service.d'
START = os.path.join(REPO_DIR, 'bss_android', 'start_daemon.sh').replace('\\', '/')

def script(as_root: bool) -> str:
    wait = 'until [ "$(getprop sys.boot_completed)" = 1 ] && [ -d /sdcard/Android ]; do sleep 3; done'
    if as_root:
        start = f'sh {START}'
    else:
        start = f"""unset LD_PRELOAD LD_LIBRARY_PATH; for way in 'su -c' 'su 0 sh -c' 'su root sh -c'; do [ "$($way 'id -u' 2>/dev/null </dev/null)" = 0 ] && exec $way 'sh {START}'; done; exec sh {START}"""
    return f'#!/system/bin/sh\n# written by `bss boot`: the bss daemon after a restart of the phone. delete this file to stop that\n({wait}; sleep 10; {start}) >/dev/null 2>&1 &\n'

def installed(root=run_root, home: str=_HOME) -> bool:
    if os.path.isfile(f'{home}/.termux/boot/bss'):
        return True
    return 'yes' in root(f'[ -f {home}/.termux/boot/bss ] || [ -f {SERVICE_D}/bss.sh ] && echo yes').stdout

def install(root=run_root, home: str=_HOME) -> dict:
    own = False
    if root('pm path com.termux.boot').stdout.startswith('package:'):
        path, text = (f'{home}/.termux/boot/bss', script(False))
        owner = f'chown $(stat -c %u:%g {home}) {home}/.termux {home}/.termux/boot {path}'
        note = 'open the app Termux:Boot once if nobody has yet, android keeps it asleep until then'
        own = rights() == 'adb'
    elif root(f'[ -d {SERVICE_D} ] && echo yes').stdout.strip() == 'yes':
        path, text, owner, note = (f'{SERVICE_D}/bss.sh', script(True), 'true', '')
    else:
        return {'ok': False, 'error': 'nothing on this phone can start bss by itself after a restart. type bss in termux then, or press start phone daemon on the pc page. or get the app Termux:Boot from f-droid, open it once, and type bss boot again'}
    if own:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, 'w', encoding='utf-8', newline='\n') as f:
                f.write(text)
            os.chmod(path, 493)
        except OSError as e:
            return {'ok': False, 'error': f"couldn't write {path}: {e.strerror or e}"}
        return {'ok': True, 'path': path, 'note': note}
    r = root(f"mkdir -p {shlex.quote(os.path.dirname(path))} && cat > {path} <<'BSS'\n{text}BSS\nchmod 755 {path} && {owner}")
    return {'ok': True, 'path': path, 'note': note} if r.returncode == 0 else {'ok': False, 'error': (r.stderr or "couldn't write it").strip()[:200]}
