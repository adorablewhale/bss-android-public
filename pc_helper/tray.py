import contextlib
import ctypes
import os
import queue
import threading
import time
import traceback
from ctypes import wintypes as w
from pc_helper import autostart, logfile
from pc_helper.browsers import open_page
from pc_helper.connection import JOBS, SAY
PICTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'bee.ico')
WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION, WM_CONTEXTMENU, WM_DISPLAYCHANGE, WM_TIMER, WM_DPICHANGED, WM_APP = (16, 17, 22, 123, 126, 275, 736, 32768)
CALLED, ASKED = (WM_APP + 1, WM_APP + 2)
SELECT, KEY_SELECT, MESSAGE_PRESSED = (1024, 1025, 1029)
ADD, MODIFY, DELETE, SET_VERSION = (0, 1, 2, 4)
HAS_CALL, HAS_ICON, HAS_TIP, HAS_INFO, SHOW_TIP = (1, 2, 4, 16, 128)
OWN_PICTURE, LARGE, QUIET_TIME = (4, 32, 128)

class NotifyIconData(ctypes.Structure):
    _fields_ = [('cbSize', w.DWORD), ('hWnd', w.HWND), ('uID', w.UINT), ('uFlags', w.UINT), ('uCallbackMessage', w.UINT), ('hIcon', w.HANDLE), ('szTip', w.WCHAR * 128), ('dwState', w.DWORD), ('dwStateMask', w.DWORD), ('szInfo', w.WCHAR * 256), ('uVersion', w.UINT), ('szInfoTitle', w.WCHAR * 64), ('dwInfoFlags', w.DWORD), ('guidItem', ctypes.c_byte * 16), ('hBalloonIcon', w.HANDLE)]

def libraries():
    user, shell, kernel = (ctypes.WinDLL(n, use_last_error=True) for n in ('user32', 'shell32', 'kernel32'))
    size, call = (ctypes.c_ssize_t, ctypes.WINFUNCTYPE(ctypes.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM))

    class WndClass(ctypes.Structure):
        _fields_ = [('cbSize', w.UINT), ('style', w.UINT), ('lpfnWndProc', call), ('cbClsExtra', ctypes.c_int), ('cbWndExtra', ctypes.c_int), ('hInstance', w.HANDLE), ('hIcon', w.HANDLE), ('hCursor', w.HANDLE), ('hbrBackground', w.HANDLE), ('lpszMenuName', w.LPCWSTR), ('lpszClassName', w.LPCWSTR), ('hIconSm', w.HANDLE)]
    for lib, name, back, *kinds in ((user, 'DefWindowProcW', size, w.HWND, w.UINT, w.WPARAM, w.LPARAM), (user, 'RegisterClassExW', w.ATOM, ctypes.POINTER(WndClass)), (user, 'UnregisterClassW', w.BOOL, w.LPCWSTR, w.HANDLE), (user, 'CreateWindowExW', w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, *[ctypes.c_int] * 4, w.HWND, w.HANDLE, w.HANDLE, w.LPVOID), (user, 'DestroyWindow', w.BOOL, w.HWND), (user, 'PostMessageW', w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM), (user, 'GetMessageW', ctypes.c_int, ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT), (user, 'DispatchMessageW', size, ctypes.POINTER(w.MSG)), (user, 'TranslateMessage', w.BOOL, ctypes.POINTER(w.MSG)), (user, 'RegisterWindowMessageW', w.UINT, w.LPCWSTR), (user, 'SetTimer', size, w.HWND, size, w.UINT, w.LPVOID), (user, 'SetForegroundWindow', w.BOOL, w.HWND), (user, 'PostQuitMessage', None, ctypes.c_int), (user, 'LoadImageW', w.HANDLE, w.HANDLE, w.LPCWSTR, w.UINT, ctypes.c_int, ctypes.c_int, w.UINT), (user, 'DestroyIcon', w.BOOL, w.HANDLE), (user, 'GetSystemMetrics', ctypes.c_int, ctypes.c_int), (user, 'CreatePopupMenu', w.HANDLE), (user, 'AppendMenuW', w.BOOL, w.HANDLE, w.UINT, ctypes.c_size_t, w.LPCWSTR), (user, 'SetMenuDefaultItem', w.BOOL, w.HANDLE, w.UINT, w.UINT), (user, 'TrackPopupMenuEx', ctypes.c_int, w.HANDLE, w.UINT, ctypes.c_int, ctypes.c_int, w.HWND, w.LPVOID), (user, 'DestroyMenu', w.BOOL, w.HANDLE), (user, 'MessageBoxW', ctypes.c_int, w.HWND, w.LPCWSTR, w.LPCWSTR, w.UINT), (user, 'AllowSetForegroundWindow', w.BOOL, w.DWORD), (shell, 'Shell_NotifyIconW', w.BOOL, w.DWORD, ctypes.POINTER(NotifyIconData)), (kernel, 'GetModuleHandleW', w.HANDLE, w.LPCWSTR)):
        it = getattr(lib, name)
        it.restype, it.argtypes = (back, kinds)
    return (user, shell, kernel, WndClass, call)

