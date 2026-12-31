import re
import threading
import time
from . import procs
from .common import run_root
from .windows import HANDS, clone_tasks, parse_tasks, raise_clones, user_idle
SEEN = ('/foreground', '/top-app', '/')
LOOK = "am stack list; dumpsys window | grep mCurrentFocus; dumpsys power | grep -E 'mWakefulness=|mLastUserActivityTime='"
INTRUSIVE = ('com.android.chrome', 'com.android.browser', 'org.chromium.webview_shell')
_home: list[str] = []

def home_app() -> str:
    if not _home:
        out = run_root('cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.HOME').stdout
        m = re.search('^\\s*([\\w.]+)/', out, re.M)
        if not m:
            return ''
        _home.append(m.group(1))
    return _home[0]

def in_front(focus: str) -> str | None:
    m = re.search('mCurrentFocus=.* ([\\w.]+)/[\\w.$]+\\}', focus)
    return m.group(1) if m else None

def overlaps(a: tuple, b: tuple) -> bool:
    return a[0] < b[2] and b[0] < a[2] and (a[1] < b[3]) and (b[1] < a[3])

def covers_others(pkg: str, tasks: dict) -> bool:
    t = tasks.get(pkg)
    return bool(t) and any((overlaps(t['bounds'], o['bounds']) for p, o in tasks.items() if p != pkg))

def visible_intrusive(stack_list: str) -> list[str]:
    found = []
    for line in stack_list.splitlines():
        if 'visible=true' not in line:
            continue
        m = re.search('taskId=\\d+: ([\\w.]+)/\\S+', line)
        if m and m.group(1) in INTRUSIVE and (m.group(1) not in found):
            found.append(m.group(1))
    return found

def nobody_there(focus: str, tasks: dict, home: str | None=None) -> bool:
    app = in_front(focus)
    if app is None:
        return False
    if app == (home if home is not None else home_app()) or (app == 'com.android.systemui' and 'ecents' in focus):
        return True
    return app in tasks and (not covers_others(app, tasks))

