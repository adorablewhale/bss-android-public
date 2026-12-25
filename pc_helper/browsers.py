import ctypes
import glob
import os
import re
import subprocess
import webbrowser
from pc_helper import priority
try:
    import winreg
except ImportError:
    winreg = None
COMMAND, FRIENDLY_NAME, PROG_ID = (1, 4, 20)
NAMES = (('chromebhtml', 'chrome beta'), ('chromedhtml', 'chrome dev'), ('chromesshtm', 'chrome canary'), ('chromehtml', 'chrome'), ('chromiumhtm', 'chromium'), ('msedgebhtml', 'edge beta'), ('msedgedhtml', 'edge dev'), ('msedgesshtm', 'edge canary'), ('msedge', 'edge'), ('bravebhtml', 'brave beta'), ('bravesshtm', 'brave nightly'), ('brave', 'brave'), ('vivaldi', 'vivaldi'), ('opera gx', 'opera gx'), ('operagx', 'opera gx'), ('opera', 'opera'), ('firefox', 'firefox'), ('librewolf', 'librewolf'), ('waterfox', 'waterfox'), ('zen', 'zen'), ('arc', 'arc'), ('ie.http', 'internet explorer'))
CHROMIUM = {'chrome.exe': 'chrome', 'msedge.exe': 'edge', 'brave.exe': 'brave', 'vivaldi.exe': 'vivaldi', 'opera.exe': 'opera', 'chromium.exe': 'chromium', 'thorium.exe': 'thorium'}
FOLDERS = ((('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA'), 'Google\\Chrome\\Application\\chrome.exe'), (('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'), 'Microsoft\\Edge\\Application\\msedge.exe'), (('LOCALAPPDATA', 'ProgramFiles', 'ProgramFiles(x86)'), 'BraveSoftware\\Brave-Browser\\Application\\brave.exe'), (('LOCALAPPDATA', 'ProgramFiles'), 'Vivaldi\\Application\\vivaldi.exe'), (('LOCALAPPDATA',), 'Programs\\Opera\\opera.exe'), (('LOCALAPPDATA',), 'Programs\\Opera GX\\opera.exe'), (('ProgramFiles', 'ProgramFiles(x86)'), 'Opera\\opera.exe'), (('LOCALAPPDATA', 'ProgramFiles'), 'Chromium\\Application\\chrome.exe'))

def reg(root: str, path: str, name: str='') -> str | None:
    if winreg is None:
        return None
    hive = {'HKCU': winreg.HKEY_CURRENT_USER, 'HKLM': winreg.HKEY_LOCAL_MACHINE, 'HKCR': winreg.HKEY_CLASSES_ROOT}[root]
    try:
        with winreg.OpenKey(hive, path) as k:
            value = winreg.QueryValueEx(k, name)[0]
    except OSError:
        return None
    return value if isinstance(value, str) and value.strip() else None

def reg_keys(root: str, path: str) -> list[str]:
    if winreg is None:
        return []
    hive = {'HKCU': winreg.HKEY_CURRENT_USER, 'HKLM': winreg.HKEY_LOCAL_MACHINE}[root]
    names = []
    try:
        with winreg.OpenKey(hive, path) as k:
            while True:
                names.append(winreg.EnumKey(k, len(names)))
    except OSError:
        return names

def ask_windows(what: int, scheme: str='https') -> str | None:
    if os.name != 'nt':
        return None
    try:
        size = ctypes.c_ulong(2048)
        out = ctypes.create_unicode_buffer(size.value)
        bad = ctypes.WinDLL('shlwapi').AssocQueryStringW(4096, what, ctypes.c_wchar_p(scheme), ctypes.c_wchar_p('open'), out, ctypes.byref(size))
        return None if bad else out.value.strip() or None
    except (OSError, AttributeError):
        return None

def chosen_prog_id() -> str | None:
    found = ask_windows(PROG_ID)
    if found:
        return found
    base = 'Software\\Microsoft\\Windows\\Shell\\Associations\\UrlAssociations'
    for scheme in ('https', 'http'):
        for key in ('UserChoiceLatest\\ProgId', 'UserChoiceLatest', 'UserChoice'):
            found = reg('HKCU', f'{base}\\{scheme}\\{key}', 'ProgId')
            if found:
                return found
    return None

def exe_of(command: str | None) -> str | None:
    command = (command or '').strip()
    if command.startswith('"'):
        end = command.find('"', 1)
        exe = command[1:end] if end > 1 else ''
    else:
        m = re.match('.+?\\.exe(?=\\s|$)', command, re.IGNORECASE)
        exe = m.group(0) if m else command.split(' ', 1)[0]
    return os.path.expandvars(exe.strip()) or None

def real_exe(exe: str) -> str:
    if os.path.basename(exe).lower() != 'launcher.exe':
        return exe
    here = glob.escape(os.path.dirname(exe))
    return next((p for pattern in ('opera.exe', '*\\opera.exe') for p in sorted(glob.glob(os.path.join(here, pattern)), reverse=True)), exe)

def can_sign_in(exe: str | None) -> bool:
    if not exe or not os.path.isfile(exe):
        return False
    if '\\windowsapps\\' in exe.lower().replace('/', '\\'):
        return False
    if os.path.basename(exe).lower() in CHROMIUM:
        return True
    here = glob.escape(os.path.dirname(exe))
    return any((glob.glob(os.path.join(here, p)) for p in ('chrome_100_percent.pak', '*\\chrome_100_percent.pak')))

