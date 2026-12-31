import html
import json
import os
import re
import shlex
import threading
import time
from . import apk_cloner, procs, upkeep
from .alerts import ago
from .common import DATA_DIR, FAR, PUBLIC_BUILD, edit_config, find_account, load_state, run_root, save_state, write_private
from .windows import HANDS, raise_clones, ui_dump, user_idle
LOOK = "dumpsys window windows | grep -E '^ *Window #|^ *mAttrs=|^ *mHasSurface=|^ *mFrame='; dumpsys window | grep mCurrentFocus="

def lying(text: str) -> dict:
    out, front = ({}, '')
    for part in re.split('(?m)^ *(?=Window #)', text)[1:]:
        head = re.match('Window #\\d+:? Window\\{(\\w+) \\S+ (com\\.roblox\\.\\w+)/', part)
        kind = re.search('\\bty=(\\w+)', part)
        if not head or not kind or 'mHasSurface=false' in part:
            continue
        row = out.setdefault(head[2], {'games': 0, 'asks': {}})
        if kind[1] in ('BASE_APPLICATION', '1'):
            row['games'] += 1
        elif kind[1] in ('APPLICATION', '2'):
            at = re.search('mFrame=\\[(-?\\d+),(-?\\d+)\\]\\[(-?\\d+),(-?\\d+)\\]', part)
            row['asks'][head[1]] = tuple(map(int, at.groups())) if at else None
    now = re.search('mCurrentFocus=Window\\{(\\w+) ', text)
    front = now[1] if now else ''
    return {'clones': out, 'front': front}

def nodes(xml: str) -> list[dict]:
    out = []
    for raw in re.findall('<node\\b[^>]*>', xml):
        has = {k: html.unescape(v) for k, v in re.findall('([\\w-]+)="([^"]*)"', raw)}
        at = re.fullmatch('\\[(-?\\d+),(-?\\d+)\\]\\[(-?\\d+),(-?\\d+)\\]', has.get('bounds', ''))
        out.append({'pkg': has.get('package', ''), 'text': ' '.join((has.get('text') or has.get('content-desc') or '').split()), 'press': has.get('clickable') == 'true' and has.get('enabled') != 'false', 'at': tuple(map(int, at.groups())) if at else None})
    return out

