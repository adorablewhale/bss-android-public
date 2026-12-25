import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from .common import DATA_DIR, FAR, write_private
ALERTS_PATH = os.path.join(DATA_DIR, 'alerts.json')
WEBHOOK_RE = re.compile('https://(?:ptb\\.|canary\\.)?discord(?:app)?\\.com/api/(?:v\\d+/)?webhooks/\\d{5,25}/[\\w-]{20,120}', re.ASCII)
USER_RE = re.compile('\\d{15,21}', re.ASCII)

def post_discord(url: str, body: dict):
    req = urllib.request.Request(url, json.dumps(body).encode(), {'Content-Type': 'application/json', 'User-Agent': 'bss-android'})
    urllib.request.urlopen(req, timeout=8).close()

def ago(seconds: float) -> str:
    m = int(seconds // 60)
    return f'{m} min' if m < 60 else f'{m // 60} h {m % 60} min'

class Alerts:
    GRACE = 120
    EVERY = 300
    RETRY = 60

    def __init__(self, path: str=ALERTS_PATH, post=post_discord, clock=time.time, stopwatch=time.monotonic):
        self.path, self.post, self.clock, self.stopwatch = (path, post, clock, stopwatch)
        self.lock = threading.Lock()
        self.since: dict[str, float] = {}
        self.next = 0.0
        self.told = False
        self.late: list[str] = []
        self.last: float | None = None
        self.error: str | None = None
        try:
            with open(path, 'r', encoding='utf-8') as f:
                kept = json.load(f)
        except (OSError, ValueError):
            kept = {}
        self.webhook = str(kept.get('webhook') or '')
        self.user = str(kept.get('user') or '')
        self.on = kept.get('on') is True

    def info(self) -> dict:
        with self.lock:
            return {'ok': True, 'on': self.on, 'user': self.user, 'has_webhook': bool(self.webhook), 'last': self.last, 'error_text': self.error}

    def save(self, data: dict) -> dict:
        with self.lock:
            webhook, user = (self.webhook, self.user)
            if isinstance(data.get('webhook'), str):
                webhook = data['webhook'].strip()
                if webhook and (not WEBHOOK_RE.fullmatch(webhook)):
                    return {'ok': False, 'error': "that isn't a discord webhook link"}
            if data.get('user') is not None:
                user = str(data['user']).strip()
                if user and (not USER_RE.fullmatch(user)):
                    return {'ok': False, 'error': 'the user id is the long number discord copies, not the name'}
            on = data['on'] is True if 'on' in data else self.on
            if on and (not (webhook and user)):
                return {'ok': False, 'error': 'it needs a webhook and a user id first'}
            write_private(self.path, json.dumps({'webhook': webhook, 'user': user, 'on': on}))
            self.webhook, self.user, self.on, self.error = (webhook, user, on, None)
        return self.info()

    def _send(self, text: str, ping: bool) -> str | None:
        with self.lock:
            url, user = (self.webhook, self.user)
        if not url or not user:
            return 'it needs a webhook and a user id first'
        try:
            self.post(url, {'content': (f'<@{user}> ' if ping else '') + text[:1500], 'allowed_mentions': {'users': [user] if ping else [], 'parse': []}})
            err = None
            self.last = self.clock()
        except urllib.error.HTTPError as e:
            err = "discord says that webhook doesn't exist any more" if e.code in (401, 403, 404) else f'discord answered {e.code}'
        except Exception as e:
            err = f"couldn't reach discord ({type(e).__name__})"
        self.error = err
        return err

    def test(self) -> dict:
        err = self._send(f"test ping from {('the helper. this is how it looks when a game' if FAR else 'the phone. this is how it looks when a clone')} is down.", True)
        return {'ok': False, 'error': err} if err else {'ok': True}

    def tell(self, text: str):
        if self.on:
            self._send(text, True)

    def tick(self, down: dict[str, str]):
        now = self.stopwatch()
        self.since = {name: self.since.get(name, now) for name in down}
        if not self.on:
            self.told = False
            return
        late = [n for n in down if now - self.since[n] >= self.GRACE]
        if late:
            self.late = late
            if now >= self.next:
                err = self._send('\n'.join((f'**{n}** is down: {down[n]} ({ago(now - self.since[n])})' for n in late)), True)
                self.next = now + (self.RETRY if err else self.EVERY)
                self.told = self.told or not err
        elif self.told and (not down):
            self.told = bool(self._send(f"{' and '.join(self.late)} plays again." if FAR else 'all clones are playing again.', False))
            self.next = 0.0
