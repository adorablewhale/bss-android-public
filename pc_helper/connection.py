import os
import re
import threading
import time
from bss_android.device import run_adb
from pc_helper import bluestacks
from pc_helper.stacks import ADB_PORT
SLOW = 1.5
SAY = {'phone': {'no-adb': 'adb is missing on this pc', 'adb-broken': "adb on this pc doesn't answer", 'gone': "adb doesn't reach the phone", 'no-device': 'no phone is connected', 'choose': 'more than one phone is connected', 'unauthorized': "the phone hasn't allowed this pc yet", 'offline': "the phone is there, but doesn't answer adb"}, 'stacks': {'no-adb': 'adb is missing on this pc', 'adb-broken': "adb on this pc doesn't answer", 'no-stacks': "bluestacks 5 isn't on this pc", 'stacks-off': 'adb is switched off in bluestacks', 'stacks-starts': 'bluestacks is starting', 'stacks-closed': 'bluestacks is closed'}}
RAW = {'device': 'connected', 'offline': 'offline. it is there, but says nothing', 'unauthorized': "unauthorized. the phone hasn't allowed this pc yet", 'authorizing': 'authorizing. one moment', None: 'not there'}
JOBS = {'setup': 'setting up the phone', 'copies': 'making the copies of roblox', 'adb': 'getting adb for this pc', 'stack_setup': 'setting up bluestacks'}
YOURS = {'unauthorized': "allow this pc on the phone's screen", 'choose': 'pick your phone above', 'no-adb': 'adb is missing, the step above gets it', 'no-stacks': 'bluestacks is missing, the step above says where it is', 'stacks-off': 'switch on android debug bridge in bluestacks', 'stacks-closed': 'open bluestacks'}
LAST = 10

def plain(parts: list) -> str:
    words = {'ago': lambda s: f'{s:.0f} s ago', 'for': lambda s: f'{s:.0f} s', 'in': lambda s: f'in {s:.0f} s', 'at': lambda _s: 'a time'}
    return ''.join((p if isinstance(p, str) else ''.join((words[k](v) for k, v in p.items())) for p in parts))

def ms(s: float) -> str:
    return f'{s * 1000:.0f} ms' if s < 1 else f'{s:.1f} s'

def names(some: list[str]) -> str:
    return ' and '.join([', '.join(some[:-1]), some[-1]] if len(some) > 1 else some)

