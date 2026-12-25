import ctypes
import json
import os
import queue
import re
import subprocess
import threading
import time
from .browsers import default_browser, open_page
PAGES = ('platoboost.com', 'platorelay.com')
LOOT_PAGES = ('lootlabs.gg', 'loot-link.com', 'loot-links.com', 'lootdest.org', 'lootdest.com')
KEY_RE = re.compile('(?:KEY|FREE)_[A-Za-z0-9_\\-]{12,196}')

def host_of(url: str) -> str:
    m = re.match('https?://(?:[^/@]*@)?([^/:?#]+)', url or '')
    return m.group(1).lower() if m else ''

def is_delta(url: str, pages: tuple=PAGES) -> bool:
    host = host_of(url)
    return any((host == p or host.endswith('.' + p) for p in pages))

def is_loot(url: str, pages: tuple=LOOT_PAGES) -> bool:
    host = host_of(url)
    return any((host == p or host.endswith('.' + p) for p in pages))

def is_key(text) -> bool:
    return isinstance(text, str) and bool(KEY_RE.fullmatch(text.strip()))
READER = "\n$ErrorActionPreference='Stop'; [Console]::OutputEncoding=New-Object Text.UTF8Encoding $false\nAdd-Type -AssemblyName UIAutomationClient,UIAutomationTypes\n$A=[Windows.Automation.AutomationElement]; $T=[Windows.Automation.TreeScope]; $C=[Windows.Automation.ControlType]\nfunction Is($p,$v){ New-Object Windows.Automation.PropertyCondition($p,$v) }\nfunction Find-Page {\n  $ids=@(Get-Process -Name '@BROWSER@' -ErrorAction SilentlyContinue | ForEach-Object Id)\n  $loot=$null\n  foreach($w in $A::RootElement.FindAll($T::Children,[Windows.Automation.Condition]::TrueCondition)){ try {\n    if($ids -notcontains $w.Current.ProcessId){continue}\n    $d=$w.FindFirst($T::Descendants,(Is $A::AutomationIdProperty 'RootWebArea')); $v=$null\n    if(-not $d -or -not $d.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$v)){continue}\n    $u=[Uri]$v.Current.Value\n    if($u.Scheme -eq 'https' -and $u.Host -match '^(.+\\.)?(@PAGES@)$'){return @{win=$w;doc=$d;kind='delta'}}\n    if(-not $loot -and $u.Scheme -eq 'https' -and $u.Host -match '^(.+\\.)?(@LOOT@)$'){$loot=@{win=$w;doc=$d;kind='loot'}}\n  } catch {} }\n  $loot }\nfunction Get-Look {\n  $p=Find-Page; if(-not $p){return @{there=$false}}\n  $text=@(); $on=@(); $frames=@(); $v=$null\n  foreach($e in $p.doc.FindAll($T::Descendants,[Windows.Automation.Condition]::TrueCondition)){\n    $n=[string]$e.Current.Name; $k=$e.Current.ControlType; $text+=$n\n    if($k -eq $C::Edit -and $e.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$v)){$text+=$v.Current.Value}\n    if($k -eq $C::Document){$frames+=$n}\n    if(($k -eq $C::Button -or $k -eq $C::Hyperlink) -and $e.Current.IsEnabled){$on+=$n}\n  }\n  @{there=$true;kind=$p.kind;text=($text -join ' ');on=$on;frames=$frames} }\nfunction Invoke-Button($name){\n  $p=Find-Page; if(-not $p){return @{ok=$false}}\n  foreach($e in $p.doc.FindAll($T::Descendants,(Is $A::IsEnabledProperty $true))){ $v=$null\n    if($e.Current.Name.Trim() -eq $name -and $e.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$v)){$v.Invoke();return @{ok=$true}} }\n  @{ok=$false} }\nfunction Close-Tab {\n  $ids=@(Get-Process -Name '@BROWSER@' -ErrorAction SilentlyContinue | ForEach-Object Id)\n  $raw=[Windows.Automation.TreeWalker]::RawViewWalker\n  $closed=$false\n  $pat='@CLOSE_PAT@'\n  foreach($w in $A::RootElement.FindAll($T::Children,[Windows.Automation.Condition]::TrueCondition)){ try {\n    if($ids -notcontains $w.Current.ProcessId){continue}\n    $d=$w.FindFirst($T::Descendants,(Is $A::AutomationIdProperty 'RootWebArea')); $v=$null\n    $activeMatch=$false\n    if($d -and $d.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$v)){\n      $u=[Uri]$v.Current.Value\n      if($u.Scheme -eq 'https' -and ($u.Host -match '^(.+\\.)?(@PAGES@)$' -or $u.Host -match '^(.+\\.)?(@LOOT@)$')){$activeMatch=$true}\n    }\n    foreach($t in @($w.FindAll($T::Descendants,(Is $A::ControlTypeProperty $C::TabItem)))){\n      $s=$null; $sel=$t.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern,[ref]$s) -and $s.Current.IsSelected\n      if(($sel -and $activeMatch) -or ($t.Current.Name -match $pat)){\n        $v2=$null; $ch=$raw.GetFirstChild($t)\n        while($ch){\n          if($ch.Current.ControlType -eq $C::Button -and $ch.Current.Name -match '^Close' -and $ch.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$v2)){$v2.Invoke();$closed=$true;break}\n          $ch=$raw.GetNextSibling($ch)\n        }\n      }\n    }\n  } catch {} }\n  @{ok=$closed} }\nwhile($null -ne ($line=[Console]::In.ReadLine())){\n  try { $r=if($line -eq 'look'){Get-Look}elseif($line -eq 'close'){Close-Tab}else{Invoke-Button $line.Substring(6)} } catch { $r=@{there=$false;ok=$false} }\n  [Console]::Out.WriteLine((ConvertTo-Json $r -Compress -Depth 3)); [Console]::Out.Flush() }\n"
PRESS = ('continue', 'continue to lootlabs', 'create key', 'create', 'get key')
LOOT_PRESS = ('continue to destination', 'open destination', 'proceed to destination', 'proceed to target', 'go to destination', 'unlock content', 'continue')
AGAIN = 12
TRIES = 3

