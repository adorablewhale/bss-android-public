import time
from .common import FAR, edit_config, find_account, load_config, rights
from .cookie_login import clean_cookie, export_cookie_from_clone, inject_cookie_to_clone, validate_cookie
from .logbook import log, log_seldom
from .windows import HANDS
OUT: dict[str, bool] = {}
DUE: dict[str, float] = {}
SIGNED: dict[str, float] = {}
EVERY, AGAIN, REST = (6 * 3600, 300, 5)

def suspect(pkg: str):
    DUE[pkg] = min(DUE.get(pkg, 0), time.monotonic())

def signed(pkg: str):
    SIGNED[pkg] = time.monotonic()
    DUE[pkg] = SIGNED[pkg] + EVERY
    OUT.pop(pkg, None)

def look(acc: dict, playing, closing):
    pkg, name, began = (acc['pkg'], acc.get('name') or f"clone {acc['slot']}", time.monotonic())
    DUE[pkg] = began + AGAIN
    there = export_cookie_from_clone(pkg)
    login = there.get('cookie')
    if SIGNED.get(pkg, -1) >= began:
        return
    if there.get('ok'):
        DUE[pkg] = began + EVERY
        if OUT.pop(pkg, None):
            log(f'[login] {name} is signed in to roblox again')
        return
    if login and there.get('status') != 401:
        return
    if login and SIGNED.get(pkg, -1) < began and (not OUT.get(pkg)):
        OUT[pkg] = True
        log(f"[login] roblox ended the login of {name}. somebody has to sign in again, on the helper's page")

def round_(cfg: dict, has_login, playing, closing):
    for acc in cfg.get('accounts', []):
        if not has_login(acc):
            OUT.pop(acc.get('pkg'), None)
        elif time.monotonic() >= DUE.get(acc['pkg'], 0):
            try:
                look(acc, playing, closing)
            except Exception as e:
                log_seldom(f"[login] can't look at {acc.get('name')}: {type(e).__name__}")

def watch(has_login, playing, closing):
    if FAR or rights() == 'adb':
        return
    while True:
        try:
            round_(load_config(), has_login, playing, closing)
        except Exception as e:
            log_seldom(f'[login] {type(e).__name__}')
        time.sleep(REST)
