import collections
import hashlib
import http.client
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from bss_android import logbook
from bss_android.common import VERSION
from pc_helper import bluestacks
from pc_helper.connection import JOBS
from pc_helper.login import MAX_ANSWER, SILENT, read_up_to
from pc_helper.phone import hide, state_dir
PATH = '/api/helper/report'
ASKED = 1
WAYS = {'stacks': 'bluestacks', 'phone': 'ugphone'}
PANELS = ('seen', 'hidden', 'not seen')
WRONG = re.compile("broke|crash|fail|refus|wrong|n't\\b|error|missing|gone|no answer|\\bnot (?:opened|closed|done|started|saved|taken)|too (?:long|little|old)", re.I)
OURS = re.compile('(?:pc_helper|bss_android)/\\w+\\.py')
RUN = re.compile('[0-9a-f]{8,16}')
FACTS = ('windows', 'bluestacks', 'android', 'screen', 'delta', 'browser', 'games', 'key_panel', 'link', 'eco')
BYTE = '(?:25[0-5]|2[0-4]\\d|1?\\d?\\d)'
HEX = '[0-9a-f]{1,4}'
MORE = ((re.compile('\\b((?:set-)?cookie)[\\"\']?\\s*[:=].*', re.I), '\\1: (hidden)'), (re.compile('\\bbearer\\s+[^\\s\\"\',;]+', re.I), 'bearer (hidden)'), (re.compile('\\b(pass(?:word|wd)?|pwd|secret|\\w*token|authorization|api[ _-]?key|\\w*(?:link|access|server)code)\\b[\\"\']?\\s*[:=]\\s*(?:\\"[^\\"]*\\"|\'[^\']*\'|[^\\s,;\\"\']+)', re.I), '\\1: (hidden)'), (re.compile('\\broblox[\\w-]*:(?=\\S)\\S+', re.I), '(link)'), (re.compile('(?<![\\w.@/\\\\-])(?!(?:com|org|net|io)\\.)(?:[\\w-]+\\.)+[a-z]{2,}(?::\\d+)?/\\S*', re.I), '(link)'), (re.compile('(?<![^\\s@<>\\"\'(])[^\\s@<>\\"\'(]+@[^\\s@<>\\"\')]+'), '(mail)'), (re.compile('\\b(?:bs[hsv]_[\\w-]{12,}|eyJ[\\w.-]{8,})'), '(hidden)'), (re.compile('(?<![\\w-])(?:(?=[\\w-]*\\d)|(?=[\\w-]*[a-z])(?=[\\w-]*[A-Z]))[\\w-]{24,}'), '(hidden)'), (re.compile('\\d{15,}'), '(number)'), (re.compile('\\b[a-z]:[\\\\/]+users[\\\\/]+[^\\\\/:*?\\"\'<>|]+(?:[\\\\/]+|(?=[:*?\\"\'<>|])|$)', re.I), lambda _: '~\\'), (re.compile('(?<![\\w.~])/(?:home|users)/[^/\\s:\\"\']+', re.I), '~'), (re.compile('(?<![\\w\\\\:~])\\\\\\\\[^\\\\\\s]+'), lambda _: '\\\\(pc)'), (re.compile('\\b(?:DESKTOP|LAPTOP|WIN)-[A-Z0-9]{5,12}\\b', re.I), '(pc)'), (re.compile(f'(?<![\\d.])(?!127\\.0\\.0\\.1(?!\\d|\\.\\d))(?:{BYTE}\\.){{3}}{BYTE}(?!\\d|\\.\\d)'), '(address)'), (re.compile(f'(?<![\\w:])(?:(?:{HEX}:){{5,7}}{HEX}|(?=[0-9a-f:]*[0-9a-f])(?:{HEX}(?::{HEX})*)?::(?:{HEX}(?::{HEX})*)?)(?:%\\w+)?(?![\\w:])', re.I), '(address)'))
TOO_LONG = 4000

