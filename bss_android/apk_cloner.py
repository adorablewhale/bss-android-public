import errno
import hashlib
import os
import re
import shlex
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from .common import _HOME, DATA_DIR, carry, is_android, load_state, rights, run_root, save_state
from .delta_key import CHROME_LINKS
APKTOOL_JAR = os.path.join(DATA_DIR, 'tools', 'apktool.jar')
SIGNER_JAR = os.path.join(DATA_DIR, 'tools', 'uber-apk-signer.jar')
APKTOOL_URL = 'https://github.com/iBotPeaches/Apktool/releases/download/v3.0.3/apktool_3.0.3.jar'
SIGNER_URL = 'https://github.com/patrickfav/uber-apk-signer/releases/download/v1.3.0/uber-apk-signer-1.3.0.jar'
TERMUX_AAPT2 = '/data/data/com.termux/files/usr/bin/aapt2'
TERMUX_ZIPALIGN = '/data/data/com.termux/files/usr/bin/zipalign'
CHECKSUMS = {APKTOOL_URL: 'dbf930b076c6b9be08d57c449cacefc3bdd6b71ebd59b3066fc0e1f5b14f9423', SIGNER_URL: 'e1299fd6fcf4da527dd53735b56127e8ea922a321128123b9c32d619bba1d835'}
ROOM_GB = 3.0
FULL = f"the phone's storage is full. make {ROOM_GB:.0f} gb of room, then try again"

class CloneError(Exception):
    pass

def disk_full(e: BaseException) -> bool:
    return isinstance(e, OSError) and (e.errno in (errno.ENOSPC, errno.EDQUOT) or 'No space left' in str(e))