class Tab:

    def __init__(self, browser=default_browser):
        self.proc, self.said = (None, queue.Queue())
        exe = os.path.splitext(os.path.basename((browser() or {}).get('exe') or ''))[0]
        if os.name != 'nt' or not re.fullmatch('[\\w .\\-]+', exe):
            return
        close_pat = '|'.join(dict.fromkeys([re.escape(p.split('.')[0]) for p in PAGES + LOOT_PAGES] + ['bypasstools']))
        script = READER.replace('@BROWSER@', exe).replace('@PAGES@', '|'.join(map(re.escape, PAGES))).replace('@LOOT@', '|'.join(map(re.escape, LOOT_PAGES))).replace('@CLOSE_PAT@', close_pat)
        try:
            self.proc = subprocess.Popen(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding='utf-8', errors='replace', creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            return
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.said.put(line)
        self.said.put('')

    def ask(self, what: str, timeout: float=20) -> dict:
        if not self.proc:
            return {}
        try:
            self.proc.stdin.write(what + '\n')
            self.proc.stdin.flush()
            got = json.loads(self.said.get(timeout=timeout))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError, queue.Empty):
            self.end()
            return {}

    def end(self):
        proc, self.proc = (self.proc, None)
        if proc:
            proc.kill()
            proc.wait()
            for pipe in (proc.stdin, proc.stdout):
                try:
                    if pipe:
                        pipe.close()
                except OSError:
                    pass

def close_site_tabs(hosts: tuple[str, ...], title_pat: str='', browser=default_browser) -> bool:
    exe = os.path.splitext(os.path.basename((browser() or {}).get('exe') or ''))[0]
    if os.name != 'nt' or not re.fullmatch('[\\w .\\-]+', exe) or (not hosts):
        return False
    host_re = '|'.join(map(re.escape, hosts))
    pat = title_pat or host_re
    script = "$ErrorActionPreference='Stop'; Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes;$A=[Windows.Automation.AutomationElement];$T=[Windows.Automation.TreeScope];$C=[Windows.Automation.ControlType];function Is($p,$v){New-Object Windows.Automation.PropertyCondition($p,$v)};$ids=@(Get-Process -Name '@BROWSER@' -ErrorAction SilentlyContinue | ForEach-Object Id);$raw=[Windows.Automation.TreeWalker]::RawViewWalker;$closed=$false;foreach($w in $A::RootElement.FindAll($T::Children,[Windows.Automation.Condition]::TrueCondition)){try{if($ids -notcontains $w.Current.ProcessId){continue};$d=$w.FindFirst($T::Descendants,(Is $A::AutomationIdProperty 'RootWebArea'));$v=$null;$am=$false;if($d -and $d.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$v)){$u=[Uri]$v.Current.Value;if($u.Scheme -eq 'https' -and $u.Host -match '^(.+\\.)?(@HOSTS@)$'){$am=$true}};foreach($t in @($w.FindAll($T::Descendants,(Is $A::ControlTypeProperty $C::TabItem)))){$s=$null;$sel=$t.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern,[ref]$s) -and $s.Current.IsSelected;if(($sel -and $am) -or ($t.Current.Name -match '@PAT@')){$v2=$null;$ch=$raw.GetFirstChild($t);while($ch){if($ch.Current.ControlType -eq $C::Button -and $ch.Current.Name -match '^Close' -and $ch.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$v2)){$v2.Invoke();$closed=$true;break};$ch=$raw.GetNextSibling($ch)}}}}catch{}};if($closed){'ok'}".replace('@BROWSER@', exe).replace('@HOSTS@', host_re).replace('@PAT@', pat)
    try:
        r = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script], capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        return 'ok' in (r.stdout or '')
    except (OSError, subprocess.TimeoutExpired):
        return False

