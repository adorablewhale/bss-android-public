import threading
import time
from pc_helper import key_page
from pc_helper.browsers import open_page
WAITS = 15

class GetKey:

    def __init__(self, phone, log=lambda who, what: None, run=key_page.run, pause: float=1.0, browser=None):
        self.phone, self.log, self.run, self.pause, self.browser = (phone, log, run, pause, browser)
        self.lock, self.halt = (threading.Lock(), threading.Event())
        self.state = {'busy': False, 'slot': None, 'step': '', 'ok': None, 'error': None, 'n': 0}
        self.asks: dict[int, float] = {}
        self.done: set[int] = set()

    def snapshot(self) -> dict:
        with self.lock:
            return {**self.state, 'itself': self.itself}

    @property
    def itself(self) -> bool:
        return self.phone.settings.get('key_itself') is not False

    def _set(self, **kw):
        with self.lock:
            self.state.update(kw)

    def ask(self, data: dict) -> dict:
        if isinstance(data.get('itself'), bool):
            self.phone.settings.set(key_itself=data['itself'])
            return {'ok': True}
        if data.get('stop'):
            self.halt.set()
            return {'ok': True}
        slot = data.get('slot')
        if not isinstance(slot, int) or isinstance(slot, bool) or (not 1 <= slot <= 99):
            return {'ok': False, 'error': 'from which game?'}
        return self.start(slot)

    def start(self, slot: int) -> dict:
        with self.lock:
            if self.state['busy']:
                return {'ok': False, 'error': 'the page of delta is open already, look for its tab'}
            self.halt.clear()
            self.state.update(busy=True, slot=slot, step='getting the link out of the game', ok=None, error=None)
        threading.Thread(target=self._work, args=(slot,), daemon=True).start()
        return {'ok': True}

    def _there(self, slot: int, timeout: float, **order) -> dict:
        got = self.phone.ask('/key', {'slot': slot, **order}, timeout=10)
        end, lost = (time.time() + timeout, 0)
        while got.get('ok') and time.time() < end:
            time.sleep(self.pause)
            now = self.phone.ask('/key', timeout=6)
            lost = lost + 1 if now.get('away') else 0
            if lost > 10:
                break
            if lost:
                continue
            if not now.get('busy'):
                if now.get('ok'):
                    return now
                raise RuntimeError(now.get('error') or "the game didn't take it")
            if now.get('step'):
                self._set(step=now['step'])
        raise RuntimeError(got.get('error') or 'the game gave no answer')

    def _work(self, slot: int):
        out = {'ok': False, 'error': None, 'step': ''}
        try:
            link = self._there(slot, 240, kind='link').get('link') or ''
            if not key_page.is_delta(link):
                raise RuntimeError("the link in that game doesn't lead to delta's page, so it wasn't opened")
            if self.browser and self.run is key_page.run:
                chosen = self.browser()
                got = self.run(link, on_step=lambda text: self._set(step=text), stop=self.halt.is_set, show=lambda u: open_page(u, chosen), tab=lambda: key_page.Tab(browser=lambda: chosen))
            else:
                got = self.run(link, on_step=lambda text: self._set(step=text), stop=self.halt.is_set)
            if not got.get('ok'):
                raise RuntimeError(got.get('error') or 'there was no key')
            self._set(step='typing the key into the game')
            try:
                step_done = self._there(slot, 600, kind='enter', key=got['key']).get('step') or 'the key is in'
            except RuntimeError as first_err:
                if "didn't accept" in str(first_err) or self.halt.is_set():
                    raise
                self._set(step='retrying key entry in the game')
                time.sleep(min(2.0, self.pause * 2))
                step_done = self._there(slot, 600, kind='enter', key=got['key']).get('step') or 'the key is in'
            out = {'ok': True, 'error': None, 'step': step_done}
            got['close']()
        except RuntimeError as e:
            out['error'] = str(e)
        except Exception as e:
            out['error'] = f'it broke off ({type(e).__name__})'
        self.log(f'slot {slot}', f"delta key: {out['error'] or out['step']}")
        with self.lock:
            self.state.update(busy=False, n=self.state['n'] + 1, **out)

    def look(self, rows: list[dict], now: float | None=None):
        now = time.monotonic() if now is None else now
        waits = {a['slot'] for a in rows if a.get('needs_key')}
        self.asks = {s: self.asks.get(s, now) for s in waits}
        self.done &= waits
        due = sorted((s for s in waits - self.done if now - self.asks[s] >= WAITS))
        if not due or not self.itself or self.snapshot()['busy']:
            return
        there = self.phone.ask('/key', timeout=6)
        if there.get('busy') or there.get('away'):
            return
        self.done |= {due[0]} if getattr(self.phone, 'on_stacks', False) else waits
        self.start(due[0])

    def follow(self, every: float=6.0):
        while True:
            time.sleep(every)
            try:
                self.turn()
            except Exception:
                continue

    def turn(self):
        may = self.itself and (not self.snapshot()['busy'])
        if may or getattr(self.phone, 'on_stacks', False):
            rows = self.phone.ask('/status', timeout=6).get('accounts') or []
            if may:
                self.look(rows)