def _download_file(url: str, dst: str, timeout: int=120):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + '.tmp'
    req = urllib.request.Request(url, headers={'User-Agent': 'bss-android/1.0'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, 'wb') as f:
            shutil.copyfileobj(r, f)
    except OSError as e:
        if disk_full(e):
            raise CloneError(FULL) from None
        raise CloneError(f'github gave no {os.path.basename(dst)}. is the phone online? try again in a minute') from None
    if url in CHECKSUMS and sha256_file(tmp) != CHECKSUMS[url]:
        os.remove(tmp)
        raise CloneError(f"{os.path.basename(dst)} didn't arrive as its makers published it, try again")
    os.replace(tmp, dst)

def _is_ours(path: str, url: str) -> bool:
    return os.path.isfile(path) and (url not in CHECKSUMS or sha256_file(path) == CHECKSUMS[url])

def ensure_apk_tools(download: bool=True, tools_dir: str | None=None) -> dict:
    tdir = tools_dir or os.path.dirname(APKTOOL_JAR)
    apktool = os.path.join(tdir, 'apktool.jar')
    signer = os.path.join(tdir, 'uber-apk-signer.jar')
    downloaded = []
    if download:
        if not _is_ours(apktool, APKTOOL_URL):
            _download_file(APKTOOL_URL, apktool)
            downloaded.append('apktool.jar')
        if not _is_ours(signer, SIGNER_URL):
            _download_file(SIGNER_URL, signer)
            downloaded.append('uber-apk-signer.jar')
    has_java = bool(shutil.which('java'))
    has_aapt2 = os.path.isfile(TERMUX_AAPT2) or bool(shutil.which('aapt2'))
    missing = []
    if not has_java:
        missing.append('java (run: pkg install -y openjdk-17)')
    if is_android() and (not has_aapt2):
        missing.append('aapt2 (run: pkg install -y aapt2)')
    if is_android() and (not os.path.isfile(TERMUX_ZIPALIGN)):
        missing.append('zipalign (run: pkg install -y aapt)')
    if not _is_ours(apktool, APKTOOL_URL):
        missing.append('apktool.jar')
    if not _is_ours(signer, SIGNER_URL):
        missing.append('uber-apk-signer.jar')
    return {'ok': not missing, 'apktool': apktool, 'signer': signer, 'has_java': has_java, 'has_aapt2': has_aapt2, 'downloaded': downloaded, 'missing': missing}

def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def inspect_apk(path: str) -> dict:
    info = {'path': path, 'size': os.path.getsize(path), 'mtime': os.path.getmtime(path), 'sha256': sha256_file(path), 'has_delta': False, 'package': None, 'version': None}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            info['has_delta'] = MARK in names
            m = z.read('AndroidManifest.xml')
            strs = re.findall(b'(?:[A-Za-z0-9_.\\-]{4,})|(?:\\x00[A-Za-z0-9_.\\-]){4,}', m)
            words = [s.replace(b'\x00', b'').decode('ascii', 'ignore') for s in strs]
            for w in words:
                if not info['version'] and re.fullmatch('2\\.\\d{3}\\.\\d+', w):
                    info['version'] = w
                if not info['package'] and w.startswith('com.roblox.'):
                    info['package'] = w
    except Exception as exc:
        info['error'] = str(exc)
    return info

def get_installed_clones(pkgs: list[str]) -> list[dict]:
    out = []
    for pkg in pkgs:
        res = run_root(f'dumpsys package {pkg}')
        txt = res.stdout or ''
        if f'Package [{pkg}]' not in txt:
            out.append({'pkg': pkg, 'installed': False})
            continue
        vc = re.search('versionCode=(\\d+)', txt)
        vn = re.search('versionName=([^\\s]+)', txt)
        cp = re.search('codePath=([^\\s]+)', txt)
        uid = re.search('userId=(\\d+)', txt)
        base_apk = os.path.join(cp.group(1), 'base.apk') if cp else None
        out.append({'pkg': pkg, 'installed': True, 'versionCode': int(vc.group(1)) if vc else None, 'versionName': vn.group(1) if vn else None, 'codePath': cp.group(1) if cp else None, 'baseApk': base_apk, 'uid': int(uid.group(1)) if uid else None})
    return out
SMALLEST = 50000000
MARK = 'assets/gloop/dlt.zip'
NAMES = re.compile('(?i)delta|roblox')

def find_local_apks(download_dir: str='/sdcard/Download') -> list[dict]:
    try:
        found = [e.path for e in os.scandir(download_dir) if e.name.lower().endswith('.apk') and NAMES.search(e.name)]
    except OSError:
        found = _bring_with_root(download_dir)
    rows = [inspect_apk(p) for p in found if os.path.isfile(p) and os.path.getsize(p) > SMALLEST]
    return sorted(rows, key=lambda r: (r['has_delta'], r['mtime']), reverse=True)

def _bring_with_root(folder: str) -> list[str]:
    if not is_android():
        return []
    names = (run_root(f'cd {shlex.quote(folder)} && ls -t').stdout or '').splitlines()
    names = [n for n in names if n.lower().endswith('.apk') and NAMES.search(n)]
    if not names:
        return []
    name = next((n for n in names if 'delta' in n.lower()), names[0])
    here = bring(f'{folder}/{name}', os.path.join(DATA_DIR, 'work', 'download.apk'))
    return [here] if here else []

def bring(there: str, here: str) -> str | None:
    os.makedirs(os.path.dirname(here), exist_ok=True)
    if rights() == 'adb':
        return here if carry(there, here) and os.path.isfile(here) else None
    r = run_root(f'cp -p {shlex.quote(there)} {here} && chown $(stat -c %u:%g {_HOME}) {here} && chmod 600 {here}; restorecon {here} 2>/dev/null; true', timeout=120)
    return here if r.returncode == 0 and os.path.isfile(here) else None

def signers(path: str) -> set[str]:

    def parts(data: bytes) -> list[bytes]:
        out, at = ([], 0)
        while at + 4 <= len(data):
            n = int.from_bytes(data[at:at + 4], 'little')
            out.append(data[at + 4:at + 4 + n])
            at += 4 + n
        return out
    with open(path, 'rb') as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - 65557))
        tail = f.read()
        end = tail.rfind(b'PK\x05\x06')
        if end < 0:
            return set()
        start = int.from_bytes(tail[end + 16:end + 20], 'little')
        f.seek(max(0, start - 24))
        foot = f.read(24)
        length = int.from_bytes(foot[:8], 'little')
        if foot[8:] != b'APK Sig Block 42' or not 24 <= length <= start:
            return set()
        f.seek(start - length)
        block = f.read(length - 24)
    found, at = (set(), 0)
    while at + 12 <= len(block):
        n = int.from_bytes(block[at:at + 8], 'little')
        if block[at + 8:at + 12] in (b'\x1a\x87\tq', b'\xc0hS\xf0'):
            for signer in (s for whole in parts(block[at + 12:at + 8 + n])[:1] for s in parts(whole)):
                inner = parts((parts(signer) or [b''])[0])
                found |= {hashlib.sha256(c).hexdigest() for c in parts(inner[1] if len(inner) > 1 else b'')}
        at += 8 + max(4, n)
    return found

