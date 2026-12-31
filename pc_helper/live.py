import json
import os
import threading
from bss_android.live import PATH, Line, Source, over_adb
from pc_helper.phone import state_dir
from pc_helper.reports import person
ASKED = 1

class Live:
    EVERY = 2.0

    def __init__(self, helper, folder: str | None=None):
        self.helper, self.path = (helper, os.path.join(folder or state_dir(), 'live.json'))
        self.closing = threading.Event()
        self.unsaved: dict | None = None
        self.told: str | None = None
        self.line = Line('', self.key, self.screens, lambda what: helper.log('live view', what))

    def on(self) -> bool:
        kept = self.unsaved
        if kept is None:
            try:
                with open(self.path, encoding='utf-8') as f:
                    kept = json.load(f)
            except (OSError, ValueError):
                return False
        who = person(self.helper)
        return bool(who) and isinstance(kept, dict) and (kept.get('yes') is True) and (kept.get('who') == who) and (kept.get('asked') == ASKED)

    def key(self) -> str | None:
        return self.helper.site.key if self.helper.site and self.helper.allowed() and self.on() else None

    def tell(self, _data=None) -> dict:
        on, state = (self.on(), self.line.info())
        words = '' if not on else 'somebody looks at it right now' if state['watched'] else 'ready. open an account on beeswarm67.sbs and press watch live' if state['state'] == 'connected' else "the site can't show it yet" if state['state'].endswith((' 404', ' 501')) else "beeswarm67.sbs doesn't answer. it is tried again by itself" if state['state'] != 'off' else 'one moment'
        return {'ok': True, 'on': on, 'watched': state['watched'], 'words': words}

    def answer(self, data) -> dict:
        do, who = (data.get('do'), person(self.helper))
        if do not in ('yes', 'no') or not who:
            return {'ok': False, 'error': 'yes or no?' if who else 'log in with discord first'}
        kept, self.told = ({'yes': do == 'yes', 'who': who, 'asked': ASKED}, None)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(kept, f)
            os.replace(self.path + '.tmp', self.path)
            self.unsaved = None
        except OSError:
            self.unsaved = kept
        self.helper.log('live view', 'switched on' if do == 'yes' else 'switched off')
        self.line.nudge()
        return {**self.tell(), **({'note': "it couldn't be saved on this pc, so it holds until the helper is closed"} if self.unsaved else {})}

    def screens(self) -> list[Source]:
        phone = self.helper.phone
        rows = [a for a in phone.ask('/status', timeout=5).get('accounts') or [] if a.get('userId')]
        behind = {a.get('pkg') for a in rows if a.get('covered')}
        if phone.on_stacks:
            who = {(a.get('stack') or {}).get('id'): a for a in rows}
            return [Source(i, over_adb(phone.adb, d['serial']), {a.get('pkg') or '': a['userId']}, True, lambda a=a: {a.get('pkg')} if a.get('covered') else ()) for i, d in list(phone.stacks.on.items()) if (a := who.get(i))]
        if phone.state != 'ok' or not phone.taken or (not rows):
            return []
        return [Source('phone', over_adb(phone.adb, phone.taken), {a['pkg']: a['userId'] for a in rows if a.get('pkg')}, under=lambda: behind)]

    def _off(self):
        site = self.helper.site
        key = site.key if site and self.helper.allowed() else None
        if key and key != self.told and (not self.on()):
            self.told = key
            site._ask(PATH + '?on=0', key=key)

    def follow(self):
        self.line.url = self.helper.site.site.replace('http', 'ws', 1) + PATH
        self.line.start()
        while not self.closing.wait(self.EVERY):
            try:
                self._off()
            except Exception as e:
                self.helper.log('live view', f'it broke off ({type(e).__name__})')

    def close(self):
        self.closing.set()
        self.line.close()