def this_pc() -> dict[str, str]:
    out = {}
    user = os.path.basename(os.path.expanduser('~'))
    for name in (user, os.environ.get('USERNAME')):
        if name and len(name) >= 4 and (not re.fullmatch('(?:user|admin|owner|guest|public|games?|gamer|player|phone|roblox|windows?|helper|delta)\\w?', name, re.I)):
            out[name] = '(name)'
    for name in (os.environ.get('COMPUTERNAME'), socket.gethostname()):
        if name and len(name) >= 3:
            out[name] = '(pc)'
    return out

def clean(text, names: dict[str, str] | None=None) -> str:
    text = str(text)
    if len(text) > TOO_LONG:
        text = re.sub('\\S*$', '', text[:TOO_LONG])
    text = ''.join((c for c in ' '.join(text.split()) if c.isprintable()))
    text = logbook.hide(hide(text))
    home = os.path.expanduser('~')
    if len(home) > 3:
        text = re.sub('[\\\\/]+'.join(map(re.escape, re.split('[\\\\/]+', home))) + '(?!\\w)', '~', text, flags=re.I)
    for what, instead in MORE:
        text = what.sub(instead, text)
    names = {k.lower(): v for k, v in (names or {}).items() if k}
    if names:
        text = re.sub('(?<!\\w)(?:' + '|'.join(map(re.escape, sorted(names, key=len, reverse=True))) + ')(?!\\w)', lambda m: names[m[0].lower()], text, flags=re.I)
    return text.encode('utf-8', 'replace').decode()

def place(e: BaseException) -> str:
    at, tb = ([], e.__traceback__)
    while tb:
        file = OURS.search(tb.tb_frame.f_code.co_filename.replace('\\', '/'))
        if file:
            at.append(f'{file[0]}:{tb.tb_lineno} {tb.tb_frame.f_code.co_name}')
        tb = tb.tb_next
    return ', from '.join(at[:-3:-1])

def windows() -> str | None:
    v = sys.getwindowsversion() if hasattr(sys, 'getwindowsversion') else None
    return f'{(11 if v.build >= 22000 else v.major)} ({v.build})' if v else None

def panel(account: dict) -> str:
    said = account.get('key_panel', bool(account.get('needs_key')))
    return said if said in PANELS else 'hidden' if said is None else 'seen' if said else 'not seen'

def person(helper) -> str | None:
    site = helper.site
    st = site.state() if site and helper.allowed() else {}
    return hashlib.sha256(str(st.get('person') or '').encode('utf-8', 'replace')).hexdigest()[:16] if st.get('state') in ('in', 'resting') else None

