import ctypes
import os
import time
from . import far
from .common import FAR, root_env, run_root

class Away(OSError):
    pass
PROC = '/proc'
CPUSET = '/dev/cpuset'
_known: dict[str, int] = {}
_said: list = [-99.0, '']
_took: list = [0.0]

def _read(path: str) -> str:
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        return f.read()

def _name(pid) -> str:
    try:
        return _read(f'{PROC}/{pid}/cmdline').split('\x00', 1)[0]
    except OSError:
        return ''

def find(pkgs: list[str], direct: bool | None=None) -> dict[str, int]:
    if not (bool(root_env()) if direct is None else direct):
        return {p: v[0] for p, v in _from_ps(pkgs).items()}
    out = {p: pid for p in pkgs if (pid := _known.get(p)) and _name(pid) == p}
    if len(out) < len(pkgs):
        for pid in os.listdir(PROC):
            if pid.isdigit() and (name := _name(pid)) in pkgs:
                out.setdefault(name, int(pid))
    for p in pkgs:
        _known.pop(p, None)
    _known.update(out)
    return out

def _ps() -> str:
    if FAR and time.monotonic() - _said[0] < 1:
        return _said[1]
    began = time.monotonic()
    said = run_root('ps -A -o PID,RSS,NAME').stdout or ''
    if FAR and (not said.strip()):
        raise Away('bluestacks gives no answer')
    _said[:], _took[:] = ((time.monotonic(), said), [time.monotonic() - began])
    return said

def heard() -> dict | None:
    ago = time.monotonic() - _said[0]
    return {'ago': round(ago, 1), 'ms': int(_took[0] * 1000)} if _said[1] else None

def _from_ps(pkgs: list[str]) -> dict[str, tuple[int, float]]:
    out = {}
    for line in _ps().splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[0].isdigit() and parts[1].isdigit() and (parts[2] in pkgs):
            out.setdefault(parts[2], (int(parts[0]), int(parts[1]) / 1024))
    return out

def running(pkgs: list[str]) -> dict[str, dict]:
    if not root_env():
        return {p: {'pid': pid, 'rss_mb': round(mb, 1)} for p, (pid, mb) in _from_ps(pkgs).items()}
    return {p: {'pid': pid, 'rss_mb': round(rss_mb(pid) or 0, 1)} for p, pid in find(pkgs).items()}

def rss_mb(pid: int) -> float | None:
    try:
        for line in _read(f'{PROC}/{pid}/status').splitlines():
            if line.startswith('VmRSS:'):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None

def guard(pids: dict[str, int], adj: int) -> dict[str, int]:
    out = {}
    for pkg, pid in pids.items():
        path = f'{PROC}/{pid}/oom_score_adj'
        try:
            if _read(path).strip() != str(int(adj)):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(str(int(adj)))
            out[f'{pkg}:{pid}'] = int(adj)
        except OSError:
            pass
    return out

def group(pid: int) -> str | None:
    if FAR:
        return None
    try:
        return _read(f'{PROC}/{pid}/cpuset').strip()
    except OSError:
        return None

def _cpus_file(group: str) -> str | None:
    for name in ('cpuset.cpus', 'cpus'):
        path = f"{CPUSET}/{group.strip('/')}/{name}".replace('//', '/')
        if os.path.exists(path):
            return path
    return None

def _cpus(group: str) -> str | None:
    path = _cpus_file(group)
    try:
        return _read(path).strip() if path else None
    except OSError:
        return None

def open_cores(pids: dict[str, int]) -> list[str]:
    whole = _cpus('')
    if not whole:
        return []
    done = []
    for group in ('foreground', 'top-app'):
        now = _cpus(group)
        if now and now != whole:
            try:
                with open(_cpus_file(group), 'w', encoding='utf-8') as f:
                    f.write(whole)
            except OSError as e:
                done.append(f'{group} stays at cores {now}: {type(e).__name__}')
                continue
            got = _cpus(group)
            done.append(f'{group}: cores {now} -> {got}' if got == whole else f"{group} stays at cores {got}, it doesn't take {whole}")
    for pkg, pid in pids.items():
        try:
            group = _read(f'{PROC}/{pid}/cpuset').strip()
            if (_cpus(group) or whole) == whole:
                continue
            with open(f'{CPUSET}/foreground/cgroup.procs', 'w', encoding='utf-8') as f:
                f.write(str(pid))
            done.append(f'{pkg}: out of {group} (cores {_cpus(group)}) into /foreground')
        except OSError as e:
            done.append(f"{pkg} can't be moved: {type(e).__name__}")
    return done

class _SysInfo(ctypes.Structure):
    _fields_ = [('uptime', ctypes.c_long), ('loads', ctypes.c_ulong * 3), *((n, ctypes.c_ulong) for n in ('total', 'free', 'shared', 'buffer', 'swap', 'swap_free')), ('procs', ctypes.c_ushort), ('pad', ctypes.c_ushort), ('high', ctypes.c_ulong), ('high_free', ctypes.c_ulong), ('unit', ctypes.c_uint)]

def kernel_total_mb() -> int | None:
    try:
        s = _SysInfo()
        return s.total * (s.unit or 1) >> 20 if ctypes.CDLL(None).sysinfo(ctypes.byref(s)) == 0 else None
    except (OSError, AttributeError, TypeError):
        return None

def ram() -> dict:

    def table(name: str) -> dict:
        try:
            return {p[0].rstrip(':'): int(p[1]) for line in (far.proc(name) if FAR else _read(f'{PROC}/{name}')).splitlines() if len((p := line.split())) >= 2 and p[1].isdigit()}
        except OSError:
            return {}
    said = table('meminfo')
    total, free = (said.get('MemTotal', 0) // 1024, said.get('MemAvailable', 0) // 1024)
    real = None if FAR else kernel_total_mb()
    if real and abs(real - total) > 256:
        v, page = (table('vmstat'), os.sysconf('SC_PAGE_SIZE'))
        free = sum((v.get(k, 0) for k in ('nr_free_pages', 'nr_active_file', 'nr_inactive_file', 'nr_slab_reclaimable'))) * page >> 20
        total = real
    return {'total_mb': total, 'free_mb': free}
