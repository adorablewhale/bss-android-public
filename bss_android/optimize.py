import base64
import json
import os
import re
import time
from . import far, procs
from .common import DATA_DIR, DELTA_DIR, FAR, MAX_CLONES, PUBLIC_BUILD, rights, root_env, run_root, write_private
from .delta_key import CHROME_LINKS, DeltaPhone
DELTA_CONFIG_PATH = f'{DELTA_DIR}/Internals/Settings/.deltaconfig.json'
BEFORE_PATH = os.path.join(DATA_DIR, 'phone-before.json')
TAILSCALE_PKG = 'com.tailscale.ipn'
DEFAULT_DELTA_CONFIG = {'FocusBlur': True, 'ScriptImages': True, 'FPSCap': '60', 'SelectedUI': 'OLD', 'AntiAFK': False, 'ConsoleRedirection': True, 'ShowStats': True, 'AutoExecute': True, 'Sidebar': True, 'Theme': 'Default', 'LocaleId': 'en'}
WINDOWS = (('global', 'enable_freeform_support', '1'), ('global', 'force_resizable_activities', '1'))
CALM = (('global', 'window_animation_scale', '0'), ('global', 'transition_animation_scale', '0'), ('global', 'animator_duration_scale', '0'))
AWAKE = (('global', 'stay_on_while_plugged_in', '7'), ('system', 'screen_off_timeout', '2147483647'))
UPRIGHT = (('system', 'accelerometer_rotation', '0'), ('system', 'user_rotation', '0'))
MEMORY = (('swappiness', '100'), ('vfs_cache_pressure', '150'))
SAID = {WINDOWS: 'apps may open in windows', CALM: "android's animations are off", AWAKE: 'the screen stays on', UPRIGHT: "the screen doesn't turn"}
_display: list = [0.0, None]

def parse_display(text: str) -> tuple[int, int, int] | None:
    size = re.findall('size: (\\d+)x(\\d+)', text or '')
    dpi = re.findall('density: (\\d+)', text or '')
    return (int(size[-1][0]), int(size[-1][1]), int(dpi[-1]) if dpi else 320) if size else None

def display(cfg: dict, fresh: bool=False) -> tuple[int, int, int]:
    want = cfg.get('display') or {}
    if want.get('width') and want.get('height'):
        return (int(want['width']), int(want['height']), int(want.get('density') or 200))
    if fresh or _display[1] is None or time.monotonic() - _display[0] > 600:
        _display[:] = (time.monotonic(), parse_display(run_root('wm size; wm density').stdout) or _display[1])
    return _display[1] or (720, 1280, 200)

