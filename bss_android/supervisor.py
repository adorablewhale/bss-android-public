import errno
import json
import math
import os
import re
import shlex
import shutil
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import __version__, far, load, logins, procs, upkeep
from .common import DELTA_AUTOEXEC, DELTA_WORKSPACE, FAR, MAIN_PLACE_ID, MAX_CLONES, PUBLIC_BUILD, REPO_DIR, account_root_name, account_workspace_dir, edit_config, find_account, is_android, load_config, rights, root_env, run_root
from .cookie_login import clean_cookie, inject_cookie_to_clone, validate_cookie
from .alerts import Alerts
from .delta_key import CHROME_LINKS, DeltaKeyJobs, find_panel
from .door import is_own_device, refuse
from .front import Front, nobody_there
from .logbook import hide, log, log_seldom
from .renew import BEHIND, Renew, itself
from .optimize import AWAKE, apply_optimizations, boost_oom_protection, boot_id, display, ensure_display, restart_first, restore
from .windows import HANDS, WINDOW, clone_tasks, in_menu, not_responding, raise_clones, screen, screen_png, user_idle
PORT_TAKEN = 4
STARTED = time.monotonic()
JOINED: dict[str, float] = {}
NEEDS_KEY: dict[str, bool] = {}
WANTED: dict[str, float] = {}
CLOSES: dict[str, bool] = {}
SPOILED = 'close the helper and start it again, it puts that right' if FAR else 'type bss in termux, it says what to do'
ASKED: dict[str, bool] = {}