def name_of(prog_id: str | None, exe: str | None, friendly: str | None=None) -> str:
    low = (prog_id or '').lower()
    for start, name in NAMES:
        if low.startswith(start):
            return name
    path = (exe or '').lower().replace('/', '\\')
    base = os.path.basename(path.replace('\\', os.sep))
    if base == 'chrome.exe' and '\\google\\' not in path:
        base = ''
    if base == 'opera.exe' and 'opera gx' in path:
        return 'opera gx'
    if base in CHROMIUM:
        return CHROMIUM[base]
    if friendly and (not friendly.startswith('@')):
        return friendly.lower()
    if '\\chromium\\' in path:
        return 'chromium'
    return os.path.splitext(base)[0]

def default_browser() -> dict | None:
    prog = chosen_prog_id()
    if not prog:
        return None
    exe = exe_of(reg('HKCR', f'{prog}\\shell\\open\\command'))
    exe = real_exe(exe) if exe else None
    friendly = reg('HKCR', f'{prog}\\Application', 'ApplicationName')
    if not friendly or friendly.startswith('@'):
        friendly = ask_windows(FRIENDLY_NAME)
    return {'name': name_of(prog, exe, friendly), 'exe': exe if exe and os.path.isfile(exe) else None, 'can_sign_in': can_sign_in(exe)}

def installed() -> list[dict]:
    found = [os.path.join(os.environ[env], rest) for envs, rest in FOLDERS for env in envs if os.environ.get(env)]
    for name in CHROMIUM:
        for root in ('HKCU', 'HKLM'):
            found.append(exe_of(reg(root, f'SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\{name}')))
    for root, base in (('HKCU', 'SOFTWARE\\Clients\\StartMenuInternet'), ('HKLM', 'SOFTWARE\\Clients\\StartMenuInternet'), ('HKLM', 'SOFTWARE\\WOW6432Node\\Clients\\StartMenuInternet')):
        for key in reg_keys(root, base):
            exe = exe_of(reg(root, f'{base}\\{key}\\shell\\open\\command'))
            found.append(real_exe(exe) if exe else None)
    out, seen = ([], set())
    for exe in found:
        norm = os.path.normcase(os.path.abspath(exe)) if exe else ''
        if norm and norm not in seen and can_sign_in(exe):
            seen.add(norm)
            out.append({'name': name_of(None, exe), 'exe': exe})
    return out

def choices() -> list[dict]:
    out, seen = ([], set())

    def add(name: str, exe: str | None, can: bool, is_default: bool):
        norm = os.path.normcase(os.path.abspath(exe)) if exe else f'name:{name.lower()}'
        if not name and (not exe):
            return
        if norm in seen:
            return
        seen.add(norm)
        out.append({'name': name or os.path.splitext(os.path.basename(exe or ''))[0].lower(), 'exe': exe, 'can_sign_in': bool(can), 'default': is_default})
    mine = default_browser()
    if mine and (mine.get('exe') or mine.get('name')):
        add(mine['name'], mine['exe'], mine['can_sign_in'], True)
    for b in installed():
        add(b['name'], b['exe'], True, False)
    return out

def pick_browser(choice: str | None=None) -> dict | None:
    all_b = choices()
    want = (choice or '').strip().lower()
    if want:
        found = next((b for b in all_b if b['name'].lower() == want), None)
        if found:
            return found
    return all_b[0] if all_b else default_browser()

def signin_browser(choice: str | None=None) -> dict:
    want = (choice or '').strip().lower()
    if want:
        picked = next((b for b in choices() if b['name'].lower() == want), None)
        if picked and picked['can_sign_in'] and picked['exe']:
            return {'name': picked['name'], 'exe': picked['exe'], 'own': bool(picked['default']), 'why': f"it opens a separate window of {picked['name']}"}
    mine = default_browser()
    if mine and mine['can_sign_in']:
        return {'name': mine['name'], 'exe': mine['exe'], 'own': True, 'why': f"it opens a separate window of {mine['name'] or 'your browser'}"}
    others = installed()
    called = f"your own browser{(', ' + mine['name'] + ',' if mine and mine['name'] else '')}"
    if others:
        b = others[0]
        return {'name': b['name'], 'exe': b['exe'], 'own': False, 'why': f"it opens a separate window of {b['name']}" + (f", because {called} doesn't let the helper see that you signed in" if mine else '')}
    return {'name': '', 'exe': None, 'own': False, 'why': f"the sign-in window needs chrome, edge or brave, and there is none on this pc ({called} can't do it): paste the cookie instead" if mine else 'the sign-in window needs chrome, edge or brave, and there is none on this pc: paste the cookie instead'}

def find_chrome(prefer_default: bool=True) -> str:
    mine = default_browser() if prefer_default else None
    if mine and mine['can_sign_in']:
        return mine['exe']
    for b in installed():
        return b['exe']
    raise FileNotFoundError('no chrome, edge, brave, vivaldi or opera found on this pc')

def open_page(url: str, browser: dict | None=None) -> bool:
    if not re.match('https?://', url, re.IGNORECASE):
        return False
    try:
        if browser and (not browser.get('default')) and browser.get('exe') and os.path.isfile(browser['exe']):
            subprocess.Popen([browser['exe'], url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=priority.AS_USUAL)
            return True
        if os.name == 'nt':
            with priority.as_usual():
                os.startfile(url)
            return True
        return webbrowser.open(url)
    except OSError:
        return False