def sharp(user):
    with contextlib.suppress(AttributeError):
        ask = user.SetThreadDpiAwarenessContext
        ask.restype, ask.argtypes = (ctypes.c_void_p, [ctypes.c_void_p])
        ask(-4) or ask(-3)

class Icon:
    TICK, AGAIN = (3.0, 5.0)

    def __init__(self, tip, menu, press, pressed=lambda where: None, ends=lambda: None):
        self.tip, self.menu, self.press, self.pressed, self.ends = (tip, menu, press, pressed, ends)
        self.user, self.shell, self.kernel, self.wnd_class, self.call = libraries()
        self.closing, self.orders = (threading.Event(), queue.SimpleQueue())
        self.hwnd = self.small = self.large = self.born = None
        self.there, self.words, self.where, self.clicked, self.open, self.lives = (False, '', None, -99.0, False, 0)
        self.thread = threading.Thread(target=self._run, name='tray', daemon=True)

    def begin(self):
        self.thread.start()
        return self

    def say(self, title: str, text: str, where=None):
        self.orders.put((title, text, where))
        self._post(ASKED)

    def close(self):
        self.closing.set()
        self._post(WM_CLOSE)
        if self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(3)
        self._drop()

    def _post(self, what: int):
        if self.hwnd:
            self.user.PostMessageW(self.hwnd, what, 0, 0)

    def _run(self):
        while not self.closing.is_set():
            try:
                self._live()
            except Exception:
                traceback.print_exc()
            finally:
                self._drop()
            self.closing.wait(self.AGAIN)

    def _live(self):
        user, here = (self.user, self.kernel.GetModuleHandleW(None))
        sharp(user)
        self.lives += 1
        name = f'bss helper {os.getpid()} {self.lives}'
        hears = self.call(self._hears)
        kind = self.wnd_class(cbSize=ctypes.sizeof(self.wnd_class), lpfnWndProc=hears, hInstance=here, lpszClassName=name)
        if not user.RegisterClassExW(ctypes.byref(kind)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            self.born = user.RegisterWindowMessageW('TaskbarCreated')
            self.hwnd = user.CreateWindowExW(128, name, 'bss helper', 2147483648, 0, 0, 0, 0, None, None, here, None)
            if not self.hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            with contextlib.suppress(AttributeError):
                for n in (self.born, CALLED):
                    user.ChangeWindowMessageFilterEx(w.HWND(self.hwnd), n, 1, None)
            self._pictures()
            self._add()
            user.SetTimer(self.hwnd, 1, int(self.TICK * 1000), None)
            msg = w.MSG()
            while user.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user.TranslateMessage(ctypes.byref(msg))
                user.DispatchMessageW(ctypes.byref(msg))
        finally:
            self._drop()
            if self.hwnd:
                user.DestroyWindow(self.hwnd)
            self.hwnd = None
            user.UnregisterClassW(name, here)
            for old in (self.small, self.large):
                if old:
                    user.DestroyIcon(old)
            self.small = self.large = None

    def _hears(self, hwnd, msg, wp, lp):
        try:
            if msg == CALLED:
                self._called(lp & 65535, *(ctypes.c_short(wp >> n & 65535).value for n in (0, 16)))
                return 0
            if msg == ASKED:
                self._orders()
                return 0
            if msg == self.born:
                self.there = False
                self._add()
                return 0
            if msg == WM_TIMER:
                self._add() if not self.there else self._tip()
                return 0
            if msg in (WM_DISPLAYCHANGE, WM_DPICHANGED):
                self._pictures()
                self._tell(MODIFY, HAS_ICON)
            elif msg == WM_QUERYENDSESSION:
                return 1
            elif msg == WM_ENDSESSION and wp:
                self.closing.set()
                self._drop()
                self.ends()
                return 0
            elif msg == WM_CLOSE:
                self.user.PostQuitMessage(0)
                return 0
        except Exception:
            traceback.print_exc()
        return self.user.DefWindowProcW(hwnd, msg, wp, lp)

    def _called(self, what: int, x: int, y: int):
        if what in (SELECT, KEY_SELECT):
            now = time.monotonic()
            if now - self.clicked > 1:
                self.clicked = now
                self._do(self.press)
        elif what == MESSAGE_PRESSED:
            self._do(self.pressed, self.where)
        elif what == WM_CONTEXTMENU and (not self.open):
            self.open = True
            try:
                self._menu(x, y)
            finally:
                self.open = False

    def _do(self, what, *args):
        self.user.AllowSetForegroundWindow(4294967295)
        threading.Thread(target=what, args=args, daemon=True).start()

    def _menu(self, x: int, y: int):
        user, rows = (self.user, self.menu())
        menu = user.CreatePopupMenu()
        try:
            for n, row in enumerate(rows, 1):
                if row is None:
                    user.AppendMenuW(menu, 2048, 0, None)
                    continue
                words, do, ticked = row
                user.AppendMenuW(menu, (0 if do else 1 | 2) | (8 if ticked else 0), n, words.replace('&', '&&'))
            bold = next((n for n, row in enumerate(rows, 1) if row and row[1]), None)
            if bold:
                user.SetMenuDefaultItem(menu, bold, 0)
            user.SetForegroundWindow(self.hwnd)
            pick = user.TrackPopupMenuEx(menu, 256 | 128 | 32 | 2, x, y, self.hwnd, None)
            self._post(0)
        finally:
            user.DestroyMenu(menu)
        if pick:
            self._do(rows[pick - 1][1])

    def _pictures(self):
        for name, metric in (('small', 49), ('large', 11)):
            size, ask = (0, getattr(self.user, 'GetSystemMetricsForDpi', None))
            if ask and self.hwnd:
                size = ask(metric, self.user.GetDpiForWindow(w.HWND(self.hwnd)))
            size = size or self.user.GetSystemMetrics(metric)
            new, old = (self.user.LoadImageW(None, PICTURE, 1, size, size, 16), getattr(self, name))
            setattr(self, name, new)
            if old:
                self.user.DestroyIcon(old)

    def _tell(self, what: int, flags: int=0, title: str='', text: str='') -> bool:
        d = NotifyIconData(cbSize=ctypes.sizeof(NotifyIconData), hWnd=self.hwnd, uID=1, uFlags=flags, uCallbackMessage=CALLED, hIcon=self.small, szTip=self.words[:127], uVersion=4)
        if flags & HAS_INFO:
            d.szInfoTitle, d.szInfo, d.dwInfoFlags, d.hBalloonIcon = (title[:63], text[:255], OWN_PICTURE | LARGE | QUIET_TIME, self.large)
        return bool(self.shell.Shell_NotifyIconW(what, ctypes.byref(d)))

    def _add(self):
        if self.closing.is_set():
            return
        self.words = self._words()
        flags = HAS_CALL | HAS_ICON | HAS_TIP | SHOW_TIP
        self.there = self._tell(ADD, flags) or self._tell(MODIFY, flags)
        if self.there:
            self._tell(SET_VERSION)
            self._orders()

    def _drop(self):
        if self.there and self.hwnd:
            self.there = False
            self._tell(DELETE)

    def _words(self) -> str:
        try:
            return self.tip()
        except Exception:
            traceback.print_exc()
            return 'bss helper'

    def _tip(self):
        words = self._words()
        if words != self.words:
            self.words = words
            self.there = self._tell(MODIFY, HAS_TIP | SHOW_TIP)

    def _orders(self):
        while self.there and (not self.orders.empty()):
            title, text, self.where = self.orders.get()
            self._tell(MODIFY, HAS_INFO | HAS_TIP | SHOW_TIP, title, text)

def rows(helper) -> list[dict]:
    return helper.phone.last.get('accounts') or []

def names(helper, some: list[dict]) -> str:
    return ', '.join((helper.called(f"slot {a.get('slot')}") for a in some))

def plays(a: dict) -> bool:
    age = a.get('presence_age_s')
    return bool(a.get('process')) and age is not None and (age < 60) and (a.get('running') is not False) and (not (a.get('disconnected') or a.get('loading') or a.get('needs_key')))

def taken(a: dict) -> bool:
    return bool(a.get('process') or (a.get('enabled') and (a.get('has_cookie') or a.get('userId'))))

def status(helper) -> str:
    p, site = (helper.phone, helper.site)
    if not helper.allowed():
        return 'waits for your login with discord' if site and site.state().get('state') == 'waiting' else 'log in with discord first'
    if not p.way:
        return 'say first where your games run'
    job = helper.onepress.job
    if job['busy']:
        return JOBS.get(job.get('kind'), 'at work')
    if helper.updating:
        return 'a new version goes in'
    if p.on_stacks and p.state != 'ok' or (not p.on_stacks and (not p.url) and (p.state not in ('ok', 'looking'))):
        return 'phone not connected' if p.state in ('gone', 'offline', 'no-device') else SAY[p.way].get(p.state, 'looking for bluestacks')
    if p.heard.away and (not p.on_stacks):
        return "the phone doesn't answer"
    if not p.last:
        return 'looking for bluestacks' if p.on_stacks else 'looking for the phone'
    there = [a for a in rows(helper) if taken(a)]
    for words, some in (('delta wants its key', [a for a in there if a.get('process') and a.get('needs_key')]), ('logged out', [a for a in there if logged_out(a)]), ('logged out of roblox', [a for a in rows(helper) if a.get('logged_out')])):
        if some:
            return f'{words}: {names(helper, some)}'
    good = [a for a in there if plays(a)]
    if not there:
        return 'nobody plays yet'
    if not any((a.get('process') for a in there)):
        return 'no game is open'
    return f'{names(helper, good)} plays' if len(there) == len(good) == 1 else f'{len(good)} of {len(there)} play'

def logged_out(a: dict) -> bool:
    login = a.get('login') or {}
    return bool(a.get('process')) and (login.get('state') == 'waits' or bool(login.get('window')))

def signs_in(a: dict) -> bool:
    return bool(a.get('process')) and (not a.get('userId')) and (not a.get('needs_key')) and ((a.get('open_s') or 0) > 120)

class Tray:
    LOOK = 5.0
    AT_THE_PAGE = 15.0
    KEY, LOGIN, GONE = (40, 90, 300)
    SOLVED = 60
    SILENT = 30

    def __init__(self, helper, port: int):
        self.helper, self.port, self.url = (helper, port, f'http://127.0.0.1:{port}/')
        self.seen = -99.0
        self.held: dict[str, float] = {}
        self.over: dict[str, float] = {}
        self.told: set[str] = set()
        self.calm = 60.0 if os.environ.get('BSS_HELPER_AGAIN') == '1' else 0.0
        self.closing = threading.Event()
        self.icon = Icon(lambda: f'bss helper: {status(helper)}', self.menu, self.open, self.open, self.shut_down)
        look, who = (helper.get['/api/look'], helper.get['/api/login'])
        helper.get['/api/look'] = lambda d: self.here() or {**look(d), 'tray': self.state()}
        helper.get['/api/login'] = lambda d: self.here() or who(d)
        helper.post['/api/tray'] = self.order

    def begin(self):
        with contextlib.suppress(OSError):
            autostart.follow(self.port)
        self.icon.begin()
        threading.Thread(target=self.follow, daemon=True).start()
        return self

    def close(self):
        self.closing.set()
        self.icon.close()

    def shut_down(self):
        os._exit(0)

    def here(self):
        self.seen = time.monotonic()

    def open(self, where: str | None=None):
        if not open_page(self.url + (where or '')):
            self.icon.say('no browser opened', f'type this into yours: {self.url}')

    def state(self) -> dict:
        home, path = (os.environ.get('LOCALAPPDATA') or '', logfile.path(self.port))
        return {'windows': autostart.on(self.port), 'messages': self.messages, 'shown': autostart.messages_shown(), 'depends': self.depends(), 'log': '%localappdata%' + path[len(home):] if home and path.lower().startswith(home.lower() + os.sep) else path}

    def order(self, data) -> dict:
        do, yes = (data.get('do'), data.get('on') is True)
        if do == 'windows':
            wrong = self.with_windows(yes)
            return {'ok': not wrong, **({'error': wrong} if wrong else {}), **self.state()}
        if do == 'messages':
            self.helper.phone.settings.set(messages=None if yes else False)
            return {'ok': True, **self.state()}
        if do == 'quit':
            self.helper.log('helper', 'closed on its page')
            threading.Timer(0.3, self.helper.stop).start()
            return {'ok': True}
        return {'ok': False, 'error': 'with windows, messages, or close it?'}

    @property
    def messages(self) -> bool:
        return self.helper.phone.settings.get('messages') is not False

    def with_windows(self, yes: bool) -> str | None:
        wrong = autostart.switch(self.port, yes)
        self.helper.log('helper', wrong or ('it starts with windows from now on' if yes else "it doesn't start with windows any more"))
        return wrong

    def menu(self) -> list:
        on = autostart.on(self.port)
        return [(status(self.helper), None, False), None, ('open', self.open, False), ('start with windows', lambda: self.tick(not on), on), *([('look for a new version', self.look_for_new, False)] if self.helper.updater else []), None, ('quit', self.quit, False)]

    def tick(self, yes: bool):
        wrong = self.with_windows(yes)
        if wrong:
            self.icon.say("that didn't work", wrong)

    def look_for_new(self):
        self.helper.updater.check()
        d = self.helper.update_state()
        if d['new']:
            self.icon.say(f"{d['newest']} of the helper is out", 'it goes in by itself at a quiet moment. press here to do it now' if d['soon'] else 'press here to see what is new', '#/settings/update')
        else:
            self.icon.say('no answer about new versions' if d['error'] else 'nothing new', d['error'] or f"{d['version']} is the newest version")

    def depends(self) -> bool:
        return self.helper.phone.on_stacks and any((taken(a) and (a.get('stack') or {}).get('state') != 'closed' for a in rows(self.helper)))

    def quit(self):
        if self.depends():
            sharp(self.icon.user)
            if self.icon.user.MessageBoxW(None, 'when the helper is closed, nobody brings your games in bluestacks back any more. close it?', 'bss helper', 4 | 256 | 65536 | 262144) != 6:
                return
        self.helper.log('helper', 'closed in its menu')
        self.helper.stop()

    def needs(self) -> dict[str, tuple[float, str, str]]:
        h, p, out = (self.helper, self.helper.phone, {})
        if not h.allowed():
            if p.way and h.site and (h.site.state().get('state') == 'out'):
                out['login'] = (self.LOGIN, 'the helper is logged out', 'log in with discord on its page once more. press here')
            return out
        if p.on_stacks is False and p.way and (not h.onepress.job['busy']) and (p.last or p.settings.get(p.kept('setup_done'))) and (p.heard.away or (not p.url and p.state not in ('ok', 'looking'))):
            out['gone'] = (self.GONE, 'the phone is gone', "it hasn't answered for some minutes. press here to see what to do")
        for a in rows(h):
            slot = a.get('slot')
            if a.get('process') and a.get('needs_key'):
                out[f'key {slot}'] = (self.KEY, 'delta wants its key', '{} waits for it. press here to see what to do')
            elif a.get('logged_out'):
                out[f'ended {slot}'] = (self.LOGIN, 'roblox logged an account out', "{} can't play until you sign in again. press here")
            elif logged_out(a):
                out[f'login {slot}'] = (self.LOGIN, 'an account is logged out', '{} waits for your login with discord. press here')
            elif signs_in(a):
                out[f'roblox {slot}'] = (self.LOGIN, 'a game waits for a login', 'nobody is signed in to roblox in the game of {}. sign in there')
        return out

    def look(self):
        h, p, step = (self.helper, self.helper.phone, self.LOOK)
        if h.allowed() and p.way and (p.heard.at is None or time.monotonic() - p.heard.at > self.SILENT) and (not p.heard.asked):
            p.ask('/status', timeout=5)
        now, blind = (self.needs(), bool(p.heard.away))
        for name in now:
            self.held[name], self.over[name] = (self.held.get(name, 0) + step, 0)
        for name in [n for n in self.over if n not in now]:
            if blind and name not in ('gone', 'login'):
                continue
            self.over[name] += step
            if self.over[name] >= self.SOLVED:
                self.told.discard(name)
                self.held.pop(name, None)
                del self.over[name]
        self.calm = max(0.0, self.calm - step)
        if self.calm or time.monotonic() - self.seen < self.AT_THE_PAGE:
            self.told |= set(now)
            return
        due = [n for n, (wait, *_words) in now.items() if n not in self.told and self.held[n] >= wait]
        if not due or not self.messages or (not self.icon.there):
            return
        first = due[0]
        same = [n for n in due if n.split(' ')[0] == first.split(' ')[0]]
        _wait, title, words = now[first]
        who = names(h, [{'slot': int(n.split(' ')[1])} for n in same if ' ' in n])
        self.icon.say(title, words.format(who))
        self.told |= set(same)

    def follow(self):
        while not self.closing.wait(self.LOOK):
            try:
                self.look()
            except Exception:
                traceback.print_exc()

def begin(helper, port: int) -> Tray | None:
    try:
        return Tray(helper, port).begin()
    except Exception:
        traceback.print_exc()
        return None