def probe_remote_apk(url: str) -> dict:
    req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return {'ok': True, 'status': r.status, 'etag': r.headers.get('ETag'), 'content_length': r.headers.get('Content-Length'), 'last_modified': r.headers.get('Last-Modified'), 'url': r.geturl()}
    except urllib.error.HTTPError as e:
        body = ''
        try:
            body = e.read(2048).decode('utf-8', 'ignore')
        except Exception:
            pass
        gated = e.code in (403, 429, 503) or '_cf_chl_opt' in body or 'GatewaySentry' in body
        return {'ok': False, 'status': e.code, 'cloudflare_gated': gated, 'error': str(e)}
    except Exception as e:
        return {'ok': False, 'cloudflare_gated': False, 'error': str(e)}

def browser() -> str:
    said = run_root('cmd package resolve-activity --brief -a android.intent.action.VIEW -c android.intent.category.BROWSABLE -d https://example.com').stdout or ''
    m = re.search('^\\s*([\\w.]+)/', said, re.M)
    return m.group(1) if m and m.group(1) != 'android' else ''

def open_page(url: str) -> bool:
    run_root(f'pm enable {CHROME_LINKS} 2>/dev/null || true')
    app = browser()
    r = run_root(f"am start -a android.intent.action.VIEW -d {shlex.quote(url)}{(f' -p {app}' if app else '')}")
    if r.returncode == 0 and 'Error:' not in (r.stdout or '') + (r.stderr or ''):
        return True
    termux = shutil.which('termux-open-url')
    try:
        return bool(termux) and subprocess.run([termux, url], capture_output=True, stdin=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False

def _listing(folder: str) -> str:
    try:
        return '\n'.join(sorted((f'{e.name} {e.stat().st_size}' for e in os.scandir(folder) if e.name.lower().endswith('.apk'))))
    except OSError:
        return run_root(f'cd {shlex.quote(folder)} && ls -l *.apk 2>/dev/null').stdout or ''

def tidy(slots: list[int]):
    work, out = (os.path.join(DATA_DIR, 'work'), os.path.join(DATA_DIR, 'out'))
    for path in (os.path.join(work, 'base'), *(p for n in slots for p in (os.path.join(work, f'slot_{n}'), os.path.join(out, f'signed_{n}')))):
        shutil.rmtree(path, ignore_errors=True)
    for n in slots:
        for path in (os.path.join(out, f'roblox_{n}_unsigned.apk'), os.path.join(out, f'Roblox_{n}.apk')):
            if os.path.isfile(path):
                os.remove(path)

def wait_for_new_apk(download_dir: str, known_hashes: set[str], timeout: int=240) -> dict | None:
    deadline = time.monotonic() + timeout
    before = looked = None
    while time.monotonic() < deadline:
        now = _listing(download_dir)
        if now == before and now != looked:
            looked = now
            for apk in find_local_apks(download_dir):
                if apk['sha256'] not in known_hashes and apk.get('has_delta'):
                    return apk
        before = now
        time.sleep(3)
    return None
_DOLLAR = re.compile(b'(?<=[/"])\\$(?=[\\w.]+__\\d+["<])')

def plain_names(work_dir: str) -> int:
    renamed = 0
    for folder, _dirs, files in os.walk(os.path.join(work_dir, 'res')):
        for name in files:
            path = os.path.join(folder, name)
            if name.endswith('.xml'):
                with open(path, 'rb') as f:
                    old = f.read()
                new = _DOLLAR.sub(b'x_', old) if b'$' in old else old
                if new != old:
                    with open(path, 'wb') as f:
                        f.write(new)
            if name.startswith('$'):
                os.replace(path, os.path.join(folder, 'x_' + name[1:]))
                renamed += 1
    return renamed

def patch_manifest_and_strings(work_dir: str, pkg: str, label: str, dialog_theme: bool=False):
    manifest_path = os.path.join(work_dir, 'AndroidManifest.xml')
    with open(manifest_path, 'r', encoding='utf-8') as f:
        m = f.read()
    m = m.replace('package="com.roblox.client"', f'package="{pkg}"')
    for perm in ('com.roblox.client.permission.CONFIGURATION', 'com.roblox.client.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION'):
        short = perm[len('com.roblox.client.'):]
        m = m.replace(f'android:name="{perm}"', f'android:name="{pkg}.{short}"')
        m = m.replace(f'android:permission="{perm}"', f'android:permission="{pkg}.{short}"')
    m = m.replace('android:authorities="com.roblox.client"', f'android:authorities="{pkg}"')
    m = re.sub('android:authorities="com\\.roblox\\.client\\.([^"]+)"', f'android:authorities="{pkg}.\\1"', m)
    m = m.replace('android:taskAffinity="com.roblox.client.calling"', f'android:taskAffinity="{pkg}.calling"')
    m = m.replace('android:resizeableActivity="false"', 'android:resizeableActivity="true"')
    m = m.replace('android:largeHeap="false"', 'android:largeHeap="true"')
    m = m.replace('android:smallScreens="false"', 'android:smallScreens="true"')
    m = re.sub('android:requiresSmallestWidthDp="\\d+"', 'android:requiresSmallestWidthDp="100"', m)
    for act in ('com.roblox.client.startup.ActivitySplash', 'com.roblox.client.ActivityNativeMain', 'com.roblox.client.startup.MainGameActivity', 'com.roblox.client.RobloxWebActivity', 'com.roblox.client.ActivityProtocolLaunch'):
        pat = f'android:name="{act}"'
        if pat in m:
            extra = 'android:resizeableActivity="true" android:supportsPictureInPicture="true" '
            if dialog_theme:
                extra += 'android:theme="@android:style/Theme.Dialog" '
            m = m.replace(pat, extra + pat)
    if 'com.sec.android.support.multiwindow' not in m and '</application>' in m:
        mw_meta = '        <meta-data android:name="com.sec.android.support.multiwindow" android:value="true"/>\n        <meta-data android:name="com.samsung.android.sdk.multiwindow.enable" android:value="true"/>\n        <meta-data android:name="com.samsung.android.sdk.multiwindow.multiinstance.enable" android:value="true"/>\n    </application>'
        m = re.sub('[ \\t]*</application>', mw_meta, m, count=1)
    with open(manifest_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(m)
    strings_path = os.path.join(work_dir, 'res', 'values', 'strings.xml')
    if os.path.exists(strings_path):
        with open(strings_path, 'r', encoding='utf-8') as f:
            s = f.read()
        s = s.replace('<string name="Roblox_Application_Name">Roblox</string>', f'<string name="Roblox_Application_Name">{label}</string>')
        with open(strings_path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(s)

def _java(jar: str, *args: str, gently: bool=False):
    try:
        subprocess.run([*(['nice', '-n', '19'] if gently else []), 'java', '-jar', jar, *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf-8', errors='replace')
    except subprocess.CalledProcessError as e:
        said = [line for line in (e.stdout or '').splitlines() if line.strip() and (not re.match('\\s+(at |\\.\\.\\. \\d)', line))]
        last = [line for line in said if 'error' in line.lower()][:6] or said[-6:]
        why = 'it was ended, probably for want of memory: stop the games and try again' if e.returncode < 0 or e.returncode == 137 else '\n'.join(last)
        raise CloneError(f'{os.path.basename(jar)} failed (code {e.returncode}): {why}') from None

def install_apk(path: str, older: bool=False) -> str:
    how = '-r -d -g' if older else '-r -g'
    r = run_root(f"pm install {how} '{path}'", timeout=300)
    said = r.stdout + r.stderr
    if 'Success' in said or 'INSTALL_' in said:
        return said
    there = f'/data/local/tmp/{os.path.basename(path)}'
    if not carry(path, there):
        return "the finished app couldn't be copied to where android installs from. is the disk full?"
    r = run_root(f"chmod 644 '{there}' && pm install {how} '{there}'; rm -f '{there}'", timeout=300)
    return r.stdout + r.stderr

def why_not_installed(pkg: str, said: str) -> str:
    if 'UPDATE_INCOMPATIBLE' in said or 'signatures do not match' in said:
        return f'another program has already made a {pkg} on this phone. uninstall that app (its login goes with it), then try again'
    if 'INSUFFICIENT_STORAGE' in said:
        return "the phone's storage is full"
    if 'VERSION_DOWNGRADE' in said:
        return f'the {pkg} on this phone is newer than the downloaded game, get the newest delta'
    if 'NO_MATCHING_ABIS' in said:
        return "this delta isn't made for this phone's processor"
    if 'USER_RESTRICTED' in said or 'ABORTED' in said:
        return 'the phone refused it. on some phones "install via usb" has to be allowed in the developer options'
    return f"android didn't install {pkg}: {' '.join(said.split())[:200]}"

def build_and_install_clones(base_apk: str, slots: list[dict], install: bool=True, gently: bool=False) -> dict:
    tools = ensure_apk_tools(download=True)
    if not tools['ok']:
        raise CloneError('missing: ' + ', '.join(tools['missing']))
    free = shutil.disk_usage(DATA_DIR).free / 1024 ** 3
    if is_android() and free < ROOM_GB:
        raise CloneError(f"only {free:.1f} gb of the phone's storage are free, making the clones needs {ROOM_GB:.0f}")
    base_info = inspect_apk(base_apk)
    work_root = os.path.join(DATA_DIR, 'work')
    base_dec = os.path.join(work_root, 'base')
    out_dir = os.path.join(DATA_DIR, 'out')
    if os.path.exists(base_dec):
        shutil.rmtree(base_dec)
    os.makedirs(out_dir, exist_ok=True)
    print('taking the game apart, that and each copy take about a minute, longer on a slow phone')
    _java(APKTOOL_JAR, 'd', '-s', '-f', base_apk, '-o', base_dec, gently=gently)
    plain_names(base_dec)
    built = []
    for acc in slots:
        slot = int(acc['slot'])
        pkg = acc['pkg']
        label = f'Roblox {slot}'
        work_slot = os.path.join(work_root, f'slot_{slot}')
        if os.path.exists(work_slot):
            shutil.rmtree(work_slot)
        shutil.copytree(base_dec, work_slot)
        patch_manifest_and_strings(work_slot, pkg, label)
        unsigned_apk = os.path.join(out_dir, f'roblox_{slot}_unsigned.apk')
        if os.path.exists(unsigned_apk):
            os.remove(unsigned_apk)
        print(f'building clone {slot}')
        _java(APKTOOL_JAR, 'b', work_slot, '-o', unsigned_apk, *(['--aapt', TERMUX_AAPT2] if is_android() and os.path.exists(TERMUX_AAPT2) else []), gently=gently)
        signed_dir = os.path.join(out_dir, f'signed_{slot}')
        if os.path.exists(signed_dir):
            shutil.rmtree(signed_dir)
        _java(SIGNER_JAR, '--apks', unsigned_apk, '--out', signed_dir, *(['--zipAlignPath', TERMUX_ZIPALIGN] if is_android() else []), gently=gently)
        apks = [os.path.join(signed_dir, fn) for fn in os.listdir(signed_dir) if fn.endswith('.apk')]
        final_apk = os.path.join(out_dir, f'Roblox_{slot}.apk')
        shutil.move(apks[0], final_apk)
        shutil.rmtree(work_slot, ignore_errors=True)
        shutil.rmtree(signed_dir, ignore_errors=True)
        if os.path.exists(unsigned_apk):
            os.remove(unsigned_apk)
        installed_ok = None
        if install and is_android():
            print(f'installing {pkg}')
            said = install_apk(final_apk)
            installed_ok = 'Success' in said
            if not installed_ok:
                raise CloneError(why_not_installed(pkg, said))
        built.append({'slot': slot, 'pkg': pkg, 'apk': final_apk, 'installed': installed_ok})
    shutil.rmtree(base_dec, ignore_errors=True)
    if not install:
        return {'base': base_info, 'clones': built}
    state = load_state()
    state['last_base_sha256'] = base_info['sha256']
    state['last_base_version'] = base_info.get('version')
    state['last_updated_utc'] = int(time.time())
    save_state(state)
    return {'base': base_info, 'clones': built}