class Clipboard:

    def __init__(self):
        self.on = os.name == 'nt'
        if self.on:
            self.user, self.kernel = (ctypes.WinDLL('user32'), ctypes.WinDLL('kernel32'))
            self.user.GetClipboardData.restype = self.kernel.GlobalLock.restype = ctypes.c_void_p
            self.user.OpenClipboard.argtypes = self.kernel.GlobalLock.argtypes = self.kernel.GlobalUnlock.argtypes = [ctypes.c_void_p]
            self.kernel.GlobalSize.argtypes, self.kernel.GlobalSize.restype = ([ctypes.c_void_p], ctypes.c_size_t)
        self.at = self.count()

    def count(self) -> int:
        return self.user.GetClipboardSequenceNumber() if self.on else 0

    def new(self) -> str:
        now = self.count()
        if now == self.at or not self.user.OpenClipboard(None):
            return ''
        try:
            self.at = now
            held = self.user.GetClipboardData(13)
            if not held or self.kernel.GlobalSize(held) > 1000:
                return ''
            at = self.kernel.GlobalLock(held)
            try:
                return ctypes.wstring_at(at) if at else ''
            finally:
                self.kernel.GlobalUnlock(held)
        finally:
            self.user.CloseClipboard()

def run(link: str, on_step=lambda text: None, stop=lambda: False, timeout: float=1800, show=open_page, clipboard=Clipboard, tab=Tab, pause: float=0.8) -> dict:
    if not is_delta(link):
        return {'ok': False, 'error': "that link doesn't lead to delta's key page"}
    copied, page, end, pressed, said = (clipboard(), tab(), time.time() + timeout, {}, '')

    def step(text: str):
        nonlocal said
        if text != said:
            said = text
            on_step(text)

    def close():
        page.ask('close')
        page.end()
    out = {'ok': False, 'error': 'no key after half an hour. press get the key to try again'}
    try:
        if not show(link):
            out['error'] = "windows couldn't open your browser"
            return out
        step("opening delta's page in your browser")
        while time.time() < end:
            if stop():
                out['error'] = 'stopped'
                return out
            look = page.ask('look')
            kind = look.get('kind') or ('delta' if look.get('there') else '')
            text, on = (str(look.get('text') or ''), [n for n in look.get('on') or [] if isinstance(n, str)])
            found = KEY_RE.search(text) if kind == 'delta' else None
            key = found.group(0) if found else copied.new().strip()
            if is_key(key):
                step('got the key')
                out = {'ok': True, 'key': key, 'close': close}
                return out
            targets = LOOT_PRESS if kind == 'loot' else PRESS
            by_lower = {n.strip().lower(): n.strip() for n in on if n.strip()}
            button = next((by_lower[t] for t in targets if t in by_lower), None)
            has_captcha = any((re.search('challenge|captcha', str(f), re.I) for f in look.get('frames') or [])) and 'success' not in text.lower()
            if not look.get('there'):
                if pressed or not page.proc:
                    step('your turn: do the ads in the tab. the helper takes it from there' if page.proc else "press continue on delta's page, do the ads and copy the key. the helper takes it from there")
            elif has_captcha:
                step('tick the check in the tab')
            elif button:
                far = re.search('completed \\d+ of \\d+', text, re.I) if kind == 'delta' else None
                what = (kind, button.lower(), far.group(0).lower() if far else '')
                at, times = pressed.get(what, (-99.0, 0))
                if times < TRIES and time.time() - at > AGAIN:
                    pressed[what] = (time.time(), times + 1)
                    page.ask('press ' + button)
                    step(f'pressed {button.lower()}')
                elif times >= TRIES and time.time() - at > AGAIN:
                    step(f"press {button.lower()} in the tab, it didn't take the helper's press")
            elif kind == 'loot':
                step('your turn: do the ads in the tab. the helper takes it from there')
            elif any((re.match('(continue|sign in|log ?in|unlock) with ', n.strip(), re.I) for n in on)):
                step("delta's page wants a sign-in, do it in the tab")
            elif 'please wait' in text.lower():
                step("delta's page counts down")
            time.sleep(pause)
        return out
    finally:
        if not out['ok']:
            page.end()
