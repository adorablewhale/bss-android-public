import re
import struct
import threading
import time
from .common import FAR, MAX_CLONES, run_root
from .windows import HANDS, clone_tasks, raise_clones, screen
OUTLINE = (60, 137, 196)
PANEL_BG = (26, 28, 36)
KEY_RE = re.compile('^[A-Za-z0-9_\\-]{6,200}$')
KEY_LASTS = 24 * 3600
URL_RE = re.compile('https://[^\\s\'\\"<>{}\\[\\]|\\\\^`\\x00-\\x1f\\x7f-\\uffff]+')
NOT_KEY_HOSTS = ('roblox.com', 'rbxcdn.com', 'google.com', 'googleapis.com', 'gstatic.com', 'discord.gg', 'discord.com')
CHROME_LINKS = 'com.android.chrome/com.google.android.apps.chrome.IntentDispatcher'
HOLD = '/data/local/tmp/bss_hold'
HOLD_FOR = 30

class DeltaKeyError(Exception):
    pass

def called(slot: int) -> str:
    return 'the game' if FAR else f'clone {slot}'

def url_host(url: str) -> str:
    return url.split('/', 3)[2].split('@')[-1].split(':')[0].lower()

def is_key_link(url: str) -> bool:
    host = url_host(url)
    return not any((host == h or host.endswith('.' + h) for h in NOT_KEY_HOSTS))

def parse_clip(dump: str, now_ms: int) -> tuple[int | None, str | None]:
    words = []
    for line in dump.splitlines():
        body = line.split("'", 1)[0]
        body = re.sub('^\\s*0x[0-9a-f]+:', '', body).replace('Result: Parcel(', '')
        words += [int(w, 16) for w in re.findall('\\b[0-9a-f]{8}\\b', body)]
    stamp = None
    for lo, hi in zip(words, words[1:]):
        v = hi << 32 | lo
        if now_ms - 30 * 86400000 < v < now_ms + 60000:
            stamp = v
            break
    text = struct.pack(f'<{len(words)}I', *words).decode('utf-16-le', 'replace')
    m = URL_RE.search(text)
    return (stamp, m.group(0) if m else None)

def parse_activity_links(dump: str, pkg: str) -> list[str]:
    out, by_pkg = ([], False)
    for line in dump.splitlines():
        if '* Hist #' in line:
            by_pkg = False
        if f'launchedFromPackage={pkg} ' in line + ' ':
            by_pkg = True
        m = re.search('intent=\\{.*?dat=(https://\\S+)', line)
        if m and by_pkg and (m.group(1) not in out):
            out.append(m.group(1))
    return out

def _near(px: bytes, rgb: tuple[int, int, int], tol: int=8) -> bool:
    k = px[2] / rgb[2]
    return 0.7 <= k <= 1.08 and abs(px[0] - rgb[0] * k) <= tol and (abs(px[1] - rgb[1] * k) <= tol)

