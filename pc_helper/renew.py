import json
import os
import re
import subprocess
import time
from bss_android.alerts import ago
from bss_android.apk_cloner import signers
from bss_android.common import PUBLIC_BUILD
from bss_android.device import run_adb
from bss_android.renew import HALF, HUMAN, Later, Needs, named, newer, rank
from pc_helper import priority
from pc_helper.browsers import signin_browser
from pc_helper.onepress import STACK_SAYS, delta_page, downloads
from pc_helper.phone import hide, state_dir
from pc_helper.signin import Cdp, _json, close_browser, free_port, wait_cdp
from pc_helper.stacks import PKG
from pc_helper.termux import Stop
READ = "JSON.stringify({at: location.hostname, says: document.title + '\\n' + (document.body ? document.body.innerText : ''),\nfiles: [...document.querySelectorAll('a[href]')].map(a => a.href).filter(h => /\\.apk$/i.test(h.split('?')[0]))})"
GET = "(() => { const a = [...document.querySelectorAll('a[href]')].find(a => a.href.includes(%s)); if (a) a.click(); return !!a })()"

def visit(url: str, low: dict, may: bool, into: str, browser: dict, patience: float=25, arrive: float=1200) -> dict:
    host, port, ws = (re.sub('^https?://([^/:]+).*$', '\\1', url), free_port(), None)
    profile = os.path.join(state_dir(), 'delta-page')
    os.makedirs(profile, exist_ok=True)
    proc = subprocess.Popen([browser['exe'], f'--user-data-dir={profile}', f'--remote-debugging-port={port}', '--no-first-run', '--no-default-browser-check', '--window-size=520,640', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=priority.AS_USUAL)
    try:
        ws = wait_cdp(port)
        tab = next((t for t in _json(port, 'list') if t.get('type') == 'page'))
        with Cdp(ws) as whole, Cdp(tab['webSocketDebuggerUrl']) as page:
            whole.call('Browser.setDownloadBehavior', {'behavior': 'deny'})
            win = whole.call('Browser.getWindowForTarget', {'targetId': tab['id']}).get('windowId')
            if win:
                whole.call('Browser.setWindowBounds', {'windowId': win, 'bounds': {'windowState': 'minimized'}})
            page.call('Page.navigate', {'url': url})
            has, until = (None, time.monotonic() + patience)
            while not has and time.monotonic() < until:
                time.sleep(0.7)
                said = json.loads((page.call('Runtime.evaluate', {'expression': READ, 'returnByValue': True}).get('result') or {}).get('value') or '{}')
                if said.get('at') != host:
                    continue
                if HUMAN.search(said['says']):
                    return {'human': True}
                has = named(said['says'] + ' ' + ' '.join(said['files']))
            if not has:
                return {}
            if not may or not newer(has, low):
                return {**has, 'file': None}
            before = set(os.listdir(into))
            whole.call('Browser.setDownloadBehavior', {'behavior': 'allow', 'downloadPath': into})
            link = next((f for f in said['files'] if (named(f) or {}) == has), None)
            if link:
                page.call('Runtime.evaluate', {'expression': GET % json.dumps(link.rsplit('/', 1)[-1])})
            until, began = (time.monotonic() + arrive, time.monotonic())
            while time.monotonic() < until:
                time.sleep(1)
                come = [n for n in os.listdir(into) if n not in before]
                mine = next((n for n in come if named(n) == has and (not HALF.search(n))), None)
                if mine and (not any((HALF.search(n) for n in come))):
                    return {**has, 'file': os.path.join(into, mine)}
                if not come and time.monotonic() - began > 40 or (proc.poll() is not None and (not any((True for _ in _alive(port))))):
                    break
            return {**has, 'file': None, 'stopped': True}
    finally:
        close_browser(ws, proc)

def _alive(port: int) -> list:
    try:
        return _json(port, 'list')
    except (OSError, ValueError):
        return []

class Renew:
    EVERY, AGAIN = (20, 300)
    SOON, LATER = (1800, 7200)
    BACK, KEY, BUSY = (420, 1800, 3 * 3600)
    SHOWN = 6 * 3600
    PAUSE = 3.0

    def __init__(self, helper, visit=visit, clock=time.time, sleep=time.sleep, page=delta_page, into=downloads):
        self.helper, self.phone, self.visit, self.clock, self.sleep, self.page, self.into = (helper, helper.phone, visit, clock, sleep, page, into)
        self.pressed = self.go = False
        self.doing, self.next = ('', 0.0)

    @property
    def kept(self) -> dict:
        kept = self.phone.settings.get('renew')
        return kept if isinstance(kept, dict) else {}

    def note(self, **changes):
        now = {k: v for k, v in {**self.kept, **changes}.items() if v is not None}
        if now != self.kept:
            self.phone.settings.set(renew=now or None)

    @property
    def itself(self) -> bool | None:
        said = self.phone.settings.get('new_delta')
        return said if isinstance(said, bool) else None

    def tell(self, st: dict) -> dict:
        if not self.phone.on_stacks:
            up = st.get('update')
            return {k: up.get(k) for k in ('state', 'words', 'itself', 'ask', 'new')} if isinstance(up, dict) else {'itself': st['new_delta']} if 'new_delta' in st else {}
        k, out = (self.kept, {'itself': self.itself, 'ask': False, 'new': self.kept.get('new')})
        if self.doing:
            return {**out, 'state': 'works', 'words': self.doing}
        if k.get('needs'):
            return {**out, 'state': 'needs', 'words': k['needs']}
        if k.get('new'):
            return {**out, 'state': 'found', 'ask': self.itself is None, 'words': f"roblox has a new version, and so has delta ({k['new']['version']}-{k['new']['build'] or 0:02d})"}
        if k.get('since'):
            words = 'it looks for a new delta in a moment' if not k.get('seen') else f"delta has none yet, looked {ago(self.clock() - k['seen'])} ago"
            return {**out, 'state': 'waits', 'words': f'roblox has a new version. {words}'}
        if k.get('done') and self.clock() - k['done']['at'] < self.SHOWN:
            return {**out, 'state': 'done', 'words': k['done']['words']}
        return out

    def answer(self, data: dict) -> dict:
        do = data.get('do')
        if do not in ('look', 'install', 'itself') or (do == 'itself' and (not isinstance(data.get('on'), bool))):
            return {'ok': False, 'error': 'look now, install, or the switch?'}
        if not self.phone.on_stacks:
            return self.phone.ask('/renew', {'do': do, **({'on': data['on']} if do == 'itself' else {})}, timeout=10)
        if do == 'itself':
            self.phone.settings.set(new_delta=data['on'])
            self.helper.log('delta', 'new versions of delta go in by themselves' if data['on'] else 'new versions of delta wait for a press')
            self.pressed = self.pressed or (data['on'] and bool(self.kept.get('new')))
            return {'ok': True}
        if self.doing or self.helper.busy_with():
            return {'ok': False, 'error': 'it is at work already'}
        if not self.kept.get('since'):
            return {'ok': False, 'error': 'roblox has said nothing about a new version'}
        self.note(needs=None, bad=None, gets=None)
        self.pressed, self.go = (True, self.go or do == 'install')
        return {'ok': True}

    def step(self, words: str, n: int=0, of: int=0):
        self.doing = words
        with self.helper.onepress.lock:
            job = self.helper.onepress.job
            if job['busy'] and job['kind'] == 'renew':
                job.update(step=words, n=n or job['n'], of=of or job['of'])

    def ping(self, what: str, text: str):
        self.helper.log('delta', text)
        if what not in self.kept.get('told', []):
            self.note(told=[*self.kept.get('told', []), what][-20:])
            for _who, watch in self.phone.stacks._all()[:1]:
                watch.ask('/renew', {'do': 'tell', 'text': text})

    def bring(self, st: dict):
        up = st.get('update')
        if not isinstance(up, dict) or up.get('state') not in ('waits', 'needs', 'found') or (not self.phone.taken):
            return
        apk = self.helper.onepress.delta()
        has = apk and (named(apk['name']) or {'version': apk['version'], 'build': None})
        key = apk and f"{apk['name']}|{apk['mb']}"
        if not apk or has['version'] != apk['version'] or (not newer(has, up.get('have'))) or (key in self.kept.get('sent', [])):
            return
        self.note(sent=[*self.kept.get('sent', []), key][-5:])
        self.helper.log('delta', f"{apk['name']} goes from this pc's downloads to the phone")
        there = f"/sdcard/Download/Delta-{has['version']}-{has['build']:02d}.apk" if has['build'] is not None else '/sdcard/Download/delta-from-pc.apk'
        code, out = run_adb(self.phone.adb, 'push', apk['path'], there + '.part', serial=self.phone.taken, timeout=900)
        if code or run_adb(self.phone.adb, 'shell', f'mv {there}.part {there} && echo moved', serial=self.phone.taken)[1].strip() != 'moved':
            return self.helper.log('delta', f"it didn't get there: {hide(' '.join(out.split()))[-120:]}")
        self.phone.ask('/renew', {'do': 'look'}, timeout=10)

    def rows(self) -> dict[str, dict]:
        return {(a.get('stack') or {}).get('id'): a for a in self.phone.ask('/status', timeout=5).get('accounts') or []}

    def have(self) -> dict[str, dict]:
        out, known = ({}, self.phone.stacks.known())
        for who, info in dict(self.phone.stacks.on).items():
            if known.get(who, {}).get('ready'):
                try:
                    version = self.helper.onepress._stack_look(info)['version']
                except Stop:
                    continue
                if version:
                    put = known[who].get('delta') or {}
                    out[who] = {'version': version, 'build': put.get('build') if put.get('version') == version else None}
        return out

    def here(self, low: dict) -> dict | None:
        apk = self.helper.onepress.delta()
        if not apk:
            return None
        has = {**apk, 'build': (named(apk['name']) or {}).get('build')}
        return has if newer(has, low) and f"{apk['name']}|{apk['mb']}" not in [b['file'] for b in self.kept.get('bad', [])] else None

    def look(self, low: dict, may: bool):
        browser = signin_browser(self.phone.settings.get('browser'))
        if not browser.get('exe'):
            raise Needs('roblox has a new version. download delta for android, the rest goes by itself')
        times = self.kept.get('gets', {})
        got = self.visit(self.page(), max([low, *self.kept.get('bad', [])], key=rank), may and max(times.values(), default=0) < 2, self.into(), browser)
        if got.get('human'):
            raise Needs("delta's page wants to know whether you are a human. open it and download delta there, the rest goes by itself")
        if not got:
            raise Later("delta's page didn't say which version it has")
        self.note(seen=self.clock())
        if not newer(got, max([low, *self.kept.get('bad', [])], key=rank)):
            return self.note(new=None, needs=self.kept.get('needs') if self.kept.get('bad') else None)
        self.note(new={'version': got['version'], 'build': got['build']}, needs=None)
        if may and (not got['file']):
            which = f"{got['version']}-{got['build']}"
            self.note(gets={which: times.get(which, 0) + 1})
            raise Needs("there is a new delta, but its download didn't come through. open delta's page and download it, the rest goes by itself")
        return None

    def turn(self):
        if self.helper.busy_with() or self.helper.updating or (not self.helper.allowed()):
            return
        st = self.phone.ask('/status', timeout=5)
        if not self.phone.on_stacks:
            return self.bring(st)
        now, asked = (self.clock(), self.pressed)
        if not self.kept.get('since'):
            if not any((isinstance(a.get('update'), dict) for a in st.get('accounts') or [])) or now - (self.kept.get('done') or {}).get('at', 0) < 1800:
                return
            self.note(since=now, told=None, done=None, seen=None, looks=None, page=None)
            self.next = 0.0
            self.ping('new', 'roblox has a new version, so bluestacks needs a new delta. the games go on for some days, and it is looked for from now on')
        if not asked and now < self.next:
            return
        go, self.pressed, self.go, self.next = (self.go, False, False, now + self.AGAIN)
        have = self.have()
        if not have:
            return
        low = min(have.values(), key=rank)
        was = self.kept.get('was') or low
        if newer(low, was):
            return self.note(since=None, new=None, needs=None, was=None, seen=None)
        self.note(was=was)
        may = go or bool(self.itself)
        try:
            apk = self.here(low)
            if not apk and (asked or now >= self.kept.get('page', 0)):
                self.note(page=now + (self.LATER if self.kept.get('looks') else self.SOON), looks=self.kept.get('looks', 0) + 1)
                self.doing = 'looking for a new delta'
                self.look(low, may)
                apk = self.here(low)
            if not apk and (not self.kept.get('new')):
                return
            if apk:
                self.note(new={'version': apk['version'], 'build': apk['build']}, needs=None)
            if not may:
                return self.ping('found', f"delta has a new version ({self.kept['new']['version']}). it goes in when you say so on the helper's page")
            if apk:
                self.install(apk, have)
        except (Needs, Stop) as e:
            self.note(needs=hide(e), seen=self.clock())
            self.ping(str(e)[:60], f'the new delta needs you: {hide(e)}')
            self.next = self.clock() + self.SOON
        except Later as e:
            self.helper.log('delta', str(e))
            self.next = self.clock() + 600
        finally:
            self.doing = ''

    def install(self, apk: dict, have: dict[str, dict]):
        rows, one = (self.rows(), self.helper.onepress)
        first = self.kept.get('awaits')
        if first in rows and rows[first].get('enabled') and (not self.plays(rows[first])):
            raise Later(f"{self.name(first)} has the new delta and doesn't play yet")
        todo = sorted((w for w, v in have.items() if newer(apk, v) or (v['build'] is None and v['version'] == apk['version'] and apk['build'])), key=lambda w: (not self.plays(rows.get(w, {})), rows.get(w, {}).get('role') == 'main', rows.get(w, {}).get('slot', 99)))
        with one.lock:
            if one.job['busy']:
                raise Later('something else is being set up right now')
            one.job.update(busy=True, kind='renew', step='', n=0, of=len(todo), pct=None, hint='the others go on playing', lines=[], ok=None, error=None)
        why = None
        try:
            some = any((self.plays(rows.get(w, {})) for w in todo))
            for i, who in enumerate(todo, 1):
                self.exchange(who, apk, i, len(todo), some)
        except (Needs, Later, Stop) as e:
            why = hide(e)
            raise
        except Exception as e:
            why = f'it broke off ({type(e).__name__})'
            raise
        finally:
            one.versions.clear()
            with one.lock:
                one.job.update(busy=False, ok=why is None, error=why, hint='', count=one.job['count'] + 1)
        on = [a for w, a in self.rows().items() if w in self.phone.stacks.on and a.get('enabled')]
        words = f'the new delta is in, {sum(map(self.plays, on))} of {len(on)} accounts play again'
        self.note(since=None, seen=None, new=None, needs=None, was=None, awaits=None, done={'at': self.clock(), 'words': words})
        self.ping('done', words)

    def name(self, who: str) -> str:
        return self.phone.stacks.names.get(who, who)

    @staticmethod
    def plays(row: dict, within: float=60) -> bool:
        age = row.get('presence_age_s')
        return bool(row.get('enabled')) and age is not None and (age < within) and (not row.get('disconnected'))

    def exchange(self, who: str, apk: dict, n: int, of: int, some: bool):
        label, words = (self.name(who), f'installing the new delta, {n} of {of}')
        info = self.phone.stacks.on.get(who)
        if not info:
            return
        self.step(words, n, of)
        one, serial, adb = (self.helper.onepress, info['serial'], self.phone.adb)
        there = one._stack_look(info)
        if there['free_mb'] is not None and there['free_mb'] < 3 * apk['mb']:
            raise Needs(f"{label} has {there['free_mb'] / 1024:.1f} gb of room and delta needs about {3 * apk['mb'] / 1024:.1f}. delete apps there that nobody needs, then press look now")
        kept = os.path.join(state_dir(), 'downloads', f"before-{re.sub('[^A-Za-z0-9_]', '', who)}.apk")
        os.makedirs(os.path.dirname(kept), exist_ok=True)
        lies = re.search('^package:(\\S+/base\\.apk)\\s*$', run_adb(adb, 'shell', f'pm path {PKG}', serial=serial, timeout=15)[1], re.M)
        if not lies or run_adb(adb, 'pull', lies[1], kept, serial=serial, timeout=600)[0] or (not os.path.isfile(kept)):
            raise Needs(f'there is no copy of the delta that is in {label} now, so nothing was changed there')
        if signers(kept) != signers(apk['path']):
            os.remove(kept)
            raise Needs(f"{apk['name']} is signed by somebody else than the delta in {label}, and android wouldn't take it over that one. nothing was changed there")
        began = self.clock()
        while True:
            row = self.rows().get(who, {})
            if not self.plays(row) or (row.get('safe') and (not row.get('visiting'))):
                break
            self.step(f"{words}. it waits until {row.get('name') or label} isn't busy")
            if self.clock() - began > self.BUSY:
                raise Later(f'{label} is busy for hours')
            self.sleep(self.PAUSE)
        wait, on = (self.plays(row) or (bool(row.get('enabled')) and (not some)), bool(row.get('enabled')))
        self.step(words)
        one._install(serial, apk['path'], f"bluestacks didn't install delta into {label}", [(w, s.format(label=label, android=there['android'])) for w, s in STACK_SAYS])
        began = self.clock()
        self.phone.stacks.note(who, delta={'version': apk['version'], 'build': apk['build']})
        self.helper.log('bluestacks', f"{apk['name']} is in {label}")
        if on:
            self.start(who)
        key, until = (False, began + self.BACK)
        while wait:
            self.sleep(self.PAUSE)
            row = self.rows().get(who, {})
            if self.plays(row, min(60, self.clock() - began - 10)):
                break
            if row.get('needs_key') and (not key):
                key, until = (True, began + self.KEY)
                self.step(f'{words}. {label} waits for a delta key')
                self.ping('key', f'the new delta is in {label}, and it wants a new key there. the others get it when {label} plays')
            if self.clock() > until:
                if key:
                    self.note(awaits=who)
                    raise Needs(f'the new delta wants a new key in {label}. the others get the new one when it plays')
                self.put_back(who, label, serial, kept, apk)
        os.remove(kept)

    def start(self, who: str):
        watch = self.phone.stacks.watches.get(who)
        if watch:
            watch.ask('/control', {'action': 'launch', 'account': '1', 'force': True, 'by': 'new delta'}, timeout=60)

    def put_back(self, who: str, label: str, serial: str, kept: str, apk: dict):
        self.step(f"{label} didn't come back with the new delta, it gets the old one again")
        self.note(bad=[*self.kept.get('bad', []), {'file': f"{apk['name']}|{apk['mb']}", 'version': apk['version'], 'build': apk['build']}][-10:])
        code, out = run_adb(self.phone.adb, 'install', '-r', '-d', '-g', kept, serial=serial, timeout=300)
        self.start(who)
        if code or 'Success' not in out:
            raise Needs(f"{label} doesn't play with the new delta, and android doesn't take the old one back. the others keep the old one")
        self.phone.stacks.note(who, delta=None)
        os.remove(kept)
        raise Needs(f"{label} didn't play with the new delta within {self.BACK // 60} minutes, so it has the old one again. the others keep theirs too")

    def follow(self):
        while True:
            time.sleep(self.EVERY)
            try:
                self.turn()
            except Exception as e:
                self.helper.log('delta', f'it broke off ({type(e).__name__})')
                self.next = self.clock() + 600
