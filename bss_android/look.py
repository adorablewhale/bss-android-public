import getpass
import os
import re
import shutil
import sys
import threading
import time
STYLES = {'bold': '1', 'grey': '90', 'invert': '7'}
CONTROL = re.compile('\\x1b\\[[0-9;?]*[ -/]*[@-~]|[\\x00-\\x09\\x0b-\\x1f\\x7f-\\x9f]')
TOGETHER = re.compile('(?<=\\bbss) (?=[a-z])| (?=--\\w)')
MOST = 88
TITLE = '\n _                         __ _\n| |__  ___ ___            /  | \\\n| \'_ \\/ __/ __|   . \' .   \\_ |_/\n| |_) \\__ \\__ \\ \'      \' -(|||||")\n|_.__/|___/___/            \' \' \'\n'.strip('\n').splitlines()
SMALL = '\n   _ _\n  ( V )\n -(|||)")   bss\n   \' \'\n'.strip('\n').splitlines()
MARKS = {'ok': '+', 'todo': '-', 'next': '>', 'you': '!', 'no': 'x', 'wait': '~', 'info': '-'}

class Leave(Exception):
    pass

class Back(Exception):
    pass

def clean(text) -> str:
    return CONTROL.sub('', str(text))

def clock(seconds: float) -> str:
    s = int(seconds)
    return f'{s // 60}:{s % 60:02d}'

def wrap(text: str, width: int) -> list[str]:
    lines = []
    for part in TOGETHER.sub('\x00', str(text)).split('\n'):
        line = ''
        for word in part.split():
            if line and len(line) + 1 + len(word) > width:
                lines.append(line)
                line = word
            else:
                line = f'{line} {word}' if line else word
        lines.append(line)
    return [line.replace('\x00', ' ') for line in lines]

def in_a_row(words: list[str]) -> str:
    numbers = [w for w in words if w.isdigit()]
    rest = [w for w in words if not w.isdigit()]
    if len(numbers) > 2 and [int(n) for n in numbers] == list(range(int(numbers[0]), int(numbers[0]) + len(numbers))):
        numbers = [f'{numbers[0]} to {numbers[-1]}']
    every = numbers + rest
    return every[0] if len(every) == 1 else ', '.join(every[:-1]) + ' or ' + every[-1]