def find_panel(pixels: bytes, width: int, window: tuple[int, int, int, int]) -> dict | None:
    left, top, right, bottom = window
    height = len(pixels) // (width * 4)
    right, bottom = (min(right, width), min(bottom, height))
    need = max(30, (right - left) // 10)
    runs = []
    for y in range(top, bottom):
        row = pixels[(y * width + left) * 4:(y * width + right) * 4]
        if sum((_near(row[x:x + 3], OUTLINE) for x in range(0, len(row), 32))) < need // 8 - 1:
            continue
        best, start = (None, None)
        for x in range(right - left + 1):
            hit = x < right - left and _near(row[x * 4:x * 4 + 3], OUTLINE)
            if hit and start is None:
                start = x
            elif not hit and start is not None:
                if x - start >= need and (best is None or x - start > best[1] - best[0]):
                    best = (start, x)
                start = None
        if best:
            runs.append((y, left + best[0], left + best[1]))
    for y0, a0, b0 in runs:
        for y1, a1, b1 in runs:
            h = y1 - y0
            if not 16 <= h <= b0 - a0 or abs(a0 - a1) > 4 or abs(b0 - b1) > 4:
                continue
            above = ((y0 - max(4, h // 6)) * width + (a0 + b0) // 2) * 4
            if above < 0 or not _near(pixels[above:above + 3], PANEL_BG):
                continue
            cx, cy = ((a0 + b0) // 2, (y0 + y1) // 2)
            return {'continue': (cx, cy), 'receive': (cx, round(cy + 1.34 * h)), 'box': (cx, round(cy - 1.49 * h)), 'label': (cx, round(cy - 2.21 * h)), 'h': h}
    return None

class DeltaPhone:

    def shell(self, cmd: str, timeout: int=15) -> str:
        return run_root(cmd, timeout=timeout).stdout

    def now_ms(self) -> int:
        here = self.shell('date +%s').strip()
        return int(here if here.isdigit() else time.time()) * 1000

    def tap(self, xy: tuple[int, int]):
        self.shell(f'input tap {xy[0]} {xy[1]}')

    def visible(self, pkg: str) -> bool:
        return bool((clone_tasks().get(pkg) or {}).get('visible'))

    def panel(self, pkg: str) -> dict | None:
        t = clone_tasks().get(pkg)
        if not t or not t['visible']:
            return None
        pixels, width = screen()
        return find_panel(pixels, width, t['bounds'])

    def edit_text(self, pkg: str) -> str | None:
        xml = self.shell('uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1; cat /data/local/tmp/ui.xml; rm -f /data/local/tmp/ui.xml', 20)
        m = re.search('text="([^"]*)" resource-id="' + re.escape(pkg) + ':id/gl_edit_text"', xml)
        return m.group(1) if m else None

    def keyboard_open(self) -> bool:
        return 'mInputShown=true' in self.shell('dumpsys input_method | grep mInputShown')

    def hide_keyboard(self):
        if self.keyboard_open():
            self.shell('input keyevent KEYCODE_BACK')
            time.sleep(0.8)

    def type_into(self, pkg: str, xy: tuple[int, int], value: str) -> bool:
        for _ in range(3):
            self.tap(xy)
            time.sleep(1)
            if self.edit_text(pkg) is None:
                continue
            self.shell('input keyevent KEYCODE_MOVE_END ' + ' '.join(['KEYCODE_DEL'] * 80), 25)
            self.shell(f'input text {value}', 25)
            time.sleep(0.5)
            if self.edit_text(pkg) == value:
                self.hide_keyboard()
                return True
        self.hide_keyboard()
        return False

    def clip(self) -> tuple[int | None, str | None]:
        read = 'service call clipboard 3 s16 com.android.shell i32 0'
        return parse_clip(self.shell(f'if [ "$(id -u)" = 0 ]; then su shell {read}; else {read}; fi'), self.now_ms())

    def links_can_be_off(self) -> bool:
        out = self.shell("id -u; dumpsys webviewupdate | grep 'Current WebView package'")
        return out.split('\n', 1)[0].strip() == '0' and 'com.android.chrome' not in out

    def hold(self, pkg: str) -> bool:
        script = f'type= raw events\\ncount= 1\\nspeed= 1.0\\nstart data >>\\nUserWait({HOLD_FOR * 1000})\\n'
        self.let_go()
        self.shell(f"printf '{script}' > {HOLD}; (sh -c 'echo $$ > {HOLD}.pid; exec monkey -v -p {pkg} -f {HOLD} 1' > {HOLD}.log 2>&1 &)")
        for _ in range(20):
            if 'Replaying' in self.shell(f'cat {HOLD}.log'):
                return True
            time.sleep(0.3)
        self.let_go()
        return False

    def let_go(self):
        self.shell(f'[ -f {HOLD}.pid ] && grep -q monkey /proc/$(cat {HOLD}.pid)/cmdline 2>/dev/null && kill $(cat {HOLD}.pid); rm -f {HOLD} {HOLD}.pid {HOLD}.log')

class DeltaKeyJobs:

    def __init__(self, account, relaunch, log=print):
        self.phone = DeltaPhone()
        self.account = account
        self.relaunch = relaunch
        self.log = log
        self.lock = threading.Lock()
        self.good: tuple[str, float] | None = None
        self.unlocked: set[int] = set()
        self.state = {'busy': False, 'kind': None, 'slot': None, 'step': '', 'ok': None, 'error': None, 'link': None, 'link_utc': None, 'link_slot': None}

    def busy_slot(self) -> int | None:
        with self.lock:
            return self.state['slot'] if self.state['busy'] else None

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)

    def _set(self, **kw):
        with self.lock:
            self.state.update(kw)

    def start(self, kind: str, slot: int, key: str='', others: bool=True) -> dict:
        if kind == 'enter' and (not KEY_RE.fullmatch(key)):
            return {'ok': False, 'error': "that doesn't look like a delta key"}
        with self.lock:
            if self.state['busy']:
                return {'ok': False, 'error': 'already working on a key, give it a moment'}
            self.state.update(busy=True, kind=kind, slot=slot, step='looking for the key panel', ok=None, error=None)
            if kind == 'link':
                self.state.update(link=None, link_utc=None, link_slot=None)
        threading.Thread(target=self._run, args=(kind, slot, key, others), daemon=True).start()
        return {'ok': True}

    def again(self, slot: int) -> bool:
        if slot not in self.unlocked or not self.good or time.time() - self.good[1] > KEY_LASTS:
            return False
        if not self.start('enter', slot, self.good[0], others=False)['ok']:
            return False
        self.unlocked.discard(slot)
        self.log(f'[key] slot {slot}: the panel is back, trying the key it had')
        return True

    def _run(self, kind: str, slot: int, key: str, others: bool):
        try:
            pkg = self._account(slot)['pkg']
            msg = self._grab(slot, pkg) if kind == 'link' else self._enter(slot, pkg, key)
            if kind == 'enter' and others:
                msg = self._enter_others(slot, key) or msg
            self._set(busy=False, ok=True, step=msg)
            self.log(f'[key] slot {slot}: {msg}')
        except Exception as e:
            err = str(e) if isinstance(e, DeltaKeyError) else f'{type(e).__name__}: {e}'
            self._set(busy=False, ok=False, error=err, step='')
            self.log(f'[key] slot {slot} failed: {err}')

    def _enter_others(self, first: int, key: str) -> str:
        opened, refused = ([first], [])
        for slot in range(1, MAX_CLONES + 1):
            row = self.account(slot) if slot != first else None
            if not row or not row.get('needs_key'):
                continue
            self._set(slot=slot, step=f'restarting {called(slot)}, the key counts there too')
            try:
                if not self._opens_by_itself(slot, row['pkg']):
                    self._enter(slot, row['pkg'], key)
                self.unlocked.add(slot)
                opened.append(slot)
            except DeltaKeyError as e:
                refused.append(slot)
                self.log(f'[key] slot {slot}: {e}')
        if len(opened) + len(refused) == 1:
            return ''
        names = lambda slots: 'clone ' + ', '.join(map(str, sorted(slots)))
        return f'{names(opened)} unlocked' + (f". {names(refused)} didn't take this key, get one there" if refused else '')

    def _opens_by_itself(self, slot: int, pkg: str) -> bool:
        if not self.relaunch(slot, True).get('ok'):
            raise DeltaKeyError(f"{called(slot)} didn't start")
        end = time.monotonic() + 180
        while time.monotonic() < end:
            if self._script_running(slot):
                return True
            if self.phone.panel(pkg):
                return False
            time.sleep(2)
        raise DeltaKeyError(f'{called(slot)} started, but neither the script nor the key panel showed up')

    def _account(self, slot: int) -> dict:
        acc = self.account(slot)
        if not acc:
            raise DeltaKeyError("it isn't set up there yet" if FAR else f"slot {slot} isn't set up on the phone")
        return acc

    def _script_running(self, slot: int) -> bool:
        age = self._account(slot).get('presence_age_s')
        return age is not None and age < 45

    def _open_panel(self, slot: int, pkg: str) -> dict:
        if not self.phone.visible(pkg):
            raise_clones(pkg)
            time.sleep(1)
        p = self.phone.panel(pkg)
        if p:
            return p
        if self._script_running(slot):
            raise DeltaKeyError(f'{called(slot)} is already unlocked, no key needed')
        for close, wait in ((False, 60), (True, 90)):
            self._set(step=f"{('restarting' if close else 'rejoining')} {called(slot)} to open the key panel")
            if not self.relaunch(slot, close).get('ok'):
                raise DeltaKeyError(f"{called(slot)} didn't start")
            end = time.monotonic() + wait
            while time.monotonic() < end:
                p = self.phone.panel(pkg)
                if p:
                    time.sleep(1.5)
                    return self.phone.panel(pkg) or p
                if self._script_running(slot):
                    raise DeltaKeyError(f'{called(slot)} is already unlocked, no key needed')
                time.sleep(1.5)
        raise DeltaKeyError(f"delta's key panel never showed on {called(slot)}")

    def _grab(self, slot: int, pkg: str) -> str:
        p = self._open_panel(slot, pkg)
        ph = self.phone
        before = parse_activity_links(ph.shell('dumpsys activity activities'), pkg)
        self._set(step='tapping receive key')
        t0 = ph.now_ms()
        with HANDS:
            off = ph.links_can_be_off()
            if off:
                ph.shell(f'pm disable {CHROME_LINKS}')
            elif not ph.hold(pkg):
                raise DeltaKeyError("couldn't keep roblox in front, so receive key wasn't pressed. try again")
            try:
                link = self._wait_for_link(pkg, p['receive'], t0, before)
            finally:
                if off:
                    ph.shell(f'pm enable {CHROME_LINKS}')
                else:
                    ph.let_go()
        if not ph.visible(pkg):
            raise_clones(pkg)
        if not link:
            raise DeltaKeyError('tapped receive key but delta gave no link, try again')
        self._set(link=link, link_utc=int(time.time()), link_slot=slot)
        return 'link ready'

    def _wait_for_link(self, pkg: str, button: tuple[int, int], t0: int, before: list[str]) -> str | None:
        ph = self.phone
        ph.tap(button)
        end = time.monotonic() + 20
        while time.monotonic() < end:
            time.sleep(0.4)
            stamp, url = ph.clip()
            if url and stamp and (stamp >= t0) and is_key_link(url):
                time.sleep(1.5)
                return url
            for u in parse_activity_links(ph.shell('dumpsys activity activities'), pkg):
                if u not in before and is_key_link(u):
                    return u
        return None

    def _enter(self, slot: int, pkg: str, key: str) -> str:
        p = self._open_panel(slot, pkg)
        ph = self.phone
        self._set(step='typing the key')
        with HANDS:
            if not ph.type_into(pkg, p['box'], key):
                raise DeltaKeyError(f"couldn't type into delta's key box, don't touch {('bluestacks' if FAR else 'the phone')} while it types and try again")
            self._set(step='pressing continue')
            p = ph.panel(pkg)
            if not p:
                raise DeltaKeyError('the key panel closed before continue was pressed')
            ph.tap(p['continue'])
        self._set(step='waiting for delta to accept it')
        end = time.monotonic() + 20
        while time.monotonic() < end:
            time.sleep(2)
            if not ph.visible(pkg):
                raise DeltaKeyError(f'{called(slot)} closed while checking the key')
            if not ph.panel(pkg):
                break
        else:
            raise DeltaKeyError("delta didn't accept that key, the key panel is still open")
        if not self.good or self.good[0] != key:
            self.good, self.unlocked = ((key, time.time()), set())
        self.unlocked.add(slot)
        self._set(step='key accepted, waiting for the script')
        end = time.monotonic() + 60
        while time.monotonic() < end:
            if self._script_running(slot):
                return 'unlocked, script is running'
            time.sleep(3)
        return "key panel closed, but the script hasn't reported in yet"