class Reports:
    MOST, LESS = (2000, 1800)
    PART, BYTES = (300, 60000)
    EVERY, SOON, APART, REST = (300, 20, 60, 3600)
    SAME, OFTEN = (600, 5)
    TICK, QUICK = (1.0, 1.8)
    TIMEOUT = 10

    def __init__(self, helper, folder: str | None=None):
        self.helper, self.folder = (helper, folder or os.path.join(state_dir(), 'reports'))
        self.lock = threading.Lock()
        self.sending = threading.Lock()
        self.closing = threading.Event()
        self.run = {'run': helper.run, 'version': VERSION, 'way': None, 'who': None, 'facts': {}, 'lines': []}
        self.runs = [self.run]
        self.recent = collections.deque(maxlen=60)
        self.n = 0
        self.file = None
        self.on: bool | None = None
        self.who: str | None = None
        self.kept: tuple = (None, {})
        self.often: dict[tuple, list] = {}
        self.steps: dict[str, tuple] = {}
        self.due, self.soon, self.last = (time.monotonic() + self.SOON, None, -99.0)
        self.rest: tuple = (0.0, None)
        self.every, self.most = (self.EVERY, self.PART)
        self.names = this_pc()
        self.hear('helper', f'version {VERSION} was started')

    def _person(self) -> str | None:
        return person(self.helper)

    def _kept(self) -> dict:
        path = os.path.join(self.folder, 'answer.json')
        try:
            at = os.stat(path).st_mtime_ns
            if at != self.kept[0]:
                with open(path, encoding='utf-8') as f:
                    kept = json.load(f)
                self.kept = (at, kept if isinstance(kept, dict) else {})
        except FileNotFoundError:
            self.kept = (None, self.kept[1] if self.kept[0] is None else {})
        except (OSError, ValueError):
            self.kept = (self.kept[0], {})
        return self.kept[1]

    def _agree(self) -> bool | None:
        who, kept = (self._person(), self._kept())
        on = kept['yes'] is True if who and kept.get('who') == who and (kept.get('asked') == ASKED) and ('yes' in kept) else None
        with self.lock:
            if who and self.who and (who != self.who):
                self._drop()
            self.who = self.run['who'] = who or self.who
            was, self.on = (self.on, on)
            if on and was is False:
                self._drop()
            if on and (not was):
                self._write(self.run)
            elif on is False and was is not False:
                self._drop()
        return on

    def tell(self, _data=None) -> dict:
        on = self._agree()
        facts = self._facts()
        with self.lock:
            return {'ok': True, 'on': on is True, 'asks': on is None, 'version': VERSION, 'way': WAYS.get(self.helper.phone.way), 'run': self.run['run'], 'facts': facts, 'lines': list(self.recent)}

    def answer(self, data) -> dict:
        do, who = (data.get('do'), self._person())
        if do not in ('yes', 'no', 'delete') or not who:
            return {'ok': False, 'error': 'yes or no?' if who else 'log in with discord first'}
        if do == 'delete':
            return self._delete()
        saved = self._keep({'yes': do == 'yes', 'who': who, 'asked': ASKED})
        if self._agree():
            self.rest, self.soon = ((0.0, None), time.monotonic() + self.SOON)
        return {**self.tell(), **({} if saved else {'note': "it couldn't be saved on this pc, so it holds until the helper is closed"})}

    def _keep(self, kept: dict) -> bool:
        path = os.path.join(self.folder, 'answer.json')
        try:
            os.makedirs(self.folder, exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8') as f:
                json.dump(kept, f)
            os.replace(path + '.tmp', path)
            self.kept = (os.stat(path).st_mtime_ns, kept)
            return True
        except OSError:
            try:
                os.remove(path)
            except OSError:
                pass
            self.kept = (None, kept)
            return False

    def hear(self, who: str, what: str, ago: float=0, e: BaseException | None=None):
        try:
            self._hear(who, what, ago, e or sys.exc_info()[1])
        except Exception as own:
            self._own(own)

    def broke(self, e: BaseException, words: str):
        self.hear('helper', f'{words}: {type(e).__name__}', e=e)

    def _own(self, e: BaseException):
        try:
            self._hear('reports', f'it broke off: {type(e).__name__}', 0, e)
        except Exception:
            pass

    def _names(self) -> dict[str, str]:
        p = self.helper.phone
        there = [str(x).split('://')[-1].rsplit(':', 1)[0] for x in (p.serial, p.taken, p.url, *(d.get('serial') for d in list(p.devices))) if x]
        return {**{x: '(address)' for x in there if len(x) > 3 and (not re.match('emulator-|localhost$|127\\.0\\.0\\.1$', x))}, **self.names}

    def _hear(self, who: str, what: str, ago: float, e: BaseException | None):
        names, what = (self._names(), str(what))
        at = place(e) if e and type(e).__name__ in what else ''
        at = at and f' in {at}'
        who, what = (clean(who, names)[:40], clean(what, names))
        now = time.monotonic()
        with self.lock:
            more = self._again((who, what), now)
            if more is None:
                return
            what = what[:max(0, 300 - len(at) - len(more))] + at + more
            self.n += 1
            line = {'n': self.n, 't': int(time.time() - ago), 'who': who, 'what': what[:300]}
            self.run['lines'].append(line)
            self.recent.append(line)
            self._cut()
            if self.on:
                self._append(line)
            if WRONG.search(what):
                self.soon = self.soon or max(now + self.SOON, self.last + self.APART)

    def _again(self, line: tuple, now: float) -> str | None:
        if len(self.often) > 500:
            self.often = {k: v for k, v in self.often.items() if now - v[0] < self.SAME}
        since, times = self.often.get(line, (now, 0))
        if now - since >= self.SAME:
            self.often[line] = [now, 1]
            return f' ({times - self.OFTEN} times more before this)' if times > self.OFTEN else ''
        self.often[line] = [since, times + 1]
        return '' if times < self.OFTEN else None

    def _steps(self):
        h, p = (self.helper, self.helper.phone)
        key, job, update = (h.getkey.snapshot(), h.onepress.snapshot(), h.updater.state() if h.updater else {})
        now = {'key': (f"slot {key['slot']}", f"delta key: {key['step']}") if key['busy'] and key['step'] else None, 'job': (h.games, f"{JOBS.get(job['kind'], 'at work')}: {job['step']}") if job['busy'] and job['step'] else None, 'update': ('update', str(update['error'])) if update.get('error') else None, 'way': ('adb', 'it is there' if p.state == 'ok' else p.words()) if p.way and p.state != 'looking' and (not p.last) else None}
        now |= {f"panel {a.get('slot')}": (f"slot {a.get('slot')}", f"delta's key panel: {panel(a)}") for a in p.last.get('accounts') or [] if a.get('process')}
        with self.lock:
            said = {line['who']: line['what'] for line in self.recent}
        for name, line in now.items():
            if line and line != self.steps.get(name) and (said.get(line[0]) != clean(line[1], self._names())):
                self.hear(*line)
        self.steps = now

    def crashes(self):
        whole, thread = (sys.excepthook, threading.excepthook)

        def main(kind, e, tb):
            if not issubclass(kind, KeyboardInterrupt):
                self.broke(e, 'it crashed')
            whole(kind, e, tb)

        def part(args):
            if args.exc_value and (not isinstance(args.exc_value, SystemExit)):
                self.broke(args.exc_value, 'a part of it crashed')
            thread(args)
        sys.excepthook, threading.excepthook = (main, part)

    def _path(self, run: dict) -> str:
        return os.path.join(self.folder, run['run'] + '.jsonl')

    def _shut(self):
        file, self.file = (self.file, None)
        if file:
            file.close()

    def _write(self, run: dict):
        path = self._path(run)
        if run is self.run:
            self._shut()
        try:
            if run is not self.run and (not run['lines']):
                os.remove(path)
                return
            os.makedirs(self.folder, exist_ok=True)
            with open(path + '.tmp', 'w', encoding='utf-8', newline='\n') as f:
                for row in ({k: v for k, v in run.items() if k != 'lines'}, *run['lines']):
                    f.write(json.dumps(row) + '\n')
            os.replace(path + '.tmp', path)
            if run is self.run and (not self.closing.is_set()):
                self.file = open(path, 'a', encoding='utf-8', newline='\n')
        except OSError:
            pass

    def _append(self, row: dict):
        if not self.file:
            return self._write(self.run)
        try:
            self.file.write(json.dumps(row) + '\n')
            self.file.flush()
        except (OSError, ValueError):
            pass

    def _cut(self):
        over = sum((len(r['lines']) for r in self.runs)) - self.MOST
        if over <= 0:
            return
        over += self.MOST - self.LESS
        for run in list(self.runs):
            n = min(over, len(run['lines']))
            del run['lines'][:n]
            over -= n
            if n and self.on:
                self._write(run)
            if run is not self.run and (not run['lines']):
                self.runs.remove(run)

    def _drop(self):
        self.run['lines'].clear()
        self.recent.clear()
        self.often.clear()
        self.runs = [self.run]
        self._shut()
        for path in self._others(own=True):
            try:
                os.remove(path)
            except OSError:
                pass

    def _others(self, own: bool=False) -> list[str]:
        try:
            names = [e for e in os.scandir(self.folder) if RUN.fullmatch(e.name.split('.')[0]) and e.name.endswith(('.jsonl', '.jsonl.tmp'))]
            return [e.path for e in sorted(names, key=lambda e: e.stat().st_mtime) if own or not e.name.startswith(self.run['run'])]
        except OSError:
            return []

    def _adopt(self):
        with self.lock:
            have = {self._path(r) for r in self.runs}
        for path in self._others():
            if path in have:
                continue
            try:
                os.replace(path, path)
                run = self._read(path)
                if not run or not run['lines']:
                    os.remove(path)
                    continue
            except OSError:
                continue
            with self.lock:
                if self.on:
                    self.runs.insert(-1, run)
                    self._cut()

    def _read(self, path: str) -> dict | None:
        if not path.endswith('.jsonl'):
            return None
        rows = []
        with open(path, encoding='utf-8', errors='replace') as f:
            for text in f:
                try:
                    row = json.loads(text)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    rows.append(row)
        run = {'run': os.path.basename(path)[:-6], 'version': '', 'way': None, 'who': None, 'facts': {}, 'lines': []}
        for row in rows:
            if 'n' not in row:
                run.update({k: row[k] for k in ('version', 'way', 'who', 'facts') if k in row})
            elif isinstance(row['n'], int) and isinstance(row.get('t'), int):
                run['lines'].append({'n': row['n'], 't': row['t'], 'who': clean(row.get('who'), self.names)[:40], 'what': clean(row.get('what'), self.names)[:300]})
        return run if run['who'] == self.who and isinstance(run['facts'], dict) else None

    def _facts(self) -> dict:
        h, p, st, out = (self.helper, self.helper.phone, self.helper.phone.last, {})
        rows, known = (st.get('accounts') or [], 'accounts' in st)
        panels = {panel(a) for a in rows if a.get('process')}
        who = next(iter(p.stacks.on), None) if p.on_stacks else None

        def android():
            serial = p.stacks.on[who]['serial'] if who else p.taken if p.state == 'ok' and (not p.on_stacks) else None
            return h.connection.android((who, serial) if who else serial, serial)[0] or None if serial else None
        for name, get in (('windows', windows), ('browser', lambda: (h.chosen_browser() or {}).get('name')), ('android', android), ('delta', lambda: h.onepress.versions.get(who, (0, None))[1]), ('games', lambda: sum((bool(a.get('process')) for a in rows)) if known else None), ('key_panel', lambda: next((x for x in PANELS if x in panels), None)), ('link', lambda: bool(st.get('vip_end') or any((a.get('has_vip') for a in rows))) if known else None), ('stack', lambda: getattr(bluestacks, 'facts', lambda _: {})(who) if who else {})):
            try:
                got = get()
            except Exception as e:
                self._own(e)
                continue
            out.update({k: v for k, v in got.items() if v is not None} if isinstance(got, dict) else {name: got})
        names = self._names()
        return {k: clean(out[k], names)[:80] if isinstance(out[k], str) else out[k] for k in FACTS if isinstance(out.get(k), (str, bool, int))}

    def _key(self) -> str | None:
        key = getattr(self.helper.site, 'key', None)
        return key if isinstance(key, str) else None

    def _rests(self) -> bool:
        return time.monotonic() < self.rest[0] and self._key() == self.rest[1]

    def _ask(self, method: str, raw: bytes | None=None, timeout: float=TIMEOUT) -> tuple[int, dict, float]:
        site, key = (self.helper.site, self._key())
        if not key:
            return (0, {}, 0)
        req = urllib.request.Request(site.site + PATH, raw, {'User-Agent': f'bss-helper/{VERSION}', 'Accept': 'application/json', 'Authorization': f'Bearer {key}', **({'Content-Type': 'application/json'} if raw else {})}, method=method)
        try:
            try:
                got = site.opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as e:
                got = e
            with got:
                after = str(got.headers.get('Retry-After') or '')
                try:
                    said = json.loads(read_up_to(got, MAX_ANSWER, timeout))
                except ValueError:
                    said = None
                fine = isinstance(said, dict)
                return (got.status if fine or got.status != 200 else 0, said if fine else {}, float(after) if after.isdecimal() else 0)
        except (OSError, http.client.HTTPException, AttributeError):
            return (0, {}, 0)

    def _turn(self, timeout: float=TIMEOUT, last: bool=False):
        with self.sending:
            facts = self.run['facts'] if last else self._facts()
            if self.on and (not last):
                self._adopt()
            with self.lock:
                if not self.on:
                    return
                way = WAYS.get(self.helper.phone.way)
                if (facts, way) != (self.run['facts'], self.run['way']):
                    self.run.update(facts=facts, way=way)
                    self._append({'facts': facts, 'way': way})
                run = self.run if self.run['lines'] else next((r for r in self.runs if r['lines']), None)
                if not run or not (run['way'] or way):
                    return
                lines = run['lines'][:self.most]
                head = {'v': 1, 'version': run['version'], 'way': run['way'] or way, 'run': run['run'], 'facts': run['facts']}
            while len((raw := json.dumps({**head, 'lines': lines}, ensure_ascii=False).encode())) > self.BYTES and len(lines) > 1:
                lines = lines[:len(lines) * 3 // 4]
            if not self._agree():
                return
            status, said, after = self._ask('POST', raw, timeout)
            with self.lock:
                now = self.last = time.monotonic()
                upto = said.get('upto')
                if status == 200 and isinstance(upto, int):
                    self._gone(run, min(upto, lines[-1]['n']))
                    every = said.get('every')
                    self.every, self.most = (min(3600, max(60, every)) if isinstance(every, int) else self.EVERY, self.PART)
                    self.due = now + (self.SOON if any((r['lines'] for r in self.runs)) else self.every)
                elif status in (400, 413):
                    if len(lines) == 1:
                        self._gone(run, lines[0]['n'])
                    self.most = max(1, len(lines) // 2)
                    self.due = now + self.APART
                elif status in (401, 403, 404):
                    self.rest = (now + self.REST, self._key())
                else:
                    self.rest = (now + min(self.REST, max(after, self.EVERY if status != 429 else self.APART)), self._key())

    def _gone(self, run: dict, upto: int):
        run['lines'] = [line for line in run['lines'] if line['n'] > upto]
        if self.on and any((r is run for r in self.runs)):
            self._write(run)
            if run is not self.run and (not run['lines']):
                self.runs.remove(run)

    def _delete(self) -> dict:
        with self.sending:
            status, said, _ = self._ask('DELETE')
        if status != 200:
            return {'ok': False, 'error': SILENT if not status else 'the site keeps no logs yet, so there is nothing to delete' if status == 404 else "beeswarm67.sbs doesn't know this login any more. log in again" if status == 401 else "the site didn't delete it. try again in a few minutes"}
        with self.lock:
            self._drop()
            if self.on:
                self._write(self.run)
        return self.tell()

    def follow(self):
        while not self.closing.wait(self.TICK):
            for part in (self._agree, self._steps, self._go):
                try:
                    part()
                except Exception as e:
                    self._own(e)

    def _go(self):
        now = time.monotonic()
        if self.on and (not self._rests()) and (now >= min(self.due, self.soon or self.due)):
            self.due, self.soon = (now + self.every, None)
            self._turn()

    def close(self):
        self.hear('helper', 'it closes')
        self.closing.set()
        if self.on and (not self._rests()):
            last = threading.Thread(target=self._last, daemon=True)
            last.start()
            last.join(self.QUICK)
        with self.lock:
            self._shut()
            if self.on and (not self.run['lines']):
                try:
                    os.remove(self._path(self.run))
                except OSError:
                    pass

    def _last(self):
        try:
            self._turn(self.QUICK, last=True)
        except Exception as e:
            self._own(e)