class Front:
    EVERY = 1.0
    SURE = 10
    SURE_DEDICATED = 5
    IDLE = 20
    TWICE = 10
    LEFT = 25
    COOLDOWN = 2.0

    def __init__(self, busy=lambda: None, tile=lambda: None, log=print, dedicated: bool=True, needed=lambda: False):
        self.busy, self.tile, self.log = (busy, tile, log)
        self.alone, self.needed = (dedicated, needed)
        self.hidden: dict[str, float] = {}
        self.closed: dict[str, float] = {}
        self.back: dict[str, tuple[float, float]] = {}
        self.sure = self.raised = self.away = self.tried = 0.0
        self.keep_awake = True
        self.pids: dict[str, int] = {}

    @property
    def dedicated(self) -> bool:
        return self.alone and (not self.needed())

    def suspicious(self, now: float) -> bool:
        if not self.pids:
            return False
        interval = self.SURE_DEDICATED if self.dedicated else self.SURE
        if self.hidden or self.closed or now - self.sure >= interval:
            return True
        return any((g and g not in SEEN for g in map(procs.group, self.pids.values())))

    def look(self, now: float) -> None:
        if not self.suspicious(now):
            return
        self.sure = now
        text = run_root(LOOK).stdout
        tasks = parse_tasks(text)
        if 'taskId=' not in text:
            return
        pids = dict(self.pids)
        for book in (self.hidden, self.closed):
            for pkg in [p for p in book if p not in pids]:
                del book[pkg]
        fresh = False
        for pkg in pids:
            t = tasks.get(pkg)
            if t is None:
                self.closed.setdefault(pkg, now)
                self.hidden.pop(pkg, None)
                continue
            self.closed.pop(pkg, None)
            if t['visible']:
                since = self.hidden.pop(pkg, None)
                if since is not None:
                    self.back[pkg] = (now, now - since)
            elif pkg not in self.hidden:
                self.hidden[pkg] = now
                fresh = True
        asleep = re.search('mWakefulness=(\\w+)', text)
        asleep = bool(asleep) and asleep.group(1) != 'Awake'
        if self.busy() is not None:
            return
        focus = next((line for line in text.splitlines() if 'mCurrentFocus' in line), '')
        app, idle = (in_front(focus), user_idle(text))
        dedicated = self.dedicated
        intrusive = visible_intrusive(text) if dedicated else []
        if dedicated:
            overlapping = any((covers_others(p, tasks) for p in pids if p in tasks))
            stray_focus = bool(app) and app not in pids
            if not (asleep or self.hidden or overlapping or stray_focus or intrusive):
                return
            if self.tried and now - self.tried < self.COOLDOWN:
                return
            if asleep:
                why = 'the screen went off' if self.keep_awake else None
            elif intrusive:
                why = f'{intrusive[0]} opened over the games'
            elif stray_focus:
                why = 'home was pressed' if nobody_there(focus, tasks) else f'{app} lay over them'
            elif overlapping:
                why = 'one window was made big'
            else:
                why = 'a game window was hidden'
            if why:
                self.bring(now, why, asleep, tasks, intrusive=intrusive)
            return
        if not self.hidden:
            return
        if asleep:
            why = 'the screen went off' if self.keep_awake else None
        elif nobody_there(focus, tasks) or (app is None and (idle is None or idle >= 3)):
            if fresh and self.raised and (now - self.raised < self.TWICE) and (idle is not None) and (idle < 3):
                self.away = now + self.IDLE
                self.log(f'[front] home pressed twice, the games come back in {self.IDLE} s')
            why = 'home was pressed' if now >= self.away else None
        elif idle is not None and idle >= self.IDLE:
            why = f'{app} lay over them' if app not in tasks else 'one window was made big'
        else:
            why = None
        if why:
            self.bring(now, why, asleep, tasks)

    def bring(self, now: float, why: str, asleep: bool, tasks: dict, intrusive: list[str] | None=None) -> None:
        if not HANDS.acquire(blocking=False):
            return
        try:
            self.tried = now
            if asleep:
                run_root('input keyevent 224; wm dismiss-keyguard')
            for bad in intrusive or ():
                run_root(f'am force-stop {bad}')
            gone = list(self.hidden)
            want = [p for p in self.pids if p in tasks]
            if gone and (not any((covers_others(p, tasks) for p in tasks))):
                raise_clones(*gone, tasks=tasks)
            self.tile()
            left = clone_tasks()
            still = [p for p in gone or want if p in left and (not left[p]['visible'])]
            if still:
                raise_clones(*still, tasks=left)
                left = clone_tasks()
            done = [p for p in gone if left.get(p, {}).get('visible')]
            at = time.monotonic()
            for p in done:
                self.back[p] = (at, at - self.hidden.pop(p, at))
            if done:
                self.raised = at
                most = max((self.back[p][1] for p in done))
                self.log(f'[front] {why}: {len(done)} of {len(gone)} hidden games are on the screen again after {most + self.EVERY:.0f} s')
            elif intrusive or any((covers_others(p, tasks) for p in tasks)):
                self.raised = at
                self.log(f'[front] {why}: games put back in place')
        finally:
            HANDS.release()

    def why(self, pkg: str, now: float, spoke_at: float | None, joined: float) -> str | None:
        since = self.closed.get(pkg)
        if since is not None:
            return 'window_closed' if now - since >= 4 and now - joined >= 15 else None
        if pkg in self.hidden or pkg not in self.back:
            return None
        at, away = self.back[pkg]
        if joined >= at - away or (spoke_at is not None and spoke_at > at + 1):
            del self.back[pkg]
            return None
        if spoke_at is None or away < 5 or spoke_at < max(at - away - 45, joined + 10):
            return None
        return 'left_while_hidden' if now - at >= self.LEFT else None

    def run(self, on_error) -> None:
        while True:
            try:
                self.look(time.monotonic())
            except Exception as e:
                on_error(f'[front] {type(e).__name__}: {e}')
            time.sleep(self.EVERY)

    def start(self, on_error) -> None:
        threading.Thread(target=self.run, args=(on_error,), daemon=True).start()
