import json
import os
import re
import signal
import sys
import time
from . import procs
from .common import account_workspace_dir, load_config
TICKS = 100
FIRST = ('RBX_Worker', 'FunctionMarshal')
LATER = ('FMOD', 'AudioTrack', 'AAudio')

def _stat(path: str) -> tuple[str, int, int] | None:
    try:
        text = procs._read(path)
        name, rest = (text[text.index('(') + 1:text.rindex(')')], text[text.rindex(')') + 2:].split())
        return (name, int(rest[11]) + int(rest[12]), int(rest[16]))
    except (OSError, ValueError, IndexError):
        return None

def _cores() -> dict[str, tuple[int, int]]:
    out = {}
    for line in procs._read(f'{procs.PROC}/stat').splitlines():
        if re.match('cpu\\d* ', line):
            n = [int(x) for x in line.split()[1:9]]
            out[line.split()[0]] = (sum(n), sum(n) - n[3] - n[4])
    return out

def _threads(pid: int) -> dict[str, tuple[str, int, int]]:
    try:
        tids = os.listdir(f'{procs.PROC}/{pid}/task')
    except OSError:
        return {}
    return {t: s for t in tids if (s := _stat(f'{procs.PROC}/{pid}/task/{t}/stat'))}

def _swapped() -> tuple[int, int]:
    try:
        kb = dict((line.split()[:2] for line in procs._read(f'{procs.PROC}/vmstat').splitlines() if line.startswith('pswp')))
        return (int(kb.get('pswpin', 0)), int(kb.get('pswpout', 0)))
    except (OSError, ValueError):
        return (0, 0)

def _snapshot(clones: dict[str, int]) -> dict:
    every = {}
    for pid in os.listdir(procs.PROC):
        if pid.isdigit() and (s := _stat(f'{procs.PROC}/{pid}/stat')):
            every[pid] = (procs._name(pid) or f'[{s[0]}]', s[1], s[2])
    return {'cores': _cores(), 'procs': every, 'threads': {p: _threads(pid) for p, pid in clones.items()}, 'swap': _swapped()}

def report(pkgs: list[str], seconds: float=5) -> dict:
    clones = procs.find(pkgs)
    a, t0 = (_snapshot(clones), time.monotonic())
    time.sleep(seconds)
    b, took = (_snapshot(clones), time.monotonic() - t0)
    share = lambda new, old: round((new - old) * 100 / TICKS / took, 1)
    used = [(share(n[1], a['procs'][p][1]), n[0], n[2]) for p, n in b['procs'].items() if p in a['procs']]
    busy = {c: round(100 * (n[1] - a['cores'][c][1]) / max(1, n[0] - a['cores'][c][0])) for c, n in b['cores'].items() if c in a['cores']}
    out = {'seconds': round(took, 1), 'cores_busy_pct': {c: v for c, v in busy.items() if c != 'cpu'}, 'busy': busy.get('cpu', 0) * max(1, len(busy) - 1), 'seen_here': round(sum((u[0] for u in used))), 'programs': [{'name': n, 'pct': u, 'nice': nice} for u, n, nice in sorted(used, reverse=True)[:15]], 'swap_pages_per_s': [round((y - x) / took) for x, y in zip(a['swap'], b['swap'])], 'cpusets': {g or 'all': procs._cpus(g) for g in ('', 'foreground', 'top-app', 'background', 'system-background', 'restricted')}, 'clones': {}}
    for pkg, pid in clones.items():
        kinds = {}
        for tid, (name, ticks, nice) in b['threads'][pkg].items():
            if tid in a['threads'][pkg]:
                k = kinds.setdefault(re.sub('[\\d:#._-]+$', '', name) or name, {'threads': 0, 'pct': 0.0, 'nice': set()})
                k['threads'], k['pct'] = (k['threads'] + 1, k['pct'] + share(ticks, a['threads'][pkg][tid][1]))
                k['nice'].add(nice)
        try:
            group = procs._read(f'{procs.PROC}/{pid}/cpuset').strip()
        except OSError:
            group = None
        out['clones'][pkg] = {'cpuset': group, 'threads': [{'name': n, 'count': k['threads'], 'pct': round(k['pct'], 1), 'nice': sorted(k['nice'])} for n, k in sorted(kinds.items(), key=lambda x: -x[1]['pct'])[:12]]}
    return out

def frames(cfg: dict) -> dict[str, float]:
    out = {}
    for acc in cfg.get('accounts', []):
        for file, field in (('presence.json', 'fps'), ('agent-state.json', 'framesPerSecond')):
            try:
                m = re.search(f'"{field}":([\\d.]+)', procs._read(os.path.join(account_workspace_dir(acc.get('userId')), file)))
            except OSError:
                continue
            if m:
                out[str(acc.get('name'))] = float(m.group(1))
                break
    return out

def renice(pids: list[int], set_nice=None) -> dict[int, int]:
    set_nice = set_nice or (lambda tid, n: os.setpriority(os.PRIO_PROCESS, tid, n))
    had = {}
    for pid in pids:
        for tid, (name, _ticks, nice) in _threads(pid).items():
            want = -8 if name.startswith(FIRST) else 10 if name.startswith(LATER) else None
            if want is not None and want != nice:
                try:
                    set_nice(int(tid), want)
                    had[int(tid)] = nice
                except OSError:
                    pass
    return had

def put_back(had: dict[int, int], set_nice=None):
    set_nice = set_nice or (lambda tid, n: os.setpriority(os.PRIO_PROCESS, tid, n))
    for tid, nice in had.items():
        try:
            set_nice(tid, nice)
        except OSError:
            pass

def trial(slot: int | None, part: int=180):
    cfg = load_config()
    pkgs = [a['pkg'] for a in cfg['accounts'] if a.get('enabled') and slot in (None, a.get('slot'))]
    had = {}
    try:
        for on in (False, True, False, True):
            had = renice(list(procs.find(pkgs).values())) if on else had
            time.sleep(45)
            rows = []
            while len(rows) * 5 < part - 45:
                rows.append(frames(cfg))
                time.sleep(5)
            means = {n: round(sum((r[n] for r in rows if n in r)) / sum((n in r for r in rows)), 1) for n in rows[-1]}
            print('game first' if on else 'as it was ', means, 'sum', round(sum(means.values()), 1), f'({len(had)} threads changed)' if on else '', flush=True)
            if on:
                put_back(had)
                had = {}
    finally:
        put_back(had)
if __name__ == '__main__':
    if sys.argv[1:2] == ['try']:
        for name in ('SIGHUP', 'SIGTERM'):
            if hasattr(signal, name):
                signal.signal(getattr(signal, name), lambda *_: sys.exit(1))
        trial(int(sys.argv[2]) if len(sys.argv) > 2 else None)
    else:
        print(json.dumps(report([a['pkg'] for a in load_config().get('accounts', []) if a.get('pkg')]), indent=1))
