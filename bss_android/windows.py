import re
import struct
import subprocess
import threading
from .common import FAR, is_android, root_command, run_root
HANDS = threading.RLock()
WINDOW = '' if FAR else ' --windowingMode 5'

def parse_tasks(stack_list: str) -> dict[str, dict]:
    out = {}
    for line in stack_list.splitlines():
        m = re.search('taskId=(\\d+): (com\\.roblox\\.\\w+)/\\S+ bounds=\\[(\\d+),(\\d+)\\]\\[(\\d+),(\\d+)\\].*topActivity=ComponentInfo\\{([\\w./]+)\\}', line)
        if m:
            out[m.group(2)] = {'task': m.group(1), 'bounds': tuple((int(m.group(i)) for i in range(3, 7))), 'top': m.group(7), 'visible': 'visible=true' in line}
    return out

def clone_tasks() -> dict[str, dict]:
    return parse_tasks(run_root('am stack list').stdout)

def raise_clones(*pkgs: str, tasks: dict | None=None):
    tasks = clone_tasks() if tasks is None else tasks
    cmds = [f"am start --task {tasks[p]['task']}{WINDOW} --activity-single-top --activity-reorder-to-front -n {tasks[p]['top']} >/dev/null 2>&1" for p in pkgs if p in tasks]
    if cmds:
        with HANDS:
            run_root('; '.join(cmds))

def user_idle(power: str) -> float | None:
    m = re.search('mLastUserActivityTime=\\d+ \\(-?(\\d+) ms ago\\)', power)
    return int(m.group(1)) / 1000 if m else None

def not_responding(focus: str) -> str | None:
    m = re.search('Application Not Responding: ([\\w.]+)', focus)
    return m.group(1) if m else None

def ui_dump(there: str='/data/local/tmp/bss-ui.xml') -> str:
    try:
        return run_root(f'uiautomator dump {there} >/dev/null 2>&1; cat {there} 2>/dev/null; rm -f {there}', timeout=25).stdout or ''
    except subprocess.TimeoutExpired:
        return ''

def _capture(cmd: str) -> bytes:
    args, env = root_command(cmd, raw=True) if is_android() else (['sh', '-c', cmd], None)
    try:
        return subprocess.run(args, capture_output=True, timeout=15, env=env, stdin=subprocess.DEVNULL).stdout
    except subprocess.TimeoutExpired:
        raise TimeoutError(f'{cmd} took longer than 15 s') from None

def screen() -> tuple[bytes, int]:
    raw = _capture('screencap')
    if len(raw) < 16:
        raise RuntimeError("couldn't read the phone screen")
    w, h = struct.unpack('<2I', raw[:8])
    return (raw[len(raw) - w * h * 4:], w)
MENU = (18, 18, 21)

def in_menu(pixels: bytes, width: int, window: tuple[int, int, int, int]) -> bool:
    left, top, right, bottom = window
    right, bottom = (min(right, width), min(bottom, len(pixels) // (max(width, 1) * 4)))
    w, h = (right - left, bottom - top)
    if w < 200 or h < 150:
        return False

    def share(xs: range, ys: range) -> float:
        spots = [(y * width + x) * 4 for y in ys for x in xs]
        return sum((all((abs(pixels[i + k] - MENU[k]) <= 2 for k in range(3))) for i in spots)) / len(spots)
    return share(range(left + 2, left + w * 55 // 1000, 7), range(top + h // 20, bottom, 9)) >= 0.7 and share(range(left + 4, right, 11), range(top + h // 25, top + h * 13 // 100, 6)) >= 0.4

def screen_png() -> bytes | None:
    png = _capture('screencap -p')
    return png if png.startswith(b'\x89PNG') else None
