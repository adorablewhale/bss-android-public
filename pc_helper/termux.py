import re
import secrets
import shlex
import time
from bss_android.device import run_adb
TERMUX = 'com.termux'
FILES = '/data/data/com.termux/files'
HOME = f'{FILES}/home'
WITH_ROOT, WITHOUT = ('/data/local/tmp/bss', '/sdcard/Download/bss')
ROOT_WORDS = {'none': 'this phone has no root, and the phone part needs it', 'denied': 'root said no. allow "shell" in the phone\'s root app and try again', 'slow': 'the phone took too long. look at its screen: root may be asking there', 'gone': "the phone isn't connected over adb"}
STEP_DOWN = f'T={FILES}; U=$(stat -c %u $T/home); G=$(grep "^{TERMUX} " /data/system/packages.list | cut -d" " -f6); case "$G" in ""|none) G=3003;; esac\ncase "$(stat -c %a /system/xbin 2>/dev/null)" in *[0246]) G=$G,2000;; esac\nfor W in "$T/usr/bin/setpriv --reuid=$U --regid=$U --groups=$G" "$T/usr/bin/chroot --userspec=$U:$U --groups=$G /"; do\n[ "$($W /system/bin/id -u 2>/dev/null)" = "$U" ] && exec $W /system/bin/sh -c "$C"; done\nexec su $U -c "$C"'
AS_IN_TERMUX = f'T={FILES}\nexport HOME=$T/home PREFIX=$T/usr TMPDIR=$T/usr/tmp LANG=en_US.UTF-8 TERM=dumb PATH="$T/usr/bin:$PATH:/system/bin:/system/xbin"\nunset LD_LIBRARY_PATH\nfor so in libtermux-exec-ld-preload.so libtermux-exec.so; do [ -f $T/usr/lib/$so ] && export LD_PRELOAD=$T/usr/lib/$so && break; done\ncd $HOME || exit 1\n'

class Stop(LookupError):
    pass

def as_root(adb: str, serial: str, cmd: str, timeout: float=45) -> tuple[str, str]:
    code, out = run_adb(adb, 'shell', f"su -c {shlex.quote('echo rooted; ' + cmd)}", serial=serial, timeout=timeout)
    said = re.split('^rooted[ \\r]*$', out, maxsplit=1, flags=re.MULTILINE)
    if len(said) == 2:
        return ('ok', said[1].strip())
    if code == -1:
        return ('slow', '')
    if re.search("su: (?:not found|inaccessible)|can't find su", out) or code == 127:
        return ('none', '')
    if re.search('device .*not found|offline|no devices', out):
        return ('gone', '')
    if re.search('denied|not allowed', out, re.IGNORECASE):
        return ('denied', '')
    return ('odd', out)