class Connection:

    def __init__(self, helper):
        self.helper, self.phone = (helper, helper.phone)
        self.known: dict = {}
        self.asked: dict = {}

    def tell(self, _data=None) -> dict:
        if not self.phone.way:
            return {'ok': True, 'way': None}
        line = self._stacks() if self.phone.on_stacks else self._phone()
        doing = self.doing()
        return {'ok': True, 'way': self.phone.way, 'windows': [], 'note': '', 'means': [], 'act': None, **line, 'doing': doing or [self._waits()], 'brief': doing[0] if doing else [], 'did': self.helper.last_deeds(LAST)}

    def again(self, data) -> dict:
        if data.get('do') != 'again' or not self.phone.way:
            return {'ok': False, 'error': 'look again?'}
        res = self.phone.again()
        self.helper.log('adb', res.get('error') or res['note'])
        return res

    def learn(self, key, *args, serial: str | None=None) -> str:
        if key not in self.known and time.monotonic() - self.asked.get(key, -99) > 60 and self.phone.adb:
            self.asked[key] = time.monotonic()

            def ask(adb=self.phone.adb):
                code, out = run_adb(adb, *args, serial=serial)
                if not code and out.strip():
                    self.known[key] = out
            threading.Thread(target=ask, daemon=True).start()
        return self.known.get(key, '')

    def android(self, key, serial: str) -> tuple[str, str]:
        rows = [r.strip() for r in self.learn(key, 'shell', 'getprop ro.build.version.release; getprop ro.product.model', serial=serial).splitlines() if r.strip()]
        return (rows[0], rows[1] if len(rows) > 1 else '') if rows and re.fullmatch('\\d[\\w.]{0,9}', rows[0]) else ('', '')

    def adb_row(self) -> list[dict]:
        if not self.phone.adb:
            return [{'k': 'adb on this pc', 'v': ['not found']}]
        said = self.learn(self.phone.adb, 'version')
        found = re.findall('(?im)^(?:android debug bridge )?version (\\d[\\w.]*)', said)
        return [{'k': 'adb on this pc', 'v': [f"version {found[0]}{(f' ({found[1]})' if len(found) > 1 else '')}, " if found else '', self.phone.adb], 'exact': True}]

    def apart(self) -> str:
        port = os.environ.get(ADB_PORT)
        return f'another program on this pc brings an adb of another version, so the one of the helper works beside it on a port of its own ({port}).' if port else ''

    def _phone(self) -> dict:
        p, heard, state = (self.phone, self.phone.heard, self.phone.state)
        over = bool(p.serial and ':' in p.serial)
        there = heard.at is not None and (not heard.away)
        out = {'mood': 'good', 'facts': self._phone_facts(over, there)}
        if not p.url and state == 'looking':
            return {**out, 'mood': 'part', 'say': ['looking for the phone']}
        if not p.url and state != 'ok':
            call = p.calls_in()
            out.update(mood='bad', act='adb' if state == 'no-adb' else None if state in ('choose', 'no-way') else 'call' if over else 'look', say=[SAY['phone'].get(state, 'looking for the phone'), *([' since ', {'at': int(p.lost)}] if p.lost and p.last else []), *([', trying again ', {'in': round(call, 1)}] if call is not None else [])])
            return {**out, 'means': [p.words() + (' if it is another one now, type that in above' if state == 'gone' and over else '')]}
        way = 'the phone answers' if p.url else 'adb is connected'
        if heard.at is None and (not heard.away):
            return {**out, 'mood': 'part', 'say': [f"{('the phone' if p.url else 'adb is connected, the phone part')} is being asked"]}
        if not there:
            lost = "the phone doesn't answer" if p.url else "adb is connected, but the phone part doesn't answer"
            return {**out, 'mood': 'bad', 'act': 'look' if p.url else 'start', 'say': [lost, *([' since ', {'at': int(heard.away)}] if p.last else [])], 'means': [f'{heard.words}. the games on the phone stay open, but nobody opens one again that closes']}
        if p.old:
            return {**out, 'mood': 'bad', 'say': ['the phone answers, but its part of bss is too old for this helper'], 'means': ['update it with the button above. that takes a few minutes, and your accounts stay']}
        if heard.waits > 3:
            return {**out, 'mood': 'part', 'say': [f'{way}, but it has been asked for ', {'for': round(heard.waits, 1)}, ' now'], 'means': [self._slow('the phone')]}
        if heard.took >= SLOW:
            return {**out, 'mood': 'part', 'say': [f'{way}, but slowly: ', {'ago': round(heard.ago, 1)}, f' after {ms(heard.took)}'], 'means': [self._slow('the phone')]}
        return {**out, 'say': [f'{way}, answered ' if not p.url else 'the phone answered ', {'ago': round(heard.ago, 1)}]}

    @staticmethod
    def _slow(who: str) -> str:
        return f'{who} is busy, or the network between it and this pc is slow. the games are looked after on the phone itself, so they go on. there is nothing to do as long as answers come'

    def _phone_facts(self, over: bool, there: bool) -> list[dict]:
        p, heard, last = (self.phone, self.phone.heard, self.phone.last)
        serial = p.taken or p.serial
        rows = []
        if p.url:
            rows.append({'k': 'address', 'v': [f'{p.url}, straight and without adb'], 'exact': True})
        elif serial:
            rows.append({'k': 'address', 'v': [serial if ':' in serial else f'on a cable, {serial}'], 'exact': True})
        if not p.url and p.adb:
            d = next((d for d in p.devices if d['serial'] == serial), None) if serial else None
            rows.append({'k': 'adb says', 'v': [RAW.get(d and d['state'], (d or {}).get('state'))] if serial else [f"{len(p.devices) or 'no'} device{('s' if len(p.devices) > 1 else '')}"]})
            ago, took = min(((h.ago, h.took) for h in (heard, p.adb_heard) if h.ago is not None and (h is not heard or p.state == 'ok')), default=(None, 0))
            if p.state == 'ok' or ago is None:
                rows.append({'k': 'last answer over adb', 'v': [{'ago': round(ago, 1)}, f', it took {ms(took)}'] if ago is not None else ['none yet']})
            else:
                rows.append({'k': 'last answer of adb', 'v': [{'ago': round(ago, 1)}, ', from this pc and not from the phone']})
            version, model = self.android(serial, serial) if p.state == 'ok' else ('', '')
            model = model or str((d or {}).get('model') or '').replace('_', ' ')
            if version or model:
                rows.append({'k': 'the phone', 'v': [', '.join(filter(None, [f'android {version}' if version else '', model]))], 'exact': True})
        rights = last.get('rights')
        if rights is not None and there:
            rows.append({'k': 'root', 'v': [{'root': 'yes, the phone part has it', 'adb': 'no. it works with the rights of adb, that is enough'}.get(rights, 'no, and nothing else either. set the phone up again')]})
        up = (last.get('daemon') or {}).get('up_s')
        if there and p.old:
            rows.append({'k': 'the phone part', 'v': ['too old, answered ', {'ago': round(heard.ago, 1)}]})
        elif there:
            rows.append({'k': 'the phone part', 'v': ['runs', *([' for ', {'for': up + heard.ago}] if isinstance(up, int) else []), f", version {last.get('version') or 'unknown'}, answered ", {'ago': round(heard.ago, 1)}]})
        elif heard.ago is not None or p.state == 'ok':
            rows.append({'k': 'the phone part', 'v': ['no answer', *([', the last one came ', {'ago': round(heard.ago, 1)}] if heard.ago is not None else [])]})
        return rows if p.url else rows + self.adb_row()

    def _stacks(self) -> dict:
        p, s, state = (self.phone, self.phone.stacks, self.phone.state)
        found = bluestacks.look()
        switch = [{'k': 'android debug bridge', 'v': ['on. the switch counts for every window' if found['adb'] else 'off']}] if found else []
        ago = p.adb_heard.ago
        facts = switch + ([{'k': 'last answer of adb', 'v': [{'ago': round(ago, 1)}, f', it took {ms(p.adb_heard.took)}']}] if ago is not None else []) + self.adb_row()
        windows = [self._window(who, found) for who in self._windows()]
        out = {'mood': 'good', 'facts': facts, 'windows': windows, 'note': f'adb only talks inside this pc here, nothing of it goes into a network. {self.apart()}'.strip()}
        if state == 'looking':
            return {**out, 'mood': 'part', 'say': ['looking for bluestacks']}
        if state != 'ok':
            return {**out, 'mood': 'part' if state == 'stacks-starts' else 'bad', 'act': 'adb' if state == 'no-adb' else 'look', 'means': [p.words()], 'say': [SAY['stacks'].get(state, 'looking for bluestacks'), *([' since ', {'at': int(p.lost)}] if p.lost and p.last else [])]}
        on = [w for w in windows if w['on']]
        if not on:
            return {**out, 'mood': 'part', 'say': ['bluestacks is closed'], 'means': ['its windows are set up, but none is open. open one with the button on its card']}
        silent = next((w for w in on if w['silent']), None)
        if silent:
            return {**out, 'mood': 'bad', 'act': 'start', 'say': [f"adb is connected, but {silent['name']} gives no answer"], 'means': [silent['silent']]}
        slow = max(on, key=lambda w: w['took'])
        if slow['took'] >= SLOW:
            return {**out, 'mood': 'part', 'say': [f"adb is connected, but {slow['name']} is slow: {ms(slow['took'])} for an answer"], 'means': ['this pc or that window has a lot to do. the games go on, and closing other programs helps']}
        how = f' to {len(on)} of {len(windows)} windows' if len(on) < len(windows) else f' to {len(on)} windows' if len(on) > 1 else ''
        return {**out, 'mood': 'part' if len(on) < len(windows) else 'good', 'say': [f'adb is connected{how}, answered ', {'ago': round(ago or 0, 1)}]}

    def _windows(self) -> list[str]:
        known = self.phone.stacks.known()
        return sorted((w for w, k in known.items() if k.get('ready') or w in self.phone.stacks.on), key=lambda w: known[w]['slot'])

    def _window(self, who: str, found: dict | None) -> dict:
        p, s = (self.phone, self.phone.stacks)
        on, watch, kept = (who in s.on and p.state == 'ok', s.watches.get(who), s.known().get(who, {}))
        d = next((d for d in p.devices if d.get('stacks') == who), None)
        port = next((x['port'] for x in (found or {'phones': []})['phones'] if x['id'] == who), None)
        heard, last = (watch.heard, watch.last) if watch and on else (None, {})
        android = last.get('android') or {}
        there = bool(heard and heard.at and (not heard.away))
        silent = heard.words or 'it gives no answer' if heard and heard.away and (time.time() - heard.away > 10) else ''
        rows = [{'k': 'adb says', 'v': [RAW.get(d and d['state'], (d or {}).get('state')) if on or d else 'closed']}]
        if on:
            if port:
                rows.append({'k': 'port', 'v': [f'{port}, another one after every start']})
            version = self.android((who, s.on[who]['serial']) if who in s.on else who, d['serial'])[0] if d else ''
            if version:
                rows.append({'k': 'android', 'v': [version]})
            if android.get('ago') is not None and there:
                rows.append({'k': 'last answer', 'v': [{'ago': round(android['ago'] + heard.ago, 1)}, f", it took {ms(android.get('ms', 0) / 1000)}"]})
            up = (last.get('daemon') or {}).get('up_s')
            rows.append({'k': 'looked after', 'v': ['for ', {'for': up + heard.ago}, f", version {last.get('version')}"] if there and isinstance(up, int) else ['not yet, set it up first' if not kept.get('ready') else silent or 'it is just beginning']})
        return {'name': s.names.get(who, who), 'on': on, 'facts': rows, 'silent': silent, 'took': android.get('ms', 0) / 1000 if there else 0.0}

    def doing(self) -> list[list]:
        h, p, out = (self.helper, self.phone, [])
        rows = p.last.get('accounts') or []
        called = lambda slot: h.called(f'slot {slot}')
        job = h.onepress.snapshot()
        if job['busy']:
            out.append([f"{JOBS.get(job['kind'], 'setting something up')}: {job['step']}" + (f", step {job['n']} of {job['of']}" if job['of'] else '')])
        if h.signing['busy']:
            out.append([f"waiting for you: sign {called(h.signing['slot'])} in to roblox, in the window of {h.signing['browser'] or 'your browser'}"])
        if h.updating:
            out.append(['putting another version of the helper in place'])
        key = h.getkey.snapshot()
        if key['busy']:
            yours = key['step'].startswith('your turn: ')
            out.append([f"waiting for you: {key['step'][11:]}" if yours else f"getting a delta key for {called(key['slot'])}: {key['step']}"])
        for slot in list(h.opening):
            out.append([f"opening {('the window of ' + called(slot) if slot else 'bluestacks')}, its android needs about half a minute"])
        if p.state != 'ok' and (not p.url) or p.heard.away or p.old or (not p.last):
            return out
        on = [a for a in rows if a.get('enabled') and (a.get('has_cookie') or a.get('userId') or a.get('process')) and ((a.get('stack') or {'state': 'ok'})['state'] == 'ok')]
        for a in on:
            back = a.get('back')
            if isinstance(back, dict) and (not a.get('needs_key')):
                out.append([f"opening {called(a['slot'])} again: {back.get('why') or 'it was gone'} ", {'ago': back.get('ago', 0) + (p.heard.ago or 0)}, f", try {back['try']}" if back.get('try', 1) > 1 else ''])
        asks = {'wants a delta key': [a for a in rows if a.get('needs_key') and (not key['busy'])], 'has to sign in to roblox again': [] if h.signing['busy'] else [a for a in rows if a.get('logged_out')], 'wants to be logged in with discord': [a for a in rows if (a.get('login') or {}).get('state') == 'waits' or (a.get('login') or {}).get('window')], 'asks you something': [a for a in rows if a.get('consent')]}
        for what, some in asks.items():
            if some:
                out.append([f"waiting for you: {names([called(a['slot']) for a in some])} {(what if len(some) == 1 else what.replace('wants', 'want').replace('asks', 'ask').replace('has', 'have'))}"])
        watch = p.last.get('watch') if isinstance(p.last.get('watch'), dict) else {}
        if not on:
            why = 'every window is closed' if p.on_stacks and (not p.stacks.on) else 'no game is switched on' if any((a.get('userId') or a.get('has_cookie') for a in rows)) else 'nobody plays here yet'
            return out or [[f'{why}, so there is nothing to watch']]
        now = [f"watching {len(on)} game{('s' if len(on) > 1 else '')}"]
        if isinstance(watch.get('ago'), (int, float)) and watch.get('every'):
            now += [', looks again ', {'in': round(max(0, watch['every'] - watch['ago'] - (p.heard.ago or 0)), 1)}]
        return [*out, now]

    def _waits(self) -> list:
        p = self.phone
        if p.state in YOURS and (not p.url):
            return [f'waiting for you: {YOURS[p.state]}']
        call = p.calls_in()
        if call is not None:
            return ['calling the phone again ', {'in': round(call, 1)}]
        if p.old:
            return ["waiting for you: update the phone's part, with the button above"]
        what = 'bluestacks' if p.on_stacks else 'the phone part' if p.url or p.state == 'ok' else 'the phone'
        return [f"{('asking' if p.state == 'ok' or p.url else 'looking for')} {what} every few seconds"]
