import json
import os
import shutil
from . import far
from .common import DELTA_WORKSPACE, FAR, account_workspace_dir
LOW_DISK_GB = 3.0
SLACK_MB = 150
MB = 1024 * 1024

def keep_mb(folder: str) -> float:
    try:
        if FAR:
            kept = far.read_json(f'{folder}/settings.json') or {}
        else:
            with open(os.path.join(folder, 'settings.json'), 'r', encoding='utf-8') as f:
                kept = json.load(f)
        return float((kept.get('recording') or {}).get('keepMB') or 300)
    except (OSError, ValueError, TypeError, AttributeError):
        return 300.0

def recordings_mb(folder: str) -> float:
    if FAR:
        return far.size_mb(folder, 'telemetry', 'sessions')
    total = 0
    for sub in ('telemetry', 'sessions'):
        try:
            total += sum((e.stat().st_size for e in os.scandir(os.path.join(folder, sub)) if e.name.endswith('.jsonl')))
        except OSError:
            pass
    return total / MB

def free_gb(path: str=DELTA_WORKSPACE) -> float | None:
    if FAR:
        return far.free_gb(path)
    try:
        return shutil.disk_usage(path).free / 1024 ** 3
    except OSError:
        return None

def hourly(cfg: dict, log) -> str | None:
    sizes = {}
    for acc in cfg.get('accounts', []):
        if acc.get('userId'):
            folder = account_workspace_dir(acc['userId'])
            name, mb = (str(acc.get('name')), recordings_mb(folder))
            sizes[name] = mb
            if mb > keep_mb(folder) + SLACK_MB:
                log(f'[disk] {name}: {mb:.0f} mb of recordings, its script should keep {keep_mb(folder):.0f}')
    free = free_gb()
    if free is None or free >= LOW_DISK_GB:
        return None
    held = ', '.join((f'{n} {mb:.0f} mb' for n, mb in sorted(sizes.items(), key=lambda x: -x[1])))
    log(f"[disk] only {free:.1f} gb free. recordings: {held or 'none'}")
    return f"the disk of {('bluestacks' if FAR else 'the phone')} is nearly full: {free:.1f} gb left. the games can't save when it is. recordings: {held or 'none'}"