class Inside:
    PAUSE = 1.2
    PATIENCE = 600.0
    TYPED = 60
    QUIET = 12

    def __init__(self, adb: str, serial: str):
        self.adb, self.serial = (adb, serial)
        self._way: str | None = None

    def shell(self, cmd: str, timeout: float=20) -> tuple[int, str]:
        return run_adb(self.adb, 'shell', cmd, serial=self.serial, timeout=timeout)

    def way(self) -> str:
        if not self._way:
            self._way = 'typed'
            if self.shell('command -v su')[1].strip().endswith('su'):
                how, _ = as_root(self.adb, self.serial, 'id -u')
                if how in ('slow', 'gone'):
                    self._way = None
                    raise Stop(ROOT_WORDS[how])
                if how == 'ok':
                    self._way = 'root'
        return self._way

    def base(self) -> str:
        return WITH_ROOT if self.way() == 'root' else WITHOUT

    def _alive(self) -> str:
        return f'grep -q go.sh "/proc/$(cat {self.base()}/pid 2>/dev/null || echo none)/cmdline" 2>/dev/null'

    def at_work(self) -> str | None:
        out = self.shell(f'{self._alive()} && head -n 1 {self.base()}/install.log')[1]
        m = re.fullmatch('\\[from-pc\\] (\\w+)', out.strip())
        return m[1] if m else None

    def as_termux(self, cmd: str, name: str='task', timeout: float=1800, began=lambda: None, told=lambda line: None) -> tuple[int, str]:
        if self.at_work() != name:
            self._start(cmd, name)
        began()
        return self._read(timeout, told)

    def _start(self, cmd: str, name: str):
        base, mark = (self.base(), f'began-{secrets.token_hex(4)}')
        script = f"""[ -e {base}/{mark} ] && exit\nexec > {base}/install.log 2>&1 < /dev/null\necho '[from-pc] {name}'\necho $$ > {base}/pid\nchmod 644 {base}/install.log {base}/pid 2>/dev/null\n: > {base}/{mark}\n(\n{(AS_IN_TERMUX if self.way() == 'root' else 'cd')}\n{cmd}\n)\necho "[from-pc] exit $?"\n"""
        code, out = self.shell(f'mkdir -p {base} && chmod 777 {base}; rm -f {base}/began-* {base}/pid {base}/install.log; printf %s {shlex.quote(script)} > {base}/go.sh && echo written')
        if not out.strip().endswith('written'):
            raise Stop('the phone gives no answer over adb' if code == -1 else 'nothing can be written on the phone. is its storage full?')
        (self._step_down if self.way() == 'root' else self._type)(base, mark)

    def _step_down(self, base: str, mark: str):
        for n in range(self.TYPED):
            how, out = as_root(self.adb, self.serial, f'[ -x {FILES}/usr/bin/bash ] && [ ! -d {FILES}/usr-staging ] && echo unpacked')
            if how != 'ok':
                raise Stop(ROOT_WORDS.get(how) or 'root gave an odd answer, try again')
            if 'unpacked' in out:
                break
            if n % 10 == 0:
                self.shell(f'input keyevent 224; am start -n {TERMUX}/com.termux.app.TermuxActivity')
            time.sleep(self.PAUSE * 2)
        else:
            raise Stop("termux didn't get ready. open it on the phone and look what it says, then try again")
        run = f'setsid sh {base}/go.sh > /dev/null 2>&1 < /dev/null & sleep 1'
        as_root(self.adb, self.serial, f'C={shlex.quote(run)}; {STEP_DOWN}')
        for _ in range(8):
            if 'began' in self.shell(f'[ -e {base}/{mark} ] && echo began')[1]:
                return
            time.sleep(self.PAUSE)
        raise Stop("root on this phone can't start something as termux. do it by hand, the way below says how")

    def _type(self, base: str, mark: str):
        look = f"""if [ -e {base}/{mark} ]; then echo began; else case "$(dumpsys window | grep mCurrentFocus)" in *{TERMUX}/*) input text 'bash%s{base}/go.sh'; input keyevent 66; echo typed;; *) input keyevent 224; am start -n {TERMUX}/com.termux.app.TermuxActivity > /dev/null 2>&1; echo opened;; esac; fi"""
        last = ''
        for _ in range(self.TYPED):
            last = self.shell(look, timeout=30)[1].strip()[-6:]
            if last.endswith('began'):
                return
            time.sleep(self.PAUSE * 2)
        raise Stop("termux doesn't listen. open it on the phone: it has to wait for a line, with a $ in front. then try again" if last == 'typed' else "termux doesn't come to the front. unlock the phone, close what lies over it, then try again")

    def _read(self, timeout: float, told) -> tuple[int, str]:
        base, have, quiet, said = (self.base(), 1, 0, [])
        gone, until = (None, time.monotonic() + timeout)
        while time.monotonic() < until:
            code, out = self.shell(f"{self._alive()} && echo alive || echo over; n=$(wc -l < {base}/install.log); echo lines $n; [ $n -gt {have} ] && sed -n '{have + 1},'$n'p' {base}/install.log")
            rows = out.splitlines()
            if len(rows) < 2 or not re.fullmatch('lines +\\d+', rows[1].strip()):
                gone = gone or time.monotonic()
                if time.monotonic() - gone > self.PATIENCE:
                    raise Stop('the phone is gone. what was started there may still go on: connect it and press again, the helper reads on then')
                time.sleep(self.PAUSE)
                continue
            if gone:
                until += time.monotonic() - gone
                gone = None
            new = int(rows[1].split()[1]) - have
            have += max(0, new)
            for row in rows[2:]:
                end = re.fullmatch('\\[from-pc\\] exit (\\d+)', row.strip())
                if end:
                    self._tidy(base)
                    return (int(end[1]), '\n'.join(said))
                said.append(row)
                told(row)
            quiet = 0 if new > 0 or rows[0].strip() == 'alive' else quiet + 1
            if quiet > self.QUIET:
                raise Stop('it stopped in the middle, try again')
            time.sleep(self.PAUSE)
        raise Stop('that takes too long. look at the phone, termux says there what it waits for')

    def _tidy(self, base: str):
        self.shell(f'rm -f {base}/go.sh {base}/pid {base}/began-*')
        if self.way() == 'root':
            as_root(self.adb, self.serial, f'L=$(ls -dZ {HOME}); L=${{L%% *}}; case "$L" in *:*:*) chcon -R "$L" {HOME} {FILES}/usr;; esac', timeout=90)