def middle(at: tuple) -> tuple[int, int]:
    return ((at[0] + at[2]) // 2, (at[1] + at[3]) // 2)

def not_now(xml: str, pkg: str, frame: tuple | None=None) -> tuple[int, int] | None:
    mine = [n for n in nodes(xml) if n['pkg'] == pkg]
    if not any(('out of date' in n['text'].lower() and 'roblox' in n['text'].lower() for n in mine)):
        return None
    found = [n['at'] for n in mine if n['press'] and n['at'] and (n['text'].lower() == 'not now')]
    if len(found) != 1:
        return None
    x, y = middle(found[0])
    others = [n['at'] for n in mine if n['press'] and n['at'] and (n['at'] != found[0]) and n['text']]
    if any((a[0] <= x < a[2] and a[1] <= y < a[3] for a in others)) or (frame and (not (frame[0] <= x < frame[2] and frame[1] <= y < frame[3]))):
        return None
    return (x, y)
FILE = re.compile('\\bdelta-(\\d+\\.\\d+\\.\\d+)-(\\d+)\\b[^/\\\\]*?\\.apk\\b', re.I)
HUMAN = re.compile('you are (?:a )?human|not a (?:ro)?bot|just a moment|security of your connection|checking your browser|captcha', re.I)

def named(text: str) -> dict | None:
    all_ = [{'version': m[1], 'build': int(m[2])} for m in FILE.finditer(text or '')]
    return max(all_, key=rank, default=None)

def rank(v: dict | None) -> tuple:
    return (tuple((int(n) for n in re.findall('\\d+', str((v or {}).get('version') or '')))), -1 if (v or {}).get('build') is None else v['build'])

def newer(one: dict | None, than: dict | None) -> bool:
    (a, x), (b, y) = (rank(one), rank(than))
    return bool(a and b) and (a > b or (a == b and x > y >= 0))

def page(xml: str, app: str, host: str) -> dict:
    mine = [n for n in nodes(xml) if n['pkg'] == app]
    said = ' '.join((n['text'] for n in mine))
    if host.lower() not in said.lower():
        return {}
    if HUMAN.search(said):
        return {'human': True}
    has = named(said)
    links = [n['at'] for n in mine if n['press'] and n['at'] and (n['text'].lower() == 'download')]
    return {**has, 'press': middle(links[0]) if len(links) == 1 else None} if has else {}

def sure(xml: str, app: str) -> tuple[int, int] | None:
    mine = [n for n in nodes(xml) if n['pkg'] == app]
    if not FILE.search(' '.join((n['text'] for n in mine))):
        return None
    yes = [n['at'] for n in mine if n['press'] and n['at'] and (n['text'].lower() == 'download anyway')]
    return middle(yes[0]) if len(yes) == 1 else None
HALF = re.compile('\\.(?:crdownload|part|partial|download)$|^\\.pending-', re.I)

class Phone:

    def look(self) -> dict:
        return lying(run_root(LOOK).stdout or '')

    def read(self) -> str:
        return ui_dump()

    def press(self, at: tuple[int, int]):
        run_root(f'input tap {at[0]} {at[1]}')

    def raise_(self, *pkgs: str):
        raise_clones(*pkgs)

    def idle(self) -> float | None:
        return user_idle(run_root('dumpsys power | grep mLastUserActivityTime=').stdout or '')

    def clones(self, pkgs: list[str]) -> dict[str, str]:
        return {c['pkg']: c.get('versionName') or '' for c in apk_cloner.get_installed_clones(pkgs) if c.get('installed')}

    def files(self, folder: str) -> dict[str, int]:
        said = run_root(f"""cd {shlex.quote(folder)} && ls -A | grep -iE 'delta|roblox' | while read -r f; do stat -c '%s %n' "$f"; done""").stdout or ''
        return {m[2]: int(m[1]) for m in re.finditer('(?m)^(\\d+) (.+)$', said.replace('\r', ''))}

    def bring(self, folder: str, name: str) -> str | None:
        there = f'{folder}/{name}'
        return there if os.access(there, os.R_OK) else apk_cloner.bring(there, os.path.join(DATA_DIR, 'work', 'download.apk'))

    def drop(self, folder: str, names: list[str]):
        run_root('; '.join((f"rm -f {shlex.quote(f'{folder}/{n}')}" for n in names)))
    browser = staticmethod(apk_cloner.browser)
    open = staticmethod(apk_cloner.open_page)
    inspect = staticmethod(apk_cloner.inspect_apk)
    signers = staticmethod(apk_cloner.signers)

    def close(self, app: str):
        run_root(f'am force-stop {app}')

    def home(self):
        run_root('am start -a android.intent.action.MAIN -c android.intent.category.HOME')

    def room(self) -> float | None:
        return upkeep.free_gb(DATA_DIR)

    def memory(self) -> int | None:
        return procs.ram().get('free_mb')

    def at_work(self) -> bool:
        return bool((run_root("pgrep -f '[a]pktool.jar|[u]ber-apk-signer'").stdout or '').strip())

    def build(self, apk: str, accounts: list[dict]) -> dict[str, str]:
        made = apk_cloner.build_and_install_clones(apk, accounts, install=False, gently=True)
        return {c['pkg']: c['apk'] for c in made['clones']}

    def tidy(self, slots: list[int]):
        apk_cloner.tidy(slots)

    def keep(self, pkg: str) -> str | None:
        there = next(iter(re.findall('^package:(\\S+/base\\.apk)\\s*$', run_root(f'pm path {pkg}').stdout or '', re.M)), None)
        return apk_cloner.bring(there, self.kept(pkg)) if there else None

    @staticmethod
    def kept(pkg: str) -> str:
        return os.path.join(DATA_DIR, 'work', f'before-{pkg}.apk')

    def forget(self, pkg: str):
        if os.path.isfile(self.kept(pkg)):
            os.remove(self.kept(pkg))

    def stop(self, pkg: str):
        run_root(f'am force-stop {pkg}')

    def install(self, path: str, older: bool=False) -> str:
        return apk_cloner.install_apk(path, older)
BEHIND: set[str] = set()
OUTDATED = '280'

class Needs(Exception):
    pass

class Later(Exception):
    pass

def itself(cfg: dict) -> bool | None:
    said = (cfg.get('supervisor') or {}).get('new_delta')
    return said if isinstance(said, bool) else None

class Renew:
    LOOK, ASK = (60, 300)
    SOON, LATER = (1800, 7200)
    OPEN = 20
    ARRIVE = 1200
    BACK, KEY = (420, 1800)
    BUSY = 3 * 3600
    TIGHT = 1500
    SHOWN = 6 * 3600
    PAUSE = 3.0

    def __init__(self, config, spoke, launch, tell, did=lambda slot, what: None, busy=lambda: None, needs_key=lambda pkg: False, log=print, phone=None, path: str='', clock=time.time, sleep=time.sleep):
        self.config, self.spoke, self.launch, self._tell, self.did, self.busy, self.needs_key, self.log = (config, spoke, launch, tell, did, busy, needs_key, log)
        self.phone, self.path, self.clock, self.sleep = (phone or Phone(), path or os.path.join(DATA_DIR, 'renew.json'), clock, sleep)
        self.hold: int | None = None
        self.pressed = self.go = False
        self.doing = ''
        self.looked, self.next = (-1000000000.0, 0.0)
        self.lock = threading.Lock()
        self.tried: dict[str, tuple[float, int]] = {}
        try:
            with open(self.path, encoding='utf-8') as f:
                self.kept = json.load(f)
        except (OSError, ValueError):
            self.kept = {}
        if not isinstance(self.kept, dict):
            self.kept = {}

    def note(self, **changes):
        with self.lock:
            now = {k: v for k, v in {**self.kept, **changes}.items() if v is not None}
            if now == self.kept:
                return
            self.kept = now
            try:
                write_private(self.path, json.dumps(now))
            except OSError:
                pass

    def tell(self, what: str, text: str):
        self.log(f'[delta] {text}')
        if what not in self.kept.get('told', []):
            self.note(told=[*self.kept.get('told', []), what][-20:])
            if not FAR:
                self._tell(text)

    def step(self, words: str):
        if words != self.doing:
            self.doing = words
            if words:
                self.log(f'[delta] {words}')

    def info(self) -> dict | None:
        k, may = (self.kept, itself(self.config()))
        out = {'itself': may, 'ask': False, 'new': k.get('new'), 'have': k.get('have')}
        if self.doing:
            return {**out, 'state': 'works', 'words': self.doing}
        if k.get('needs'):
            return {**out, 'state': 'needs', 'words': k['needs']}
        if k.get('new'):
            return {**out, 'state': 'found', 'ask': may is None, 'words': f"roblox has a new version, and so has delta ({k['new']['version']}-{k['new']['build'] or 0:02d})"}
        if k.get('since'):
            words = 'roblox has a new version. ' + ('' if FAR else 'it looks for a new delta in a moment' if not k.get('seen') else f"delta has none yet, looked {ago(self.clock() - k['seen'])} ago")
            return {**out, 'state': 'waits', 'words': words.strip()}
        if k.get('done') and self.clock() - k['done']['at'] < self.SHOWN:
            return {**out, 'state': 'done', 'words': k['done']['words']}
        return None

    def order(self, data: dict) -> dict:
        do = data.get('do')
        if do == 'itself' and isinstance(data.get('on'), bool):
            edit_config(lambda c: c.setdefault('supervisor', {}).update(new_delta=data['on']))
            self.pressed = self.pressed or (data['on'] and bool(self.kept.get('new')))
        elif do in ('look', 'install') and (not FAR):
            if self.doing:
                return {'ok': False, 'error': 'it is at work already'}
            if not self.kept.get('since'):
                return {'ok': False, 'error': 'roblox has said nothing about a new version'}
            self.note(needs=None, bad=None, gets=None)
            self.pressed, self.go = (True, self.go or do == 'install')
        elif do == 'tell' and FAR and isinstance(data.get('text'), str):
            self._tell(data['text'])
        else:
            return {'ok': False, 'error': 'look now, install, or the switch?'}
        return {'ok': True}

    def watch(self, cfg: dict):
        now = self.clock()
        if 0 <= now - self.looked < self.LOOK:
            return
        self.looked = now
        accs = {a['pkg']: a for a in cfg.get('accounts', []) if a.get('enabled') and a.get('pkg')}
        seen = self.phone.look()
        behind = set()
        for pkg, acc in accs.items():
            pres, age = self.spoke(acc)
            if seen['clones'].get(pkg, {}).get('games', 0) > 1 and age is not None and (age < 60) and (not pres.get('disconnected')):
                behind.add(pkg)
            if age is not None and age < 180 and pres.get('disconnected') and (str(pres.get('code')) == OUTDATED):
                self.outdated(acc, "roblox doesn't let it in any more")
        BEHIND.clear()
        BEHIND.update(behind)
        asks = {(pkg, w): at for pkg in accs for w, at in seen['clones'].get(pkg, {}).get('asks', {}).items()}
        self.tried = {w: t for w, t in self.tried.items() if w in {x for _, x in asks}}
        for (pkg, window), frame in asks.items():
            at, times = self.tried.get(window, (-1000000000.0, 0))
            if times < 3 and now - at >= self.ASK and (self.busy() is None) and HANDS.acquire(blocking=False):
                self.tried[window] = (now, times + 1)
                try:
                    self.read(accs[pkg], pkg, window, frame)
                finally:
                    HANDS.release()
                return

    def read(self, acc: dict, pkg: str, window: str, frame):

        def in_front() -> bool:
            return self.phone.look()['front'] == window
        if not in_front():
            self.phone.raise_(pkg)
            self.sleep(0.6)
            if not in_front():
                return
        at = not_now(self.phone.read(), pkg, frame)
        if not at or not in_front():
            return
        self.outdated(acc, "roblox's notice lay over it")
        self.phone.press(at)
        self.sleep(1.0)
        self.tried.pop(window, None)
        if window not in self.phone.look()['clones'].get(pkg, {}).get('asks', {}):
            self.did(acc['slot'], "said not now to roblox's notice about a new version")

    def outdated(self, acc: dict, how: str):
        if not self.kept.get('since'):
            self.log(f"[delta] roblox has a new version ({acc.get('name') or acc['slot']}: {how})")
            self.next = 0.0
            self.note(since=self.clock(), seen=None, looks=0, done=None, told=[])
            self.tell('new', 'roblox has a new version, so the clones need a new delta. they go on playing for now, and it is looked for from now on')

    def have(self, cfg: dict) -> dict[str, dict]:
        there = self.phone.clones([a['pkg'] for a in cfg.get('accounts', []) if a.get('pkg')])
        made, sums = (self.kept.get('made', {}), load_state().get('made_from') or {})
        files = {f['sha256']: f for f in self.kept.get('files', {}).values() if f.get('sha256')}
        out = {}
        for pkg, version in there.items():
            from_ = files.get(sums.get(pkg)) or made.get(pkg) or {}
            out[pkg] = {'version': version, 'build': from_.get('build') if from_.get('version') == version else None}
        return out

    def known(self, folder: str, name: str, size: int, look: bool=False) -> dict | None:
        files = self.kept.get('files', {})
        key = f'{name}|{size}'
        if key not in files and (look or not named(name)):
            path = self.phone.bring(folder, name)
            if not path:
                return None
            got = self.phone.inspect(path)
            now_there = self.phone.files(folder).get(name)
            if now_there != size:
                return None
            says = named(name) or {}
            wrong = "isn't whole" if got.get('error') else 'has no delta in it' if not got.get('has_delta') else "isn't what its name says" if says and got.get('version') and (got['version'] != says['version']) or not str(got.get('package') or '').startswith('com.roblox.') else None
            files = {**{k: v for k, v in files.items() if k.split('|')[0] in self.phone.files(folder)}, key: {'version': got.get('version') or says.get('version'), 'build': says.get('build'), 'sha256': got['sha256'], 'wrong': wrong, 'by': sorted(self.phone.signers(path)) if not wrong else []}}
            self.note(files=files)
        return {'name': name, 'size': size, **(files.get(key) or named(name))}

    def lowest(self, have: dict[str, dict]) -> dict:
        return min(have.values(), key=rank)

    def search(self, folder: str, have: dict[str, dict]) -> dict | None:
        low, bad = (self.lowest(have), [b['sha256'] for b in self.kept.get('bad', [])])
        files = {n: s for n, s in self.phone.files(folder).items() if n.lower().endswith('.apk') and (not HALF.search(n)) and (s > apk_cloner.SMALLEST)}
        rows = [r for r in (self.known(folder, n, s) for n, s in files.items()) if r]
        if low.get('build') is None and any((r['version'] == low['version'] for r in rows if r.get('build'))):
            for r in rows:
                if r['version'] == low['version']:
                    self.known(folder, r['name'], r['size'], look=True)
            low = self.lowest(self.have(self.config()))
        for r in sorted((r for r in rows if newer(r, low)), key=rank, reverse=True):
            full = self.known(folder, r['name'], r['size'], look=True)
            if not full or full.get('sha256') in bad:
                continue
            if full.get('wrong'):
                self.log(f"[delta] {r['name']} {full['wrong']}")
                continue
            return full
        return None

    def browse(self, folder: str, url: str, low: dict, may: bool) -> bool:
        host = re.sub('^https?://([^/:]+).*$', '\\1', url)
        app = self.phone.browser()
        if not app:
            raise Needs('roblox has a new version, and this phone has no browser it always uses. download delta for android yourself, the rest goes by itself')
        with HANDS:
            before = self.phone.files(folder)
            began, got = (self.clock(), {})
            stay = False
            try:
                self.phone.open(url)
                while not got and self.clock() - began < self.OPEN:
                    self.sleep(1.5)
                    got = page(self.phone.read(), app, host)
                if got.get('human'):
                    raise Needs("delta's page wants to know whether you are a human. open it on the phone and download delta there, the rest goes by itself")
                if not got:
                    raise Later("delta's page didn't say which version it has")
                if not newer(got, max([low, *self.kept.get('bad', [])], key=rank)):
                    self.note(new=None, needs=self.kept.get('needs') if self.kept.get('bad') else None)
                    return False
                if not may:
                    self.note(needs=None, new={'version': got['version'], 'build': got['build']})
                    return False
                times, which = (self.kept.get('gets', {}), f"{got['version']}-{got['build']}")
                if times.get(which, 0) >= 2:
                    raise Needs("the new delta was loaded twice and isn't whole. open its page on the phone and download it, the rest goes by itself")
                self.note(gets={**times, which: times.get(which, 0) + 1})
                self.step(f"getting the new delta ({got['version']}-{got['build']:02d})")
                began = self.clock()
                while not self.more(folder, before) and self.clock() - began < self.OPEN:
                    xml = self.phone.read()
                    at = sure(xml, app) or page(xml, app, host).get('press')
                    if at and (not self.more(folder, before)):
                        self.phone.press(at)
                    self.sleep(2)
                stay = bool(self.more(folder, before))
                if not stay:
                    raise Needs("there is a new delta, but its download didn't begin by itself. open delta's page on the phone and download it, the rest goes by itself")
            finally:
                if stay:
                    self.phone.home()
                else:
                    self.phone.close(app)
                    self.sleep(1)
                    left = self.more(folder, before)
                    if left:
                        self.phone.drop(folder, left)
                self.phone.raise_(*[a['pkg'] for a in self.config().get('accounts', []) if a.get('enabled')])
        try:
            return self.arrives(folder, before)
        finally:
            self.phone.close(app)

    def more(self, folder: str, before: dict[str, int]) -> list[str]:
        return [n for n in self.phone.files(folder) if n not in before and 'delta' in n.lower()]

    def arrives(self, folder: str, before: dict[str, int]) -> bool:
        began, last, moved = (self.clock(), {}, self.clock())
        while self.clock() - began < self.ARRIVE:
            now = {n: s for n, s in self.phone.files(folder).items() if n not in before and 'delta' in n.lower()}
            if now != last:
                last, moved = (now, self.clock())
            elif now and (not any((HALF.search(n) for n in now))) and (self.clock() - moved >= 6):
                return True
            elif self.clock() - moved > 180:
                break
            self.sleep(self.PAUSE)
        raise Needs("the download of the new delta stopped halfway. open delta's page on the phone and download it, the rest goes by itself")

    def turns(self, cfg: dict, have: dict[str, dict], apk: dict) -> list[dict]:

        def old(v: dict) -> bool:
            return newer(apk, v) or (v['build'] is None and rank(apk)[0] == rank(v)[0])
        todo = [a for a in cfg.get('accounts', []) if a.get('pkg') in have and old(have[a['pkg']])]
        return sorted(todo, key=lambda a: (not a.get('enabled'), not self.plays(a), a.get('role') == 'main', int(a['slot'])))

    def plays(self, acc: dict, since: float=0.0) -> bool:
        pres, age = self.spoke(acc)
        return age is not None and age < 60 and (self.clock() - age > since) and (not pres.get('disconnected'))

    def install(self, cfg: dict, folder: str, apk: dict, have: dict[str, dict]):
        accs = self.turns(cfg, have, apk)
        first = next((a for a in cfg.get('accounts', []) if a.get('enabled') and a.get('pkg') == self.kept.get('awaits')), None)
        if first and (not self.plays(first)):
            raise Later(f"{self.name(first)} has the new delta and doesn't play yet")
        self.note(awaits=None)
        if self.phone.at_work():
            raise Later('somebody makes clones by hand right now')
        room, need = (self.phone.room(), apk_cloner.ROOM_GB + 0.4 * (len(accs) + 1))
        if room is not None and room < need:
            raise Needs(f'the new delta needs {need:.0f} gb of room on the phone, and {room:.1f} are free. make some room, then press look now')
        slots, n, done, why = ([int(a['slot']) for a in accs], len(accs), 0, None)
        path = self.phone.bring(folder, apk['name'])
        if not path:
            raise Later("the new delta can't be read")
        try:
            memory = self.phone.memory()
            if memory and memory < self.TIGHT and accs[0].get('enabled'):
                self.quiet(accs[0], f'making the new clones. there is little memory, so {self.name(accs[0])} is closed until its turn')
                self.hold = int(accs[0]['slot'])
                self.phone.stop(accs[0]['pkg'])
            self.step(f"making {n} new {('clone' if n == 1 else 'clones')} out of the new delta, the games go on")
            try:
                made = self.phone.build(path, accs)
            except (apk_cloner.CloneError, OSError) as e:
                raise Needs(f"the new clones couldn't be made: {e}") from None
            some = any((a.get('enabled') and self.plays(a) for a in accs))
            for i, acc in enumerate(accs, 1):
                self.exchange(acc, made[acc['pkg']], apk, f'installing the new delta, {i} of {n}', some)
                done = i
        except Needs as e:
            why = e
            raise
        finally:
            self.hold = None
            self.phone.tidy(slots)
            if done and why:
                self.log(f'[delta] {done} of {n} have the new one')
        on = [a for a in cfg.get('accounts', []) if a.get('enabled')]
        words = f'the new delta is in, {sum(map(self.plays, on))} of {len(on)} accounts play again'
        self.note(since=None, seen=None, new=None, needs=None, done={'at': self.clock(), 'words': words})
        self.tell('done', words)

    @staticmethod
    def name(acc: dict) -> str:
        return str(acc.get('name') or f"clone {acc['slot']}")

    def quiet(self, acc: dict, words: str):
        began = self.clock()
        while acc.get('enabled') and self.plays(acc):
            pres = self.spoke(acc)[0]
            if pres.get('safe') and (not pres.get('visiting')) and (self.busy() is None):
                break
            self.step(f"{words}. it waits until {self.name(acc)} isn't busy")
            if self.clock() - began > self.BUSY:
                raise Later(f'{self.name(acc)} is busy for hours')
            self.sleep(self.PAUSE)
        self.step(words)

    def exchange(self, acc: dict, new: str, apk: dict, words: str, some: bool):
        acc = find_account(self.config(), acc['pkg']) or acc
        pkg, slot, who = (acc['pkg'], int(acc['slot']), self.name(acc))
        wait = acc.get('enabled') and (self.plays(acc) or self.hold == slot or (not some))
        old = self.phone.keep(pkg)
        if not old:
            raise Needs(f'there is no copy of the delta that {who} has now, so nothing was changed')
        if not self.phone.signers(old) or self.phone.signers(old) != self.phone.signers(new):
            self.phone.forget(pkg)
            raise Needs(f'the new clone for {who} has another key than the one on the phone, so its login would be lost. nothing was changed there')
        self.quiet(acc, words)
        self.hold = slot
        try:
            with HANDS:
                self.phone.stop(pkg)
                said = self.phone.install(new)
                began = self.clock()
                fine = 'Success' in said
                if acc.get('enabled'):
                    self.launch(acc)
        finally:
            self.hold = None
        if not fine:
            self.phone.forget(pkg)
            self.bad(apk)
            raise Needs(f'{apk_cloner.why_not_installed(pkg, said)}. {who} has the old one still')
        self.did(slot, f"has the new delta ({apk['version']})")
        key = False
        if wait:
            until = began + self.BACK
            while not self.plays(acc, began + 10):
                if self.needs_key(pkg) and (not key):
                    key, until = (True, began + self.KEY)
                    self.step(f'{words}. {who} waits for a delta key')
                    self.tell('key', f'the new delta is in {who}, and it wants a new key there. the others get it when {who} plays')
                if self.clock() > until:
                    if not key:
                        self.put_back(acc, old, apk)
                    break
                self.sleep(self.PAUSE)
        self.made(pkg, apk)
        self.phone.forget(pkg)
        if key and (not self.plays(acc, began + 10)):
            self.note(awaits=pkg)
            raise Needs(f'the new delta wants a new key in {who}. the others get the new one when it plays')

    def put_back(self, acc: dict, old: str, apk: dict):
        pkg, who = (acc['pkg'], self.name(acc))
        self.step(f"{who} didn't come back with the new delta, it gets the old one again")
        self.bad(apk)
        self.hold = int(acc['slot'])
        try:
            with HANDS:
                self.phone.stop(pkg)
                said = self.phone.install(old, older=True)
                self.launch(acc)
        finally:
            self.hold = None
        if 'Success' not in said:
            self.made(pkg, apk)
            raise Needs(f"{who} doesn't play with the new delta, and android doesn't take the old one back ({' '.join(said.split())[:80]}). the others keep the old one")
        self.phone.forget(pkg)
        self.did(acc['slot'], "has the old delta again, it didn't play with the new one")
        raise Needs(f"{who} didn't play with the new delta within {self.BACK // 60} minutes, so it has the old one again. the others keep theirs too")

    def bad(self, apk: dict):
        self.note(bad=[*self.kept.get('bad', []), {k: apk[k] for k in ('sha256', 'version', 'build')}][-10:])

    def made(self, pkg: str, apk: dict):
        self.note(made={**self.kept.get('made', {}), pkg: {'version': apk['version'], 'build': apk['build']}})
        state = load_state()
        save_state({**state, 'made_from': {**(state.get('made_from') or {}), pkg: apk['sha256']}})

    def turn(self):
        cfg = self.config()
        self.watch(cfg)
        now, asked = (self.clock(), self.pressed)
        if not self.kept.get('since') or self.busy() is not None or (not asked and now < self.next):
            return
        go, self.pressed, self.go = (self.go, False, False)
        delta = cfg.get('delta') or {}
        folder, url = (delta.get('download_dir') or '/sdcard/Download', delta.get('android_page'))
        try:
            have = self.have(cfg)
            if not have:
                return self.note(since=None)
            self.note(have=self.lowest(have))
            self.next = now + 300
            was = self.kept.get('was') or self.lowest(have)
            if newer(self.lowest(have), was):
                return self.note(since=None, seen=None, new=None, needs=None, was=None)
            self.note(was=was)
            if FAR:
                return None
            apk = self.search(folder, have)
            may = go or bool(itself(cfg))
            if not apk and url and (asked or now >= self.kept.get('page', 0)):
                idle = self.phone.idle()
                if not asked and idle is not None and (idle < 120):
                    self.next = now + 120
                    return None
                self.doing = 'looking for a new delta'
                self.note(page=now + (self.LATER if self.kept.get('looks') else self.SOON), looks=self.kept.get('looks', 0) + 1)
                arrived = self.browse(folder, url, self.lowest(have), may)
                self.note(seen=self.clock())
                apk = self.search(folder, have) if arrived else None
                if arrived and (not apk):
                    raise Needs("what came from delta's page isn't a delta that is whole. open its page on the phone and download it again, then press look now")
            if not apk and self.kept.get('new') and (not may):
                self.tell('found', f"delta has a new version ({self.kept['new']['version']}). it goes in when you say so on the helper's page")
            if not apk:
                return None
            have = self.have(cfg)
            self.note(new={k: apk[k] for k in ('version', 'build', 'name')}, needs=None)
            by = {b for f in self.kept.get('files', {}).values() if not f.get('wrong') and f['sha256'] != apk['sha256'] for b in f.get('by') or []}
            if by and (not by & set(apk.get('by') or [])) and (not go):
                raise Needs(f"{apk['name']} is signed by somebody else than the delta before. when you trust it, press install")
            if not may:
                self.tell('found', f"delta has a new version ({apk['version']}). it goes in when you say so on the helper's page")
                self.next = now + self.SOON
                return None
            self.install(cfg, folder, apk, have)
            self.note(was=None)
        except Needs as e:
            self.note(needs=str(e), seen=self.clock())
            self.tell(str(e)[:60], f'the new delta needs you: {e}')
            self.next = self.clock() + self.SOON
        except Later as e:
            self.log(f'[delta] {e}')
            self.next = self.clock() + 600
        finally:
            self.step('')
        return None

    def run(self):
        while True:
            try:
                self.turn()
            except procs.Away:
                pass
            except Exception as e:
                self.log(f'[delta] {type(e).__name__}: {e}')
                self.next = self.clock() + 600
            self.sleep(5)

    def start(self):
        threading.Thread(target=self.run, daemon=True).start()