class Screen:

    def __init__(self, out=None, env=None, size: tuple[int, int] | None=None, read=None, live: bool | None=None):
        self._out, self.env, self._size, self._live = (out, os.environ if env is None else env, size, live)
        self.read = read or input
        self.busy_now = None
        self.answered = self.kept = False

    @property
    def out(self):
        return self._out or sys.stdout

    @property
    def live(self) -> bool:
        if self._live is not None:
            return self._live
        return bool(getattr(self.out, 'isatty', lambda: False)()) and (not self.env.get('NO_COLOR')) and (self.env.get('TERM', '') not in ('', 'dumb'))

    @property
    def fancy(self) -> bool:
        words = self.env.get('LC_ALL') or self.env.get('LC_CTYPE') or self.env.get('LANG') or ''
        return bool(re.search('utf-?8', words, re.I)) and (getattr(self.out, 'encoding', None) or 'utf-8').lower().startswith('utf')

    @property
    def size(self) -> tuple[int, int]:
        return self._size or tuple(shutil.get_terminal_size((80, 24)))

    @property
    def width(self) -> int:
        return max(24, min(self.size[0] - 1, MOST))

    def style(self, text: str, name: str | None) -> str:
        return f'\x1b[{STYLES[name]}m{text}\x1b[0m' if name and text and self.live else text

    def put(self, line: str=''):
        if self.busy_now:
            self.busy_now.hide()
        self.kept = self.answered
        try:
            print(line, file=self.out, flush=True)
        except UnicodeEncodeError:
            print(line.encode('ascii', 'replace').decode(), file=self.out, flush=True)

    def say(self, text: str, style: str | None=None, indent: int=1):
        for line in wrap(text, self.width - indent):
            self.put(' ' * indent + self.style(line, style) if line else '')

    def item(self, mark: str, text: str, style: str | None=None, small: str='', indent: int=1):
        sign = MARKS.get(mark, mark)
        side = ' ' * (indent + len(sign) + 1)
        for n, line in enumerate(wrap(text, self.width - len(side))):
            head = ' ' * indent + self.style(sign, 'bold' if mark in ('you', 'next', 'no') else 'grey') + ' '
            self.put((head if n == 0 else side) + self.style(line, style))
        if small:
            self.say(small, 'grey', len(side))

    def pair(self, left: str, right: str, indent: int=1, style: str | None=None, right_style: str | None='grey'):
        if not right:
            self.say(left, style, indent)
            return
        room = self.width - indent - len(left) - len(right)
        if room >= 2:
            self.put(' ' * indent + self.style(left, style) + ' ' * room + self.style(right, right_style))
        else:
            self.say(left, style, indent)
            self.say(right, right_style, indent + 2)

    def table(self, rows: list[tuple[str, str]], indent: int=1, style: str | None='bold'):
        side = max((len(a) for a, _b in rows), default=0) + 2
        if self.width - indent - side < 26:
            for a, b in rows:
                self.say(a, style, indent)
                self.say(b, 'grey' if style != 'grey' else None, indent + 2)
            return
        for a, b in rows:
            for n, line in enumerate(wrap(b, self.width - indent - side)):
                self.put(' ' * indent + (self.style(a, style) + ' ' * (side - len(a)) if n == 0 else ' ' * side) + line)

    def raw(self, text: str):
        self.put(clean(text))

    def rule(self):
        self.put(' ' + self.style(('─' if self.fancy else '-') * (self.width - 1), 'grey'))

    def box(self, text: str, style: str | None=None, middle: bool=False):
        h, v, a, b, c, d = '─│┌┐└┘' if self.fancy else '-|++++'
        inner = self.width - 5

        def grey(s: str) -> str:
            return self.style(s, 'grey')
        self.put(' ' + grey(a + h * (inner + 2) + b))
        for line in wrap(text, inner):
            line = line.center(inner) if middle else line.ljust(inner)
            self.put(f' {grey(v)} {self.style(line, style)} {grey(v)}')
        self.put(' ' + grey(c + h * (inner + 2) + d))

    def clear(self):
        kept, self.kept, self.answered = (self.kept, False, False)
        if self.live and (not kept):
            self.out.write('\x1b[H\x1b[2J')
            self.out.flush()

    def title(self, small_print: str=''):
        big = self.size[1] >= 34 and self.width > max(map(len, TITLE))
        lines = TITLE if big else SMALL
        for n, line in enumerate(lines):
            beside = small_print if n == 2 and (not big) else ''
            self.put(' ' + self.style(line, 'bold') + (' ' + self.style(beside, 'grey') if beside else ''))
        if big and small_print:
            self.say(small_print, 'grey', 2)

    def page(self, *names: str):
        self.clear()
        self.put()
        self.put(' ' + self.style('bss', 'bold') + ''.join((self.style(' > ', 'grey') + n for n in names)))
        self.rule()

    def ask(self, prompt: str='>', hidden: bool=False) -> str:
        try:
            said = getpass.getpass(f' {prompt} ') if hidden and self.read is input else self.read(f' {prompt} ')
        except (EOFError, KeyboardInterrupt):
            self.put()
            raise Leave from None
        said = said.strip()
        self.answered, self.kept = (True, False)
        if said.lower() in ('q', 'quit', 'exit', 'leave'):
            raise Leave
        if said.lower() in ('b', 'back'):
            raise Back
        return said

    def options(self, options: list[tuple]):
        for key, words, *small in options:
            small, side = (small[0] if small else '', 4 + len(str(key)) + 1)
            fits = small and side + len(words) + 2 + len(small) <= self.width
            for n, line in enumerate(wrap(words, self.width - side)):
                head = '   ' + self.style(str(key), 'bold') + '  ' if n == 0 else ' ' * side
                self.put(head + line + ('  ' + self.style(small, 'grey') if fits else ''))
            if small and (not fits):
                self.say(small, 'grey', side)

    def grid(self, options: list[tuple]):
        cells = [(str(o[0]), o[1]) for o in options]
        for across in (4, 3, 2, 1):
            down = -(-len(cells) // across)
            columns = [cells[n:n + down] for n in range(0, len(cells), down)]
            wide = [max((len(k) + 2 + len(w) for k, w in c)) for c in columns]
            if 3 + sum(wide) + 3 * (len(wide) - 1) <= self.width:
                break
        for n in range(down):
            row = [(c[n], w) for c, w in zip(columns, wide) if n < len(c)]
            self.put('   ' + '   '.join((self.style(k, 'bold') + '  ' + words + ' ' * (w - len(k) - 2 - len(words) if m < len(row) - 1 else 0) for m, ((k, words), w) in enumerate(row))))

    def choose(self, options: list[tuple], first: tuple | None=None, back: bool=True, show=None, paste=None) -> str:
        if first:
            for n, line in enumerate(wrap(first[0], self.width - 9)):
                self.put((' ' + (self.style(' enter ', 'invert') if self.live else '[enter]') + ' ' if n == 0 else ' ' * 9) + self.style(line, 'bold'))
            if len(first) > 1 and first[1]:
                self.say(first[1], 'grey', 9)
            self.put()
        if show is None:
            self.options(options)
        elif show:
            show(options)
        if back:
            self.put('   ' + self.style('b  back    q  leave', 'grey'))
        self.put()
        keys = {str(o[0]).lower(): str(o[0]) for o in options}
        while True:
            said = self.ask()
            if not said and first:
                return ''
            if said.lower() in keys:
                return keys[said.lower()]
            if paste and paste(said):
                return said
            self.say((f'there is no "{clean(said)[:20]}" here. ' if said else '') + 'type ' + in_a_row([k for k in keys.values() if k != 'q']) + (', or only enter' if first else ', or b to go back' if back else ''), 'grey')

    def yes(self, question: str, default: bool | None=None) -> bool:
        self.say(question)
        while True:
            said = self.ask('y or n' + ('' if default is None else f", enter is {('y' if default else 'n')}") + ':').lower()
            if said in ('y', 'yes') or (not said and default is True):
                return True
            if said in ('n', 'no') or (not said and default is False):
                return False

    def pause(self):
        self.put()
        try:
            self.ask('enter goes on')
        except Back:
            pass

    def busy(self, what: str, usual: str='', quiet: bool=False) -> 'Busy':
        return Busy(self, what, usual, quiet)

    def wait(self, check, what: str, usual: str='', limit: float=600, every: float=2.0):
        end = time.monotonic() + limit
        try:
            with self.busy(what, usual) as b:
                while True:
                    got = check(b)
                    if got:
                        return got
                    if time.monotonic() >= end:
                        return False
                    time.sleep(every)
        except KeyboardInterrupt:
            self.say('stopped waiting', 'grey')
            return None

class Busy:
    TRACK = 14
    EVERY, STILL = (0.12, 60)

    def __init__(self, screen: Screen, what: str, usual: str='', quiet: bool=False):
        self.s, self.what, self.usual, self.quiet = (screen, what, usual, quiet)
        self.lock = threading.RLock()
        self.over = threading.Event()
        self.done = self.total = 0
        self.shown = False
        self.head: list[str] = []
        self.began = time.monotonic()
        self.thread = None

    def __enter__(self) -> 'Busy':
        self.kept = self.s.kept
        if self.s.live:
            if not self.quiet:
                self.s.say(self.what)
                if self.usual:
                    self.s.say(self.usual, 'grey')
            self.s.out.write('\x1b[?25l')
            self.head = [] if self.quiet else wrap(self.what, self.s.width - 1) + (wrap(self.usual, self.s.width - 1) if self.usual else [])
        elif not self.quiet:
            self.s.say(self.what + (f' ({self.usual})' if self.usual else ''))
        self.s.busy_now = self
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.over.set()
        self.thread.join(2)
        with self.lock:
            self.hide()
            self.s.busy_now = None
            if self.head:
                self.s.out.write(f'\x1b[{len(self.head)}A\x1b[J')
                self.s.kept = self.kept
            if self.s.live:
                self.s.out.write('\x1b[?25h')
                self.s.out.flush()

    def say(self, text: str, style: str | None=None):
        with self.lock:
            self.head = []
            self.s.say(text, style)

    def step(self, done: int, total: int, text: str=''):
        with self.lock:
            self.done, self.total = (done, total)
            if text:
                self.say(text)

    def hide(self):
        with self.lock:
            if self.shown:
                self.s.out.write('\r\x1b[K')
                self.shown = False

    def line(self, n: int) -> str:
        took = clock(time.monotonic() - self.began)
        if self.total:
            full = self.TRACK * self.done // self.total
            return f" [{'=' * full}{'.' * (self.TRACK - full)}] {self.done} of {self.total}  {took}"
        room = self.TRACK - 4
        at = n % (2 * room)
        bee, at = ('-(")', at) if at < room else ('(")-', 2 * room - at)
        return f" {'.' * at}{bee}{'.' * (room - at)}  {(self.what if self.quiet else took)}"

    def _run(self):
        n, told = (0, time.monotonic())
        while not self.over.wait(self.EVERY if self.s.live else 1.0):
            if self.s.live:
                with self.lock:
                    if self.over.is_set():
                        return
                    self.s.out.write('\r' + self.s.style(self.line(n), 'grey') + '\x1b[K')
                    self.s.out.flush()
                    self.shown = True
                n += 1
            elif time.monotonic() - told >= self.STILL:
                told = time.monotonic()
                with self.lock:
                    print(f'   still at it, {clock(told - self.began)}', file=self.s.out, flush=True)