def tile_bounds(slot: int, total: int, w: int, h: int, dpi: int=200) -> tuple[int, int, int, int]:
    top_pad, bot_pad = (50 * dpi // 200, max(h - 80 * dpi // 200, 400))
    if total <= 1:
        return (0, top_pad, w, bot_pad)
    slot = min(max(slot, 1), total)
    across = 1 if total == 2 else 2
    lines = -(-total // across)
    if w > h:
        across, lines = (lines, across)
    row, col = divmod(slot - 1, across)
    last = slot == total
    left, right = (w * col // across, w if last else w * (col + 1) // across)
    height = bot_pad - top_pad
    return (left, top_pad + height * row // lines, right, top_pad + height * (row + 1) // lines)

def places(cfg: dict, accounts: list[dict] | None=None) -> dict[str, tuple[int, int, int, int]]:
    on = [a for a in cfg.get('accounts', []) if a.get('enabled')] if accounts is None else accounts
    on = sorted(on, key=lambda a: int(a['slot']))
    w, h, dpi = display(cfg)
    return {a['pkg']: tile_bounds(n, len(on), w, h, dpi) for n, a in enumerate(on, 1)}
ROBLOX_LINK = re.compile('(?:https?://)?(?:www\\.|web\\.)?roblox\\.com/', re.I)

def normalize_vip_uri(vip_link: str | None) -> str | None:
    s = str(vip_link or '').strip()
    if not s or 'REPLACE_ME' in s:
        return None
    if s.startswith('roblox://'):
        return s if re.fullmatch('roblox://[\\w./?&=%:+-]+', s, re.ASCII) else None
    if not ROBLOX_LINK.match(s):
        return None
    m = re.search('privateServerLinkCode=([A-Za-z0-9_-]+)', s)
    if m:
        return f'https://www.roblox.com/games/{MAIN_PLACE_ID}?privateServerLinkCode={m.group(1)}'
    m2 = re.search('/share(?:-links)?\\?[^#]*code=([A-Za-z0-9_-]+)', s)
    if m2:
        return f'https://www.roblox.com/share?code={m2.group(1)}&type=Server'
    return None

def shared_link(cfg: dict) -> str:
    if 'globalVipLink' in cfg:
        return str(cfg['globalVipLink'] or '')
    links = [a['vipLink'] for a in cfg.get('accounts', []) if not a.get('vipOwn') and normalize_vip_uri(a.get('vipLink'))]
    return max(links, key=links.count, default='')

def set_links(cfg: dict, acc: dict | None, change: dict):
    if change.get('globalVipLink') is not None:
        cfg['globalVipLink'] = change['globalVipLink']
        for a in cfg.get('accounts', []):
            if not a.get('vipOwn'):
                a['vipLink'] = change['globalVipLink']
    if change.get('vipLink') is not None and acc is not None:
        acc.pop('vipOwn', None)
        acc['vipLink'] = change['vipLink'] or shared_link(cfg)
        if change['vipLink']:
            acc['vipOwn'] = True

def link_end(link: str | None) -> str | None:
    uri = normalize_vip_uri(link)
    return (re.findall('code=([\\w-]+)', uri, re.I) or [uri])[-1][-4:] if uri else None

def resize_pkg_window(pkg: str, bounds: tuple[int, int, int, int], bring_front: bool=False) -> bool:
    task = clone_tasks().get(pkg)
    if not task:
        return False
    l, t, r, b = bounds
    res = run_root(f"am task resize {task['task']} {l} {t} {r} {b}")
    if bring_front:
        raise_clones(pkg, tasks={pkg: task})
    return res.returncode == 0

def tile_all(cfg: dict, count: int | None=None) -> dict:
    targets = cfg.get('accounts', [])[:count] if count else [a for a in cfg.get('accounts', []) if a.get('enabled')]
    tasks = clone_tasks()
    if FAR:
        raise_clones(*tasks, tasks=tasks)
        return {'ok': True, 'tiled': dict.fromkeys(tasks, True)}
    done = {}
    for pkg, (l, top, r, b) in places(cfg, targets).items():
        t = tasks.get(pkg)
        done[pkg] = bool(t) and run_root(f"am task resize {t['task']} {l} {top} {r} {b}").returncode == 0
    raise_clones(*done, tasks=tasks)
    return {'ok': True, 'tiled': done}

def back_in_place(tries: int=6, wait: float=0.7) -> bool:
    if FAR:
        return True
    cfg = load_config()
    place = places(cfg)
    w, h, _dpi = display(cfg)
    repaired = False
    raised_any = False
    for n in range(tries):
        if n:
            time.sleep(wait)
        tasks = clone_tasks()
        wrong = [p for p, at in place.items() if p in tasks and tuple(tasks[p]['bounds']) != at]
        hidden = [p for p in place if p in tasks and (not tasks[p]['visible'])]
        if not wrong and (not hidden):
            return True
        if wrong and n == 1 and (not repaired) and is_android():
            repaired = True
            if ensure_display(cfg):
                place = places(cfg)
                w, h, _dpi = display(cfg)
        full = [p for p in wrong if tuple(tasks[p]['bounds']) in ((0, 0, w, h), (0, 0, h, w)) and len(place) > 1]
        if full:
            raise_clones(*[p for p in tasks if p not in full], tasks=tasks)
            raise_clones(*full, tasks=tasks)
            raised_any = True
        else:
            if wrong:
                run_root('; '.join(('am task resize {} {} {} {} {} >/dev/null 2>&1'.format(tasks[p]['task'], *place[p]) for p in wrong)))
            if hidden or (wrong and (not raised_any)):
                raise_clones(*[p for p in place if p in tasks], tasks=tasks)
                raised_any = True
    return False

def _write_text_file(path: str, text: str):
    if FAR:
        far.write(path, text)
        return
    parent = os.path.dirname(path)
    try:
        os.makedirs(parent, exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(tmp, path)
    except PermissionError:
        import base64
        b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
        folder, new, old = (shlex.quote(p) for p in (parent, path + '.tmp', path))
        done = run_root(f"mkdir -p {folder} && echo '{b64}' | base64 -d > {new} && mv -f {new} {old} && echo written")
        if not done.stdout.strip().endswith('written'):
            raise OSError(f"{path} couldn't be written: {(done.stderr or done.stdout).strip()[-200:] or f'root ended with {done.returncode}'}")

def sync_autoexec(build: str | None=None) -> dict:
    source = os.path.join(REPO_DIR, 'autoexec', 'bss_loader.luau')
    with open(source, 'r', encoding='utf-8') as f:
        loader_txt = f.read()
    dst_loader = f'{DELTA_AUTOEXEC}/bss_loader.luau'
    _write_text_file(dst_loader, loader_txt)
    return {'ok': True, 'autoexec': dst_loader}

def launch_account(acc: dict, cfg: dict, total_tiles: int=0, restart: bool=False) -> dict:
    with HANDS:
        return _launch(acc, cfg, total_tiles, restart)

def _launch(acc: dict, cfg: dict, total_tiles: int, restart: bool) -> dict:
    pkg = acc['pkg']
    slot = int(acc['slot'])
    JOINED[pkg] = time.time()
    if restart:
        run_root(f'am force-stop {pkg}')
        time.sleep(0.8)
    vip = normalize_vip_uri(acc.get('vipLink'))
    go = f"am start{WINDOW} -a android.intent.action.VIEW -d {shlex.quote(vip or f'roblox://placeId={MAIN_PLACE_ID}')} -p {pkg}"
    if FAR:
        r = run_root(go)
        bad = 'Error:' in (r.stdout or '') + (r.stderr or '')
        return {'ok': r.returncode == 0 and (not bad), 'pkg': pkg, 'slot': slot, 'vip': bool(vip), **({'error': "android can't open roblox. is delta installed there?"} if bad else {})}
    on = [a for a in cfg.get('accounts', []) if a.get('enabled') and a['pkg'] != pkg] + [acc]
    bounds = places(cfg, on)[pkg] if len(on) >= total_tiles else tile_bounds(slot, total_tiles, *display(cfg))
    r = run_root(go)
    combined = (r.stdout or '') + '\n' + (r.stderr or '')
    if r.returncode != 0 or 'Error:' in combined:
        time.sleep(2.0)
        r = run_root(go)
        combined = (r.stdout or '') + '\n' + (r.stderr or '')
    if r.returncode != 0 or 'Error:' in combined:
        detail = hide(' '.join(combined.split()))[:140]
        return {'ok': False, 'pkg': pkg, 'slot': slot, 'vip': bool(vip), 'bounds': bounds, 'resized': False, 'error': f"android can't open {pkg}: {detail}" if detail else f"android can't open {pkg}. is that clone installed?"}
    resized = False
    for delay in (2.0, 1.5, 1.5):
        time.sleep(delay)
        resized = resize_pkg_window(pkg, bounds)
        if resized:
            time.sleep(1.0)
            resized = resize_pkg_window(pkg, bounds)
            break
    oom = boost_oom_protection([pkg], int(cfg.get('supervisor', {}).get('oom_score_adj', -500)))
    return {'ok': r.returncode == 0, 'pkg': pkg, 'slot': slot, 'vip': bool(vip), 'bounds': bounds, 'resized': resized, 'oom': oom}

def stop_account(pkg: str) -> bool:
    with HANDS:
        return run_root(f'am force-stop {pkg}').returncode == 0

def phone_time() -> float:
    return far.now() if FAR else time.time()

def read_json_safe(path: str) -> dict | None:
    if FAR:
        return far.read_json(path)
    try:
        if not os.path.isfile(path):
            return None
        for again in (True, False):
            with open(path, 'r', encoding='utf-8') as f:
                text = f.read()
            try:
                return json.loads(text)
            except ValueError:
                if again:
                    time.sleep(0.1)
        return None
    except PermissionError:
        r = run_root(f'cat {shlex.quote(path)} 2>/dev/null')
        if r.returncode == 0 and r.stdout.strip():
            try:
                return json.loads(r.stdout)
            except Exception:
                return None
        return None
    except Exception:
        return None

def read_dict(path: str) -> dict:
    got = read_json_safe(path)
    return got if isinstance(got, dict) else {}

def sub(d: dict, name: str) -> dict:
    return d[name] if isinstance(d.get(name), dict) else {}

def number(v) -> float:
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else 0.0

def write_studio_status(cfg: dict):
    now = phone_time()
    accounts_meta = [{'userId': acc.get('userId'), 'name': acc.get('name'), 'recoveryArmed': bool(acc.get('enabled'))} for acc in cfg.get('accounts', []) if acc.get('userId')]
    payload = {'utc': now, 'recording': True, 'keepAwake': True, 'backend': 'bss-android', 'version': __version__, 'accounts': accounts_meta}
    encoded = json.dumps(payload)
    for acc in cfg.get('accounts', []):
        if not acc.get('userId'):
            continue
        ws = account_workspace_dir(acc.get('userId'))
        _write_text_file(os.path.join(ws, 'studio-status.json'), encoded)
read_ram = procs.ram

def installed(pkg: str | None) -> bool | None:
    if not is_android():
        return None
    if FAR:
        return far.has_app(pkg)
    try:
        return bool(pkg) and bool(os.stat(f'/data/data/{pkg}'))
    except FileNotFoundError:
        return None if rights() == 'adb' else False
    except OSError:
        return None

def has_login(acc: dict) -> bool:
    return bool(acc.get('signedIn') or str(acc.get('cookie') or '').strip())
LOGIN_SITE = 'https://beeswarm67.sbs/'

def starter_asks(ws: str, playing: bool, pres: dict, p_age: float | None, now: float) -> tuple[dict, dict | None]:

    def kept(name: str) -> dict:
        return read_dict(os.path.join(ws, name))
    asked, said = (kept('consent-open.json') if playing else {}, kept('consent.json'))
    if isinstance(asked.get('text'), str) and asked['text'].strip() and (asked.get('version') is not None):
        if not (said.get('accepted') is True and said.get('version') == asked['version'] and (number(said.get('decidedAt')) >= number(asked.get('made')))):
            return ({'state': 'asks'}, {'version': asked['version'], 'text': asked['text'][:20000]})
    login, out = (kept('login.json'), kept('login-open.json'))
    link = str(out.get('link') or '')
    if link.startswith(LOGIN_SITE) and re.fullmatch('[!-~]{1,4000}', link) and (number(out.get('ends')) > now) and (number(out.get('made')) >= number(login.get('ok'))):
        return ({'state': 'waits', 'link': link, 'code': re.sub('[^A-Za-z0-9]', '', str(out.get('code') or ''))[:8].upper(), 'ends': int(number(out['ends']))}, None)
    if playing and p_age is not None and (p_age < 45) and (pres.get('asks') == 'login' or ('asks' not in pres and str(pres.get('doing') or '').startswith('waits for you: copy the link'))):
        return ({'state': 'none', 'window': True}, None)
    if login.get('key'):
        return ({'state': 'in', 'person': ' '.join(str(login.get('person') or '').split())[:60]}, None)
    return ({'state': 'none'}, None)

def answer_consent(acc: dict, row: dict, data: dict) -> dict:
    asked = row.get('consent')
    if not isinstance(data.get('yes'), bool):
        return {'ok': False, 'error': 'yes or no?'}
    if not asked or asked['version'] != data.get('version'):
        return {'ok': False, 'error': "that question isn't open any more"}
    _write_text_file(os.path.join(account_workspace_dir(acc.get('userId')), 'consent-answer.json'), json.dumps({'version': asked['version'], 'yes': data['yes'], 'at': int(phone_time())}))
    log(f"[order] recordings: {('yes' if data['yes'] else 'no')} for {acc.get('name')}, pressed on the pc page")
    return {'ok': True}

def want_login(acc: dict, row: dict) -> dict:
    if not row.get('process') or not acc.get('userId'):
        return {'ok': False, 'error': "the game of this account isn't open"}
    if time.monotonic() - WANTED.get(acc['pkg'], -99) < 10:
        return {'ok': False, 'error': 'it is on its way, give it a moment'}
    WANTED[acc['pkg']] = time.monotonic()
    _write_text_file(os.path.join(account_workspace_dir(acc['userId']), 'login-wanted.json'), json.dumps({'at': int(phone_time())}))
    return {'ok': True}
FRESH: dict[int, float] = {}

def recognise(cfg: dict, now: float) -> dict | None:
    if rights() != 'adb':
        return None
    free = [a for a in cfg.get('accounts', []) if FAR or (not a.get('userId') and a.get('pkg') in JOINED)]
    if not free:
        FRESH.clear()
        return None
    owned, alive = ({int(a['userId']) for a in cfg['accounts'] if a.get('userId') and (not FAR)}, {})
    try:
        folders = far.names(DELTA_WORKSPACE) if FAR else os.listdir(DELTA_WORKSPACE)
    except OSError:
        return None
    for uid in (int(m[1]) for m in map(re.compile('bss-public-([1-9]\\d{0,13})').fullmatch, folders) if m):
        pres = read_json_safe(os.path.join(account_workspace_dir(uid), 'presence.json')) if uid not in owned else None
        if isinstance(pres, dict) and pres.get('userId') == uid and isinstance(pres.get('utc'), (int, float)) and (-5 < now - pres['utc'] < 60):
            alive[uid] = pres
    for uid in set(FRESH) - set(alive):
        del FRESH[uid]
    for uid in alive:
        FRESH.setdefault(uid, now)
    open_ones = procs.running([a['pkg'] for a in free])
    free = [a for a in free if a['pkg'] in open_ones]
    if len(free) != 1 or len(alive) != 1:
        return None
    acc, (uid, pres) = (free[0], next(iter(alive.items())))
    if not FAR and FRESH[uid] <= JOINED[acc['pkg']] or uid in (acc.get('notThese') or []) or uid == acc.get('userId'):
        return None
    name = ' '.join(str(pres.get('name') or uid).split())[:40]

    def take(c: dict):
        mine = find_account(c, acc['pkg'])
        if mine.get('userId') == acc.get('userId'):
            mine.update(userId=uid, name=name, enabled=True, found=True)
            if not normalize_vip_uri(mine.get('vipLink')):
                mine['vipLink'] = shared_link(c)
    edit_config(take)
    log(f"[accounts] {name} plays in clone {acc['slot']}, so that slot is theirs now")
    return {'slot': acc['slot'], 'userId': uid, 'name': name}

def not_mine(acc: dict):
    wrong = acc.get('userId')
    acc.update(userId=None, name='', enabled=False, notThese=[*(acc.get('notThese') or []), wrong][-20:])
    acc.pop('found', None)

def collect_status(cfg: dict, slot: int | None=None) -> dict:
    ram = read_ram()
    wanted = [a for a in cfg.get('accounts', []) if slot is None or a.get('slot') == slot]
    try:
        proc_map = procs.running([a['pkg'] for a in wanted if a.get('pkg')])
    except procs.Away:
        proc_map = {}
    now = time.time()
    accounts_out = []
    for acc in wanted:
        ws = account_workspace_dir(acc.get('userId'))
        pres = read_dict(os.path.join(ws, 'presence.json'))
        agent = read_dict(os.path.join(ws, 'agent-state.json'))
        ctrl = read_dict(os.path.join(ws, 'control', 'state.json'))
        p_age = round(now - pres['utc'], 1) if number(pres.get('utc')) else None
        login, consent = starter_asks(ws, bool(proc_map.get(acc.get('pkg'))), pres, p_age, now) if acc.get('userId') else ({'state': 'none'}, None)
        story, econ = (sub(agent, 'story'), sub(agent, 'economy'))
        goal = sub(story, 'goal')
        eta, plan = (sub(goal, 'eta'), sub(goal, 'economyPlan'))
        missing = [{'item': m.get('item'), 'name': m.get('name'), 'have': m.get('have', 0), 'need': m.get('need', 0)} for m in (goal['missing'] if isinstance(goal.get('missing'), list) else []) if isinstance(m, dict) and number(m.get('need')) > 0][:6]
        accounts_out.append({'slot': acc.get('slot'), 'name': acc.get('name'), 'role': acc.get('role', 'alt'), 'userId': acc.get('userId'), 'pkg': acc.get('pkg'), 'enabled': acc.get('enabled', False), 'installed': installed(acc.get('pkg')), 'has_cookie': has_login(acc), 'logged_out': bool(logins.OUT.get(acc.get('pkg'))), 'found': bool(acc.get('found')), 'has_vip': bool(normalize_vip_uri(acc.get('vipLink'))), 'vip_end': link_end(acc.get('vipLink')), 'vip_own': bool(acc.get('vipOwn')), 'login': login, 'consent': consent, 'process': proc_map.get(acc.get('pkg')), 'needs_key': bool(proc_map.get(acc.get('pkg')) and NEEDS_KEY.get(acc.get('pkg'))), 'closes': bool(CLOSES.get(acc.get('pkg'))), 'asked': bool(proc_map.get(acc.get('pkg')) and ASKED.get(acc.get('pkg'))), 'covered': bool(proc_map.get(acc.get('pkg')) and acc.get('pkg') in BEHIND), 'presence_age_s': p_age, 'placeId': pres.get('placeId'), 'disconnected': pres.get('disconnected'), 'wrongPlace': pres.get('wrongPlace'), 'visiting': pres.get('visiting'), 'memoryMb': pres.get('memoryMb'), 'safe': pres.get('safe'), 'running': pres.get('running'), 'phase': pres.get('phase'), 'job': pres.get('job'), 'field': pres.get('field') or agent.get('field'), 'doing': agent.get('doing') or story.get('doing') or pres.get('doing'), 'why': agent.get('why') or story.get('why'), 'honey': agent.get('honey') or pres.get('honey'), 'honeyPerHour': econ.get('inflowPerHour') if number(econ.get('seconds')) >= 60 else None, 'goal': {'name': goal.get('name') or plan.get('goal'), 'line': goal.get('line'), 'nextLine': goal.get('nextLine'), 'hours': eta.get('hours'), 'have': goal.get('honeyHave', 0), 'need': goal.get('honeyNeed', 0), 'items': missing}, 'control_online': bool(ctrl)})
    return {'utc': int(now), 'version': __version__, 'public': True, 'vip_end': link_end(shared_link(cfg)), 'ram': ram, 'ram_summary': [f"ram {ram['total_mb'] - ram['free_mb']:,} of {ram['total_mb']:,} mb used, {ram['free_mb']:,} mb free"], 'accounts': accounts_out}
MEMORY_REJOIN_EVERY = 3600
SETTLE = 10
STEADY = 120
LOADING = 240
LEFT_WAIT = {'teleport': 180, 'elsewhere': 600}

def from_before(age: float | None, since: float | None) -> bool:
    return age is not None and since is not None and (age > since - SETTLE)

def left_how(pres: dict, gone: dict, now: float) -> str | None:
    if pres.get('teleporting'):
        return 'teleport'
    return {'285': 'teleport', '264': 'elsewhere', '273': 'elsewhere'}.get(str(pres.get('code') or _code(gone, now)))

def _code(gone: dict, now: float) -> str:
    at = gone.get('utc')
    return str(gone.get('code') or '') if isinstance(at, (int, float)) and now - 900 < at < now + 60 else ''

def rejoin_reason(pid: bool, pres: dict, age: float | None, up: float, rss_mb: float | None, needs_key: bool | None, silent_limit: float, mem_limit: float, since: float | None=None, loading: float | None=None, hold: bool=False) -> str | None:
    if not pid:
        return 'not_running'
    if since is not None:
        up = min(up, since)
        if from_before(age, since):
            age = None
    if age is not None and age < silent_limit:
        if pres.get('wrongPlace'):
            return 'trip_over'
        if pres.get('disconnected'):
            return None if hold else 'disconnected_or_wrong_place'
        if rss_mb and rss_mb > mem_limit and pres.get('safe', False) and (not pres.get('visiting')) and (since is None or since > MEMORY_REJOIN_EVERY):
            return f'memory_{int(rss_mb)}mb'
        return None
    if up < (loading or silent_limit) or needs_key or needs_key is None:
        return None
    return 'no_script_and_no_key_panel' if age is None else f'silent_{int(age)}s'

def in_words(reason: str, pres: dict, gone: dict, now: float) -> str:
    if reason == 'not_running':
        return f"the app is closed ({read_ram()['free_mb']} mb of ram free)"
    if reason == 'trip_over':
        return f"its trip to {pres['wrongPlace']} is over"
    if reason == 'disconnected_or_wrong_place':
        code = str(pres.get('code') or _code(gone, now))
        words = str(gone.get('message') or '')[:80] if code and code == _code(gone, now) else ''
        return 'disconnected' + (f" (error {code}{(': ' + words if words else '')})" if code else '')
    if reason == 'window_closed':
        return 'its window was closed'
    if reason == 'not_in_yet':
        return "it isn't in the game yet"
    if reason == 'left_while_hidden':
        return 'roblox left the game while its window was hidden'
    if reason == 'not_responding':
        return "android says the app isn't responding"
    if reason.startswith('memory_'):
        return f'the game uses {reason[7:-2]} mb'
    return 'neither the script nor the key panel showed up' if reason.startswith('no_script') else f"the script is {reason.replace('_', ' for ')}"

def why_again(reason: str, pres: dict, gone: dict, now: float) -> str:
    if reason == 'not_running':
        return 'the app was closed'
    if reason == 'trip_over':
        return f"its trip to {pres['wrongPlace']} was over"
    if reason == 'disconnected_or_wrong_place':
        return 'roblox disconnected it' + in_words(reason, pres, gone, now)[len('disconnected'):]
    if reason.startswith('memory_'):
        return f'the game had grown to {reason[7:-2]} mb'
    if reason.startswith('silent_'):
        return f'its script said nothing for {reason[7:-1]} s'
    return "its script didn't start" if reason.startswith('no_script') else "it wasn't in the game yet" if reason == 'not_in_yet' else in_words(reason, pres, gone, now)

def must_close(tries: int, script_alive: bool) -> bool:
    return tries >= (6 if script_alive else 2)

def trouble(pid: bool, pres: dict, age: float | None, needs_key: bool | None) -> str | None:
    if not pid:
        return 'the app is closed'
    if age is not None and age < 60:
        return 'disconnected' if pres.get('disconnected') else 'in the wrong place' if pres.get('wrongPlace') else None
    return 'waiting for a delta key' if needs_key else SILENT
SILENT = "the script isn't answering"

def still_signing_in(cfg: dict) -> list[dict]:
    return [a for a in cfg.get('accounts', []) if not a.get('enabled') and (not a.get('userId')) and (FAR or a.get('pkg') in JOINED)]

class WatchdogState:
    LOOK_EVERY = 10 if FAR else 30
    AT_ONCE, TIMES = (30, 4)
    SOON = (45, 75)
    MENU_FROM, MENU_LOOKS, MENU_LINKS = (7, 2, 3)
    TOUCHED = 30
    NUDGE_EVERY = 480
    STOOD_STILL = 300
    REST = 5
    RUN = f'{time.time_ns():x}'

    def __init__(self, busy_slot=lambda: None, stopwatch=time.monotonic):
        self.stopwatch = stopwatch
        self.clocks = (time.time(), stopwatch())
        self.last_rejoin: dict[str, float] = {}
        self.backoff_idx: dict[str, int] = {}
        self.delays = [10, 60, 60, 120, 300, 900]
        self.pids: dict[str, tuple[str, float]] = {}
        self.looked = 0.0
        self.key_panel: dict[str, bool | None] = {}
        self.busy_slot = busy_slot
        self.nudged: dict[str, float] = {}
        self.down: dict[str, str] = {}
        self.pres: dict[str, dict] = {}
        self.ahead: dict[str, tuple[float, float]] = {}
        self.may_be_silent: dict[str, float] = {}
        self.steady: dict[str, float] = {}
        self.waiting: dict[str, float] = {}
        self.gone_at: dict[str, float] = {}
        self.told: dict[str, str] = {}
        self.twice: dict[str, tuple[float, int]] = {}
        self.menu: dict[str, list[float]] = {}
        self.hung: str | None = None
        self.shut: dict[str, tuple[float, int]] = {}
        self.boot = ('', 0.0)
        self.why: dict[str, str] = {}
        self.deeds: list[dict] = []
        self.rests: float | None = None
        self.hidden_since: dict[str, float] = {}
        self.display_checked = 0.0
        self.front = Front(busy_slot, back_in_place, self.at_front, dedicated=False)

    def jumped(self) -> float:
        (at, ran), self.clocks = (self.clocks, (time.time(), self.stopwatch()))
        took = self.clocks[1] - ran
        by = self.clocks[0] - at - (took if took < self.STOOD_STILL else 5)
        return by if abs(by) > 5 else 0.0

    def move(self, by: float):
        for book in (self.last_rejoin, self.nudged, self.may_be_silent, self.steady, self.waiting, self.gone_at, JOINED, FRESH):
            for key in list(book):
                book[key] += by
        self.pids = {p: (pid, at + by) for p, (pid, at) in self.pids.items()}
        self.ahead = {p: (utc, at + by) for p, (utc, at) in self.ahead.items()}
        self.shut = {p: (at + by, times) for p, (at, times) in self.shut.items()}
        self.twice = {p: (at + by, times) for p, (at, times) in self.twice.items()}
        self.menu.clear()
        self.looked += by
        self.may_be_silent.update(dict.fromkeys(self.pids, time.time()))
        log(f"[watchdog] the clock went {abs(by):.0f} s {('on' if by > 0 else 'back')} at once, the games get a moment to say something")

    def note(self, acc: dict, state: str, what: str | None):
        if self.told.get(acc['pkg']) != state:
            self.told[acc['pkg']] = state
            if what:
                log(f"[watchdog] {acc.get('name') or 'clone ' + str(acc['slot'])}{what}")
                self.did(acc['slot'], what.lstrip(': '))

    def did(self, slot: int | None, what: str):
        n = self.deeds[-1]['n'] + 1 if self.deeds else 1
        self.deeds = [*self.deeds[-11:], {'n': n, 'at': time.monotonic(), 'slot': slot, 'what': hide(what)[:200]}]

    def at_front(self, text: str):
        log(text)
        self.did(None, text.removeprefix('[front] '))

    def tells(self) -> dict:
        now = time.monotonic()
        return {'every': self.REST, 'ago': None if self.rests is None else round(now - self.rests, 1), 'did': [{'id': f"{self.RUN}-{d['n']}", 'ago': int(now - d['at']), 'slot': d['slot'], 'what': d['what']} for d in self.deeds]}

    def back(self, pkg: str) -> dict | None:
        began, now = (self.waiting.get(pkg), time.time())
        return {'why': self.why.get(pkg, ''), 'ago': int(max(0, now - began)), 'try': max(1, self.backoff_idx.get(pkg, 1))} if began else None

    def said(self, acc: dict, now: float) -> tuple[dict, float | None]:
        pkg = acc['pkg']
        pres = read_dict(os.path.join(account_workspace_dir(acc.get('userId')), 'presence.json'))
        if number(pres.get('utc')):
            self.pres[pkg] = pres
        pres = self.pres.get(pkg, {})
        utc = pres.get('utc')
        if utc is None:
            return ({}, None)
        if utc <= now + 5:
            return (pres, max(0.0, now - utc))
        if self.ahead.get(pkg, (0, 0))[0] != utc:
            self.ahead[pkg] = (utc, now)
        return (pres, now - self.ahead[pkg][1])

    def look(self, pkgs: list[str]):
        now = time.time()
        if not pkgs:
            self.hung = None
        joins = FAR and any((now - self.sent(p) < self.SOON[1] for p in pkgs))
        if not pkgs or now - self.looked < (self.REST - 1 if joins else self.LOOK_EVERY):
            return
        self.looked = now
        tasks = clone_tasks()
        focus = run_root('dumpsys window | grep mCurrentFocus').stdout
        self.hung = not_responding(focus)
        ASKED.clear()
        if FAR and 'GrantPermissionsActivity' in focus:
            ASKED.update(dict.fromkeys(pkgs, True))
        pixels, width = screen()
        seen = {p: tasks[p] for p in pkgs if p in tasks and tasks[p]['visible']}
        panels = {p: find_panel(pixels, width, t['bounds']) for p, t in seen.items()}
        for p in pkgs:
            self.key_panel[p] = bool(panels[p]) if p in panels else None
            NEEDS_KEY[p] = bool(self.key_panel[p])
            if FAR:
                self.menu[p] = [*self.menu.get(p, []), now][-self.MENU_LOOKS:] if p in seen and in_menu(pixels, width, seen[p]['bounds']) else []
        self.nudge(panels, tasks)

    def nudge(self, panels: dict[str, dict | None], tasks: dict):
        now = time.time()
        due = [p for p, at in panels.items() if at and now - self.nudged.get(p, 0) >= self.NUDGE_EVERY]
        if due and nobody_there(run_root('dumpsys window | grep mCurrentFocus').stdout, tasks):
            for p in due:
                x, y = panels[p]['label']
                with HANDS:
                    run_root(f'input tap {x} {y}')
                self.nudged[p] = now

    def closes_at_once(self, pkg: str, pid: str, now: float) -> bool:
        began = JOINED.get(pkg)
        if began:
            counted, times = self.shut.get(pkg, (0.0, 0))
            if pid and now - began > self.AT_ONCE:
                self.shut[pkg] = (began, 0)
            elif not pid and began != counted and (4 < now - began < self.AT_ONCE + 15):
                self.shut[pkg] = (began, times + 1)
        CLOSES[pkg] = self.shut.get(pkg, (0, 0))[1] >= self.TIMES
        if not CLOSES[pkg]:
            self.boot = ('', 0.0)
        elif time.monotonic() - self.boot[1] > 30:
            was, boot = (self.boot[0], boot_id())
            self.boot = (was or boot, time.monotonic())
            if was and boot and (was != boot):
                self.shut.pop(pkg)
                CLOSES[pkg] = False
        return CLOSES[pkg]

    def sent(self, pkg: str) -> float:
        return max(self.last_rejoin.get(pkg, 0), JOINED.get(pkg, 0))

    def links(self, pkg: str) -> int:
        at, times = self.twice.get(pkg, (-1000000000.0, 0))
        return times if abs(self.sent(pkg) - at) < 5 else 0

    def once_more(self, pkg: str, since: float | None, up: float) -> bool:
        if not FAR or since is None:
            return False
        last, times = (self.sent(pkg), self.links(pkg))
        menu = [t for t in self.menu.get(pkg, []) if t - last >= self.MENU_FROM]
        if not (len(menu) >= self.MENU_LOOKS and times < self.MENU_LINKS) and (times or min(up, since) < self.SOON[0 if self.pids[pkg][1] <= last else 1]):
            return False
        idle = user_idle(run_root('dumpsys power | grep mLastUserActivityTime=').stdout or '')
        return idle is None or idle > self.TOUCHED

    def tick(self, cfg: dict):
        by = self.jumped()
        if by:
            self.move(by)
        try:
            write_studio_status(cfg)
        except OSError as e:
            log_seldom(f"[watchdog] can't write studio-status.json: {e.strerror or e}")
        try:
            if recognise(cfg, time.time()):
                cfg = load_config()
        except procs.Away:
            pass
        except Exception as e:
            log_seldom(f"[accounts] can't see who plays: {type(e).__name__}: {e}")
        sup = cfg.get('supervisor', {})
        silent_limit = float(sup.get('silent_seconds', 180))
        mem_limit = float(sup.get('memory_rejoin_mb', 2300))
        oom_adj = int(sup.get('oom_score_adj', -500))
        loading = float(sup.get('loading_seconds', LOADING))
        enabled = [a for a in cfg.get('accounts', []) if a.get('enabled')]
        others = [a['pkg'] for a in still_signing_in(cfg)]
        try:
            running = procs.running([a['pkg'] for a in enabled] + others)
        except procs.Away as e:
            log_seldom(f'[watchdog] {e}, so nothing is started or closed right now')
            self.down = {str(a.get('name') or 'the game'): f'{e}. is it open?' for a in enabled}
            return
        others = {p: running.pop(p, None) for p in others}
        self.front.pids = {p: r['pid'] for p, r in running.items()}
        self.front.keep_awake = bool(sup.get('keep_awake', True))
        if sup.get('all_cores', True) and root_env():
            for line in procs.open_cores(self.front.pids):
                log_seldom(f'[cores] {line}')
                self.front.sure = 0.0
        boost_oom_protection(list(running), oom_adj)
        now = time.time()
        seen, quiet = ({}, [])
        for acc in enabled:
            pkg = acc['pkg']
            pid = str(running.get(pkg, {}).get('pid', ''))
            if self.pids.get(pkg, (None, 0))[0] != pid:
                self.pids[pkg] = (pid, now)
                self.key_panel.pop(pkg, None)
            pres, age = self.said(acc, now)
            seen[pkg] = (pid, pres, age)
            if pid and (age is None or age >= 45 or (FAR and from_before(age, now - self.sent(pkg)))):
                quiet.append(pkg)
            else:
                NEEDS_KEY[pkg] = self.key_panel[pkg] = ASKED[pkg] = False
        quiet += [p for p, there in others.items() if there]
        if FAR:
            for pkg, pid in {**{p: s[0] for p, s in seen.items()}, **{p: str((r or {}).get('pid', '')) for p, r in others.items()}}.items():
                self.closes_at_once(pkg, pid, now)
        busy = self.busy_slot()
        if not FAR and is_android() and (busy is None) and enabled and (time.monotonic() - self.display_checked >= 60.0):
            self.display_checked = time.monotonic()
            try:
                if ensure_display(cfg):
                    log('[phone] display settings drifted, restored and re-tiling games')
                    self.did(None, 'restored display settings and tiled games')
                    back_in_place()
            except Exception as e:
                log_seldom(f'[phone] display check failed: {type(e).__name__}: {e}')
        try:
            if busy is None:
                self.look(quiet)
            else:
                self.key_panel.update(dict.fromkeys(quiet))
        except Exception as e:
            self.key_panel.update(dict.fromkeys(quiet))
            log_seldom(f"[watchdog] can't look at the screen: {type(e).__name__}: {e}")
        if not FAR and busy is None:
            stuck_hidden = []
            for p in quiet:
                if self.key_panel.get(p) is None:
                    first = self.hidden_since.setdefault(p, now)
                    if now - first >= 30.0:
                        stuck_hidden.append(p)
                else:
                    self.hidden_since.pop(p, None)
            for p in list(self.hidden_since):
                if p not in quiet:
                    self.hidden_since.pop(p, None)
            if stuck_hidden and HANDS.acquire(blocking=False):
                try:
                    back_in_place()
                    raise_clones(*stuck_hidden)
                finally:
                    HANDS.release()
        down = {}
        for acc in enabled:
            try:
                rss = running.get(acc['pkg'], {}).get('rss_mb')
                what = self.clone(acc, cfg, *seen[acc['pkg']], rss, busy, now, silent_limit, mem_limit, loading, len(enabled))
                if what:
                    down[str(acc.get('name') or f"clone {acc['slot']}")] = what
            except Exception as e:
                log_seldom(f"[watchdog] {acc.get('name')}: {type(e).__name__}: {e}")
        self.down = down

    def clone(self, acc: dict, cfg: dict, pid: str, pres: dict, age: float | None, rss: float | None, busy: int | None, now: float, silent_limit: float, mem_limit: float, loading: float, total_tiles: int) -> str | None:
        pkg, name = (acc['pkg'], str(acc.get('name') or f"clone {acc['slot']}"))
        if busy is not None and int(acc['slot']) == busy:
            self.may_be_silent[pkg] = now
            return None
        key = self.key_panel.get(pkg)
        if key or ASKED.get(pkg):
            self.may_be_silent[pkg] = now
        last = max(self.last_rejoin.get(pkg, 0), JOINED.get(pkg, 0)) or None
        since = now - last if last else None
        what = trouble(bool(pid), pres, age, key)
        gone, hold = ({}, False)
        if pid and age is not None and (age < silent_limit) and pres.get('disconnected') and (not from_before(age, since)):
            first = self.gone_at.setdefault(pkg, now)
            gone = read_dict(os.path.join(account_workspace_dir(acc.get('userId')), 'last-disconnect.json'))
            how = left_how(pres, gone, now)
            hold = not pres.get('wrongPlace') and now - first < LEFT_WAIT.get(how, 0)
            if hold and how == 'elsewhere':
                what = 'opened on another device'
                self.note(acc, 'elsewhere', f": the account was opened on another device, {('bluestacks' if FAR else 'the phone')} takes it back in {LEFT_WAIT[how] // 60} min")
            elif hold:
                self.note(acc, 'leaving', ' left for another place of the game, waiting for it to arrive')
        else:
            self.gone_at.pop(pkg, None)
        tries = self.backoff_idx.get(pkg, 0)
        if what == SILENT and tries >= 2:
            what += ', also after joining again. ' + ('look at its window: roblox may want somebody to sign in there, or an update, and that needs the newest delta' if FAR else 'when roblox wants an update there, it needs the newest delta')
        if not what and (not from_before(age, since)):
            self.steady.setdefault(pkg, now)
            began = self.waiting.pop(pkg, None)
            if began:
                log(f'[watchdog] {name} plays again, {now - began:.0f} s after that')
                self.did(acc['slot'], f'plays again, {now - began:.0f} s after that')
            self.note(acc, f"in {pres.get('visiting')}", f" is in {pres['visiting']}, left alone until that trip is over" if pres.get('visiting') else None)
            if now - self.steady[pkg] >= STEADY:
                self.backoff_idx[pkg] = 0
            elif tries >= 3:
                what = f'keeps losing the game, {tries} rejoins so far'
        else:
            self.steady.pop(pkg, None)
            if key:
                self.backoff_idx[pkg] = 0
                self.waiting.pop(pkg, None)
                self.note(acc, 'key', ' waits for a delta key')
        up = now - max(self.pids[pkg][1], self.may_be_silent.get(pkg, 0))
        eff_key = False if key is None and pkg in self.hidden_since and (now - self.hidden_since[pkg] >= loading + 60) else key
        reason = 'not_responding' if pid and self.hung == pkg else rejoin_reason(bool(pid), pres, age, up, rss, eff_key, silent_limit, mem_limit, since, loading, hold)
        if pid and (not reason) and (not key) and (not hold):
            mono = time.monotonic()
            reason = self.front.why(pkg, mono, None if age is None else mono - age, -1000000000.0 if since is None else mono - since)
        early = bool(pid and (not reason) and (key is False) and (not hold) and (not ASKED.get(pkg)) and (age is None or from_before(age, since)) and self.once_more(pkg, since, up))
        if early:
            reason = 'not_in_yet'
        if CLOSES.get(pkg):
            self.note(acc, 'closes', f': the game closed right after its start, {self.TIMES} times in a row. it stays closed until bluestacks was closed and opened again')
            return 'the game closes right after its start'
        if reason and logins.OUT.get(pkg):
            self.backoff_idx[pkg] = 0
            self.waiting.pop(pkg, None)
            self.note(acc, 'logged out', ": roblox ended its login, so it isn't opened again until somebody signs in")
            return "logged out of roblox, sign in again on the helper's page"
        if reason and (early or now - (last or 0) >= self.delays[min(tries, len(self.delays) - 1)]) and HANDS.acquire(blocking=False):
            try:
                if not self.still_wanted(acc) or self.busy_slot() == int(acc['slot']):
                    return None
                close = bool(pid) and (not early) and (must_close(tries, age is not None and age < silent_limit) or self.hung == pkg)
                times = self.links(pkg) + 1
                self.last_rejoin[pkg] = now
                if not early:
                    self.backoff_idx[pkg] = tries + 1
                self.waiting.setdefault(pkg, now)
                self.told.pop(pkg, None)
                if reason != 'trip_over' and (not reason.startswith('memory_')):
                    logins.suspect(pkg)
                log(f"[watchdog] {name}: {in_words(reason, pres, gone, now)}, {('closing the app and starting it' if close else 'joining again' if pid else 'starting it')}" + (f' (try {tries + 1})' if tries and (not early) else ''))
                self.why[pkg] = hide(why_again(reason, pres, gone, now))[:160]
                self.did(acc['slot'], f"{('closed and opened' if close else 'opened')} again, {self.why[pkg]}" + (f', try {tries + 1}' if tries and (not early) else ''))
                launch_res = launch_account(acc, cfg, total_tiles=total_tiles, restart=close)
                if early:
                    self.twice[pkg] = (self.sent(pkg), times)
                if not launch_res.get('ok'):
                    err = launch_res.get('error') or 'android refused to start it'
                    log(f'[watchdog] {name}: {err}')
                    self.did(acc['slot'], err[:160])
                    self.backoff_idx[pkg] = min(self.backoff_idx.get(pkg, 0), 1)
            finally:
                HANDS.release()
        return what

    @staticmethod
    def still_wanted(acc: dict) -> bool:
        try:
            fresh = find_account(load_config(), acc['pkg'])
        except (OSError, ValueError):
            return True
        return bool(fresh and fresh.get('enabled'))

def control(data: dict, cfg: dict) -> dict:
    act = data.get('action')
    if act == 'optimize':
        return apply_optimizations(cfg)
    if act == 'restore':
        _ready.clear()
        return restore()
    if act == 'awake':
        return keep_awake(data.get('on') is True)
    if act == 'sync_script':
        return sync_autoexec(None)
    if act == 'tile':
        return tile_all(cfg, int(data['count']) if data.get('count') else None)
    acc = find_account(cfg, data.get('account', ''))
    if not acc:
        return {'ok': False, 'error': 'account required'}
    if act not in ('launch', 'stop'):
        return {'ok': False, 'error': "the phone doesn't know that"}
    if FAR and act == 'launch' and (not data.get('force')) and (time.time() - JOINED.get(acc['pkg'], 0) < 20) and procs.running([acc['pkg']]):
        return {'ok': True, 'pkg': acc['pkg'], 'slot': acc['slot']}
    log(f"[order] {('stop' if act == 'stop' else 'restart' if data.get('force') else 'join')} {acc.get('name')}" + (f" ({data['by']})" if data.get('by') else ''))
    if act == 'launch' and installed(acc['pkg']) is False:
        return {'ok': False, 'error': "delta isn't installed there yet, set it up first" if FAR else f"clone {acc['slot']} isn't made yet: type bss update in termux on the phone"}
    if act == 'launch' and (not acc.get('userId')):
        first_start(cfg)
        note = 'in roblox tap quick log in, enter the code in the roblox app on your phone or pc, then open bee swarm there. the helper then sees by itself who it is' if rights() == 'adb' else f"nobody is signed in there. sign in on the phone, then type in termux: bss login {acc['slot']} --app"
        return {**launch_account(acc, cfg), 'note': note}
    if bool(acc.get('enabled')) != (act == 'launch'):
        acc['enabled'] = act == 'launch'
        edit_config(lambda c: find_account(c, acc['pkg']).update(enabled=act == 'launch'))
    if act == 'stop':
        JOINED.pop(acc['pkg'], None)
        return {'ok': stop_account(acc['pkg']), 'pkg': acc['pkg']}
    changed = first_start(cfg)
    enabled = [a for a in cfg.get('accounts', []) if a.get('enabled')]
    res = launch_account(acc, cfg, total_tiles=max(1, len(enabled)), restart=bool(data.get('force')))
    return {**res, 'changed': changed} if changed else res

def keep_awake(on: bool) -> dict:
    cfg = edit_config(lambda c: c.setdefault('supervisor', {}).update(keep_awake=on))
    if on:
        return {'ok': apply_optimizations(cfg)['ok']}
    restore(AWAKE)
    return {'ok': True}
_ready: list[bool] = []

def first_start(cfg: dict) -> list[str]:
    if _ready:
        return []
    res = apply_optimizations(cfg)
    sync_autoexec()
    if res['ok']:
        _ready.append(True)
    if res['changed']:
        log('[phone] changed: ' + ', '.join(res['changed']) + '. `bss restore` puts it back')
    return res['changed']

def start_key(keys: DeltaKeyJobs, data: dict) -> dict:
    kind = data.get('kind')
    try:
        slot = int(data.get('slot'))
    except (TypeError, ValueError):
        slot = 0
    if kind not in ('link', 'enter') or not 1 <= slot <= MAX_CLONES:
        return {'ok': False, 'error': 'pick a clone first'}
    return keys.start(kind, slot, str(data.get('key') or '').strip())

def account_change(data: dict) -> tuple[dict, str | None]:
    out = {}
    if data.get('name') is not None:
        out['name'] = ' '.join(str(data['name']).split())[:40]
    if data.get('role') is not None:
        out['role'] = str(data['role'])
        if not re.fullmatch('[\\w -]{1,20}', out['role']):
            return ({}, 'a role is one short word')
    if data.get('userId') is not None:
        if not re.fullmatch('\\d{1,14}', str(data['userId'])) or not int(data['userId']):
            return ({}, 'a user id is a number')
        out['userId'] = int(data['userId'])
    if data.get('enabled') is not None:
        if not isinstance(data['enabled'], bool):
            return ({}, 'enabled is true or false')
        out['enabled'] = data['enabled']
    for name in ('vipLink', 'globalVipLink'):
        if data.get(name) is not None:
            link = str(data[name]).strip()
            if link and (not normalize_vip_uri(link)):
                return ({}, "that isn't the link of a private server. it looks like https://www.roblox.com/share?code=...&type=Server")
            out[name] = link
    return (out, None)

def sign_in(acc: dict, cookie: str, keep_name: bool=False) -> dict:
    if FAR:
        return {'ok': False, 'error': "over adb nobody can be signed in from outside, sign in inside the game's own window"}
    cookie = clean_cookie(cookie)
    meta = validate_cookie(cookie)
    if not meta.get('ok'):
        return meta
    if installed(acc['pkg']) is False:
        return {'ok': False, 'error': f"clone {acc['slot']} isn't made yet: type bss update in termux on the phone"}
    change = {'signedIn': True, 'cookie': ''}
    if meta.get('userId'):
        change['userId'] = meta['userId']
    if meta.get('name') and (not keep_name):
        change['name'] = meta['name']
    if not normalize_vip_uri(acc.get('vipLink')):
        change['vipLink'] = shared_link(load_config())
    with HANDS:
        JOINED[acc['pkg']] = time.time()
        res = inject_cookie_to_clone(acc['pkg'], cookie, verify=False)
        if res.get('ok'):
            logins.signed(acc['pkg'])
    if res.get('ok'):
        edit_config(lambda c: find_account(c, acc['pkg']).update(change))
    return {'ok': res.get('ok', False), 'pkg': acc['pkg'], 'userId': meta.get('userId'), 'name': meta.get('name')}

def script_talks(acc: dict) -> bool:
    pres = read_dict(os.path.join(account_workspace_dir(acc.get('userId')), 'presence.json'))
    return number(pres.get('utc')) > time.time() - 60 and (not pres.get('disconnected'))

def run_server_and_watchdog(port: int=8775):

    def account_row(slot: int) -> dict | None:
        return next(iter(collect_status(load_config(), slot)['accounts']), None)

    def relaunch(slot: int, close: bool) -> dict:
        return control({'action': 'launch', 'account': str(slot), 'force': close, 'by': 'key entry'}, load_config())

    def pressed(data: dict, cfg: dict) -> dict:
        if data.get('action') in ('launch', 'stop'):
            acc = find_account(cfg, data.get('account', ''))
            if acc and keys.busy_slot() == int(acc['slot']):
                return {'ok': False, 'error': 'a key is being entered there, give it a moment'}
            if acc and delta.hold == int(acc['slot']):
                return {'ok': False, 'error': 'the new delta is being installed there, give it a moment'}
        return control(data, cfg)

    def prepare_for_key():
        if not FAR:
            ensure_display(load_config())
            back_in_place()
    keys = DeltaKeyJobs(account_row, relaunch, log, prepare=prepare_for_key)
    watchdog = WatchdogState(keys.busy_slot)
    alerts = Alerts()
    delta = Renew(load_config, lambda acc: watchdog.said(acc, time.time()), lambda acc: launch_account(acc, load_config()), alerts.tell, watchdog.did, keys.busy_slot, NEEDS_KEY.get, log)
    watchdog.busy_slot = lambda: delta.hold if keys.busy_slot() is None else keys.busy_slot()
    watchdog.front.needed = lambda: bool(delta.kept.get('needs'))

    def pings(data: dict) -> dict:
        if data.get('test'):
            return alerts.test()
        if not data:
            return alerts.info()
        res = alerts.save(data)
        return res
    first = {}
    try:
        first = edit_config(lambda c: None)
    except (OSError, ValueError) as e:
        log(f"[bss-android] accounts.json can't be used: {type(e).__name__}: {e}")

    class Handler(BaseHTTPRequestHandler):
        timeout = 60
        MOST = 256 * 1024

        def _allowed(self) -> bool:
            why = refuse(self.client_address, port, self.headers)
            if why:
                self._send(403, {'ok': False, 'error': why})
            return not why

        def _send(self, code: int, body: dict):
            raw = json.dumps(body).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            self._answer(self._get)

        def do_POST(self):
            self._answer(self._post)

        def _answer(self, run):
            try:
                run()
            except ConnectionError:
                pass
            except Exception as e:
                log_seldom(f"[page] {self.path.split('?')[0][:40]}: {type(e).__name__}: {e}")
                spoiled = isinstance(e, json.JSONDecodeError)
                try:
                    self._send(500, {'ok': False, 'error': f"accounts.json can't be read, line {e.lineno} is spoiled. {SPOILED}" if spoiled else hide(f'{type(e).__name__}: {e}')[:200]})
                except OSError:
                    pass

        def _get(self):
            if not self._allowed():
                return
            cfg = load_config()
            if self.path.startswith('/status'):
                st = {**collect_status(cfg), 'daemon': own_cost(), 'restart_phone': restart_first(), 'keep_awake': bool((cfg.get('supervisor') or {}).get('keep_awake', True)), 'rights': rights(), 'watch': watchdog.tells(), 'update': delta.info(), 'new_delta': itself(cfg)}
                if FAR:
                    st['android'] = procs.heard()
                for a in st['accounts']:
                    a['back'] = watchdog.back(a['pkg']) if a['enabled'] else None
                self._send(200, st)
            elif self.path.startswith('/load') and (not FAR):
                self._send(200, load.report([a['pkg'] for a in cfg.get('accounts', []) if a.get('pkg')]))
            elif self.path == '/key':
                self._send(200, keys.snapshot())
            elif self.path == '/alerts':
                self._send(200, alerts.info())
            elif self.path == '/screen.png':
                png = screen_png()
                if not png:
                    self._send(503, {'ok': False, 'error': 'no picture'})
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'image/png')
                self.send_header('Content-Length', str(len(png)))
                self.end_headers()
                self.wfile.write(png)
            elif self.path.startswith('/accounts'):
                rows = [{'slot': a.get('slot'), 'name': a.get('name'), 'role': a.get('role'), 'userId': a.get('userId'), 'pkg': a.get('pkg'), 'enabled': bool(a.get('enabled')), 'has_cookie': has_login(a), 'has_vip': bool(normalize_vip_uri(a.get('vipLink'))), 'vip_end': link_end(a.get('vipLink')), 'vip_own': bool(a.get('vipOwn'))} for a in cfg.get('accounts', [])]
                self._send(200, {'ok': True, 'vip_end': link_end(shared_link(cfg)), 'accounts': rows})
            else:
                eps = ['/status', '/accounts', '/login', '/consent', '/login-link', '/control', '/key', '/alerts', '/renew', '/screen.png']
                self._send(200, {'ok': True, 'service': 'bss-android', 'version': __version__, 'endpoints': eps})

        def _post(self):
            if not self._allowed():
                return
            cfg = load_config()
            length = self.headers.get('Content-Length') or '0'
            if not length.isdigit() or int(length) > self.MOST:
                self._send(413, {'ok': False, 'error': 'that is too much at once'})
                return
            try:
                data = json.loads(self.rfile.read(int(length)).decode('utf-8') or '{}')
            except ValueError:
                self._send(400, {'ok': False, 'error': 'that is no json'})
                return
            if not isinstance(data, dict):
                self._send(400, {'ok': False, 'error': 'that is no json object'})
                return
            if self.path == '/accounts':
                slot = data.get('slot')
                acc = find_account(cfg, slot) if slot is not None else None
                if not acc:
                    self._send(404, {'ok': False, 'error': 'account slot not found'})
                    return
                change, wrong = account_change(data)
                if wrong:
                    self._send(400, {'ok': False, 'error': wrong})
                    return
                if change.get('enabled') and (not (change.get('userId') or acc.get('userId'))):
                    self._send(400, {'ok': False, 'error': 'nobody is signed in there yet'})
                    return
                links = {k: change.pop(k) for k in ('vipLink', 'globalVipLink') if k in change}

                def change_accounts(c: dict):
                    mine = find_account(c, acc['pkg'])
                    if data.get('notMine') is True and mine.get('found'):
                        not_mine(mine)
                    mine.update(change)
                    set_links(c, mine, links)
                edit_config(change_accounts)
                self._send(200, {'ok': True, 'slot': acc.get('slot')})
            elif self.path == '/login':
                acc = find_account(cfg, data.get('account', ''))
                if not acc:
                    self._send(404, {'ok': False, 'error': 'account not found'})
                    return
                res = sign_in(acc, data.get('cookie'), bool(data.get('keepName')))
                self._send(200 if 'pkg' in res else 400, res)
            elif self.path in ('/consent', '/login-link'):
                acc = find_account(cfg, data.get('account', ''))
                row = account_row(acc['slot']) if acc else None
                if not row:
                    self._send(404, {'ok': False, 'error': 'account not found'})
                    return
                self._send(200, answer_consent(acc, row, data) if self.path == '/consent' else want_login(acc, row))
            elif self.path == '/key':
                self._send(200, start_key(keys, data))
            elif self.path == '/alerts':
                self._send(200, pings(data))
            elif self.path == '/renew':
                self._send(200, delta.order(data))
            elif self.path == '/control':
                self._send(200, pressed(data, cfg))
            else:
                self._send(404, {'ok': False, 'error': 'not found'})

    class Server(ThreadingHTTPServer):
        allow_reuse_address = os.name != 'nt'

        def handle_error(self, request, client_address):
            e = sys.exc_info()[1]
            log_seldom(f'[page] {type(e).__name__}: {e}')
    host = '127.0.0.1' if (first.get('supervisor') or {}).get('listen') != 'tailscale' else '0.0.0.0'
    try:
        srv = Server((host, port), Handler)
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        log(f'[bss-android] something answers on port {port} already, most likely another one of these')
        sys.exit(PORT_TAKEN)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    log(f'[bss-android] {__version__} answers on {host}:{port}')
    if root_env() or rights() == 'adb':
        watchdog.front.start(log_seldom)
    delta.start()
    try:
        if keys.phone.links_can_be_off():
            run_root(f'pm enable {CHROME_LINKS}')
    except OSError as e:
        log(f'[bss-android] {e}')
    threading.Thread(target=logins.watch, args=(has_login, script_talks, lambda pkg: JOINED.update({pkg: time.time()})), daemon=True).start()
    beat = [time.monotonic()]
    threading.Thread(target=dead_man, args=(beat,), daemon=True).start()
    cfg, tidy_at, warned = ({}, time.monotonic() + 300, -1000000000.0)
    try:
        while True:
            try:
                try:
                    cfg = load_config()
                except (OSError, ValueError) as e:
                    log_seldom(f"[bss-android] accounts.json can't be read ({type(e).__name__}), going on with the last one")
                watchdog.tick(cfg)
                for acc in cfg.get('accounts', []):
                    if acc.get('enabled') and watchdog.key_panel.get(acc['pkg']) and keys.again(int(acc['slot'])):
                        break
                alerts.tick(watchdog.down)
                if time.monotonic() >= tidy_at:
                    tidy_at = time.monotonic() + 3600
                    trouble_there = upkeep.hourly(cfg, log_seldom)
                    if trouble_there and time.monotonic() - warned > 6 * 3600:
                        warned = time.monotonic()
                        alerts.tell(trouble_there)
            except Exception as e:
                log_seldom(f'[watchdog] {type(e).__name__}: {e}')
            beat[0] = watchdog.rests = time.monotonic()
            time.sleep(watchdog.REST)
    except KeyboardInterrupt:
        srv.shutdown()

def dead_man(beat: list[float], limit: float=600, leave=os._exit):
    while time.monotonic() - beat[0] < limit:
        time.sleep(30)
    log(f'[bss-android] the watchdog has been stuck for {limit / 60:.0f} min, starting the daemon again')
    leave(1)

def own_cost() -> dict:
    t, up = (os.times(), max(1.0, time.monotonic() - STARTED))
    return {'up_s': int(up), 'cpu_pct': round(100 * (t.user + t.system + t.children_user + t.children_system) / up, 1)}