def room_for(ram_mb: int | None) -> int | None:
    return max(1, min(MAX_CLONES, (ram_mb - 1500) // 1600)) if ram_mb else None

def wanted(cfg: dict) -> list[tuple]:
    disp, sup = (cfg.get('display') or {}, cfg.get('supervisor') or {})
    return [WINDOWS] + ([CALM] if disp.get('animations_off', True) else []) + ([AWAKE] if sup.get('keep_awake', True) else []) + ([UPRIGHT] if disp.get('rotation_lock', True) else [])

def _write_root_json(path: str, data: dict, mode: str='644') -> bool:
    text = json.dumps(data, indent=2) + '\n'
    parent = os.path.dirname(path)
    if FAR:
        return far.write(path, text)
    try:
        os.makedirs(parent, exist_ok=True)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
            f.write(text)
        os.replace(tmp, path)
        try:
            os.chmod(path, int(mode, 8))
        except OSError:
            pass
        return True
    except OSError:
        b64 = base64.b64encode(text.encode('utf-8')).decode('ascii')
        r = run_root(f"mkdir -p '{parent}' && echo '{b64}' | base64 -d > '{path}.tmp' && mv -f '{path}.tmp' '{path}' && chmod {mode} '{path}'")
        return r.returncode == 0

def ensure_delta_config(path: str=DELTA_CONFIG_PATH) -> dict:
    cur = {}
    try:
        with open(path, 'r', encoding='utf-8') as f:
            cur = json.load(f)
    except (OSError, ValueError):
        r = run_root(f"cat '{path}' 2>/dev/null")
        if r.returncode == 0 and r.stdout.strip():
            try:
                cur = json.loads(r.stdout)
            except ValueError:
                cur = {}
    if not isinstance(cur, dict):
        cur = {}
    merged = dict(DEFAULT_DELTA_CONFIG)
    merged.update(cur)
    merged['AutoExecute'] = True
    merged['SelectedUI'] = 'OLD'
    ok = _write_root_json(path, merged, mode='660')
    return {'ok': ok, 'path': path, 'autoExecute': merged['AutoExecute'], 'selectedUI': merged['SelectedUI']}

def look_at_phone() -> dict:
    out = run_root('; '.join(['wm size', 'wm density'] + [f'echo vm/{n}=$(cat /proc/sys/vm/{n} 2>/dev/null)' for n, _v in MEMORY] + [f"echo '[{t}]'; settings list {t}" for t in ('global', 'system')])).stdout or ''
    now, table, lines = ({'is': parse_display(out)}, '', {})
    for line in map(str.strip, out.splitlines()):
        name, eq, value = line.partition('=')
        if re.fullmatch('\\[\\w+\\]', line):
            table = line[1:-1]
        elif eq and (table or name.startswith('vm/')):
            lines[f'{table}/{name}' if table else name] = value
    tables = {n.split('/')[0] for n in lines}
    now.update({f'{t}/{n}': lines.get(f'{t}/{n}', 'null') for group in SAID for t, n, _v in group if t in tables})
    now.update({f'vm/{n}': lines[f'vm/{n}'] for n, _v in MEMORY if lines.get(f'vm/{n}')})
    if now['is']:
        for name in ('size', 'density'):
            m = re.search(f'Override {name}: (\\S+)', out)
            now[f'wm/{name}'] = m.group(1) if m else 'reset'
    return now

def _before() -> dict:
    try:
        with open(BEFORE_PATH, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}

def boot_id() -> str:
    path = '/proc/sys/kernel/random/boot_id'
    try:
        with open(path, encoding='ascii') as f:
            return f.read().strip()
    except OSError:
        return (run_root(f'cat {path}').stdout or '').strip()
_built_in: list[bool] = []

def windows_built_in() -> bool:
    if not _built_in:
        r = run_root('pm list features')
        if 'feature:' not in (r.stdout or ''):
            return False
        _built_in.append('android.software.freeform_window_management' in r.stdout)
    return _built_in[0]

def restart_first() -> bool:
    at = _before().get('windows_since')
    return bool(at) and at == boot_id() and (not windows_built_in())

def apply_optimizations(cfg: dict) -> dict:
    if FAR:
        done = ensure_delta_config()
        return {'ok': done['ok'], 'changed': [], 'restart_phone': False, 'deltaConfig': done, 'stderr': ''}
    now, was = (look_at_phone(), _before())
    known = len(was)
    cmds, changed = ([], [])

    def keep(name: str, new: str) -> bool:
        if now.get(name) in (None, '', new):
            return False
        was.setdefault(name, now[name])
        return True
    disp = cfg.get('display') or {}
    if disp.get('width') and disp.get('height'):
        w, h, dpi = display({'display': {'width': 720, 'height': 1280, **disp}})
        cmds += [f'wm size {w}x{h}', f'wm density {dpi}']
        if now['is'] and now['is'] != (w, h, dpi):
            keep('wm/size', f'{w}x{h}')
            keep('wm/density', str(dpi))
            changed.append(f'the screen is {w}x{h} at {dpi} dpi')
    for group in wanted(cfg):
        cmds += [f'settings put {t} {n} {v}' for t, n, v in group if now.get(f'{t}/{n}') != v]
        if any([keep(f'{t}/{n}', v) for t, n, v in group]):
            changed.append(SAID[group])
            if group is WINDOWS:
                was['windows_since'] = boot_id()
    for n, v in MEMORY:
        cmds.append(f'sysctl -w vm.{n}={v} >/dev/null 2>&1 || true')
        keep(f'vm/{n}', v)
    if len(was) > known:
        write_private(BEFORE_PATH, json.dumps(was, indent=2) + '\n')
    res = run_root('; '.join(cmds or ['true']))
    ts_res = ensure_tailscale_autostart()
    if ts_res.get('changed'):
        changed.append('tailscale starts on boot')
    delta_res = ensure_delta_config()
    w, h, dpi = display(cfg, fresh=True)
    return {'ok': res.returncode == 0 and delta_res['ok'], 'display': f'{w}x{h}@{dpi}dpi', 'changed': changed, 'restart_phone': restart_first(), 'deltaConfig': delta_res, 'tailscale': ts_res, 'stderr': res.stderr.strip()}

def ensure_tailscale_autostart(root=None) -> dict:
    if FAR:
        return {'ok': True, 'installed': False, 'changed': False}
    root = root or run_root
    pkg = root(f'pm path {TAILSCALE_PKG} 2>/dev/null').stdout or ''
    if 'package:' not in pkg:
        return {'ok': True, 'installed': False, 'changed': False}
    cur_app = (root('settings get secure always_on_vpn_app 2>/dev/null').stdout or '').strip() or 'null'
    cur_lock = (root('settings get secure always_on_vpn_lockdown 2>/dev/null').stdout or '').strip() or 'null'
    if cur_app not in ('null', '', TAILSCALE_PKG):
        return {'ok': True, 'installed': True, 'changed': False, 'skipped': f'another always-on vpn is set ({cur_app})'}
    was = _before()
    known = len(was)
    cmds = []
    changed = False
    if cur_app != TAILSCALE_PKG:
        was.setdefault('secure/always_on_vpn_app', cur_app)
        cmds.append(f'settings put secure always_on_vpn_app {TAILSCALE_PKG}')
        changed = True
    if cur_lock != '0':
        was.setdefault('secure/always_on_vpn_lockdown', cur_lock)
        cmds.append('settings put secure always_on_vpn_lockdown 0')
        changed = True
    cmds.extend([f'dumpsys deviceidle whitelist +{TAILSCALE_PKG} >/dev/null 2>&1 || true', f'cmd appops set {TAILSCALE_PKG} RUN_IN_BACKGROUND allow >/dev/null 2>&1 || true', f'cmd appops set {TAILSCALE_PKG} RUN_ANY_IN_BACKGROUND allow >/dev/null 2>&1 || true'])
    if len(was) > known:
        write_private(BEFORE_PATH, json.dumps(was, indent=2) + '\n')
    res = root('; '.join(cmds))
    return {'ok': res.returncode == 0, 'installed': True, 'changed': changed}

def restore(only: tuple | None=None) -> dict:
    was = _before()
    names = [f'{t}/{n}' for t, n, _v in only] if only else list(was)
    cmds = []
    for name in names:
        table, _, n = name.partition('/')
        old = was.pop(name, None)
        if old is None:
            continue
        old = str(old)
        if table in ('global', 'system', 'secure') and old == 'null':
            cmds.append(f'settings delete {table} {n}')
        elif table in ('global', 'system', 'secure') and re.fullmatch('[\\w.\\-]+', old):
            cmds.append(f'settings put {table} {n} {old}')
        elif table == 'wm' and re.fullmatch('reset|\\d+(x\\d+)?', old):
            cmds.append(f'wm {n} {old}')
        elif table == 'vm' and old.isdigit():
            cmds.append(f'sysctl -w vm.{n}={old} >/dev/null 2>&1 || true')
    if not cmds:
        return {'ok': False, 'error': 'nothing to put back: bss has changed no setting of this phone, or they are back already'}
    if not only and DeltaPhone().links_can_be_off():
        cmds.append(f'pm enable {CHROME_LINKS} >/dev/null 2>&1 || true')
    res = run_root('; '.join(cmds))
    if res.returncode == 0 and only:
        write_private(BEFORE_PATH, json.dumps(was, indent=2) + '\n')
    elif res.returncode == 0:
        os.remove(BEFORE_PATH)
    display({}, fresh=True)
    return {'ok': res.returncode == 0, 'error': None if res.returncode == 0 else (res.stderr or '').strip()[:200]}

def boost_oom_protection(pkgs: list[str], adj: int=-500) -> dict[str, int]:
    if root_env():
        return procs.guard(procs.find(pkgs), adj)
    if rights() != 'root':
        return {}
    pids = procs.find(pkgs)
    for pid in pids.values():
        run_root(f'echo {int(adj)} > /proc/{pid}/oom_score_adj')
    return {f'{pkg}:{pid}': int(adj) for pkg, pid in pids.items()}
