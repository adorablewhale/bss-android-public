import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import urllib.error
import urllib.request
from .common import rights, run_root, run_sh
ROBLOX_AUTH_URL = 'https://users.roblox.com/v1/users/authenticated'
ROBLOX_NAMES_URL = 'https://users.roblox.com/v1/usernames/users'
CHROME_EPOCH_OFFSET_US = 11644473600 * 1000000

def clean_cookie(pasted: str | None) -> str:
    s = str(pasted or '').strip().strip('"\'').strip()
    m = re.search('\\.ROBLOSECURITY\\s*[=:]\\s*[\\"\']?([^\\s;\\"\']+)', s, re.I)
    return m.group(1) if m else s

def validate_cookie(cookie: str) -> dict:
    cookie = clean_cookie(cookie)
    if not cookie:
        return {'ok': False, 'error': 'there was no cookie in that'}
    if not re.fullmatch('[!#-+\\--:<-\\[\\]-~]{60,8000}', cookie):
        return {'ok': False, 'error': "that isn't a whole .ROBLOSECURITY cookie. it is one long word, usually starting with _|WARNING"}
    req = urllib.request.Request(ROBLOX_AUTH_URL, headers={'Cookie': f'.ROBLOSECURITY={cookie}', 'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            data = json.loads(r.read().decode('utf-8'))
            return {'ok': True, 'userId': data.get('id'), 'name': data.get('name'), 'displayName': data.get('displayName')}
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return {'ok': False, 'status': e.code, 'error': "roblox doesn't take this login (any more), sign in again"}
        return {'ok': False, 'status': e.code, 'error': f'roblox answered {e.code}, try again in a minute'}
    except Exception as e:
        return {'ok': False, 'error': f'roblox gave no answer ({type(e).__name__}). is the phone online?'}

def find_user(name: str) -> dict:
    name = str(name).strip().lstrip('@')
    if not re.fullmatch('\\w{3,20}', name, re.ASCII):
        return {'ok': False, 'error': 'a roblox name has 3 to 20 letters, digits or _'}
    req = urllib.request.Request(ROBLOX_NAMES_URL, json.dumps({'usernames': [name], 'excludeBannedUsers': True}).encode(), {'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'Mozilla/5.0'})
    try:
        with urllib.request.urlopen(req, timeout=12) as r:
            found = (json.loads(r.read().decode('utf-8')).get('data') or [None])[0]
    except Exception as e:
        return {'ok': False, 'error': f'roblox gave no answer ({type(e).__name__}). is the phone online?'}
    if not found:
        return {'ok': False, 'error': f'roblox knows nobody called {name}. it is the name with the @, not the display name'}
    return {'ok': True, 'userId': found.get('id'), 'name': found.get('name')}

def _chrome_now_us() -> int:
    return int(time.time() * 1000000) + CHROME_EPOCH_OFFSET_US

def _ensure_cookies_schema(conn: sqlite3.Connection):
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='cookies'").fetchone()
    if row:
        return
    conn.execute('CREATE TABLE meta(key LONGVARCHAR NOT NULL UNIQUE PRIMARY KEY, value LONGVARCHAR)')
    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('version', '12')")
    conn.execute("CREATE TABLE cookies(\n            creation_utc INTEGER NOT NULL,\n            top_frame_site_key TEXT NOT NULL,\n            host_key TEXT NOT NULL,\n            name TEXT NOT NULL,\n            value TEXT NOT NULL,\n            encrypted_value BLOB DEFAULT '',\n            path TEXT NOT NULL,\n            expires_utc INTEGER NOT NULL,\n            is_secure INTEGER NOT NULL,\n            is_httponly INTEGER NOT NULL,\n            last_access_utc INTEGER NOT NULL,\n            has_expires INTEGER NOT NULL DEFAULT 1,\n            is_persistent INTEGER NOT NULL DEFAULT 1,\n            priority INTEGER NOT NULL DEFAULT 1,\n            samesite INTEGER NOT NULL DEFAULT -1,\n            source_scheme INTEGER NOT NULL DEFAULT 0,\n            source_port INTEGER NOT NULL DEFAULT -1,\n            is_same_party INTEGER NOT NULL DEFAULT 0,\n            UNIQUE (top_frame_site_key, host_key, name, path)\n        )")

def patch_cookies_db(db_path: str, cookie: str):
    now = _chrome_now_us()
    expires = now + 365 * 86400 * 1000000
    conn = sqlite3.connect(db_path)
    try:
        _ensure_cookies_schema(conn)
        conn.execute("DELETE FROM cookies WHERE name='.ROBLOSECURITY' AND host_key IN ('.roblox.com', 'www.roblox.com')")
        table = conn.execute('PRAGMA table_info(cookies)').fetchall()
        row = {'creation_utc': now, 'top_frame_site_key': '', 'host_key': '.roblox.com', 'name': '.ROBLOSECURITY', 'value': cookie.strip(), 'encrypted_value': b'', 'path': '/', 'expires_utc': expires, 'is_secure': 1, 'is_httponly': 1, 'last_access_utc': now, 'has_expires': 1, 'is_persistent': 1, 'priority': 1, 'samesite': 0, 'source_scheme': 2, 'source_port': 443, 'is_same_party': 0, 'last_update_utc': now, 'source_type': 1, 'has_cross_site_ancestor': 1}
        for _, col, kind, needed, default, _ in table:
            if col not in row and needed and (default is None):
                row[col] = '' if 'CHAR' in kind.upper() or 'TEXT' in kind.upper() else b'' if 'BLOB' in kind.upper() else 0
        used_cols = [col[1] for col in table if col[1] in row]
        placeholders = ','.join(('?' for _ in used_cols))
        sql = f"INSERT INTO cookies ({','.join(used_cols)}) VALUES ({placeholders})"
        conn.execute(sql, [row[c] for c in used_cols])
        conn.commit()
    finally:
        conn.close()

def _pkg_uid_gid(pkg: str) -> tuple[str, str]:
    r = run_root(f"stat -c '%u:%g' /data/data/{pkg}")
    txt = r.stdout.strip()
    if ':' in txt:
        u, g = txt.split(':', 1)
        if u.isdigit() and g.isdigit():
            return (u, g)
    out = run_sh(f'dumpsys package {pkg} | grep userId=').stdout
    for tok in out.replace('=', ' ').split():
        if tok.isdigit():
            return (tok, tok)
    raise RuntimeError(f"{pkg} isn't installed, make the clones first: bss update")

def inject_cookie_to_clone(pkg: str, cookie: str, verify: bool=True) -> dict:
    meta = validate_cookie(cookie) if verify else {'ok': True}
    if not meta.get('ok'):
        return meta
    if rights() == 'adb':
        return {'ok': False, 'error': "this device gives no root, so nobody can be signed in from outside. sign in inside the game's own window"}
    cookie = clean_cookie(cookie)
    run_root(f'am force-stop {pkg}')
    uid, gid = _pkg_uid_gid(pkg)
    db_dir = f'/data/data/{pkg}/app_webview/Default'
    db_remote = f'{db_dir}/Cookies'
    tmp_dir = tempfile.mkdtemp(prefix='bss_cookie_')
    tmp_db = os.path.join(tmp_dir, 'Cookies')
    try:
        run_root(f"mkdir -p '{db_dir}' && chown {uid}:{gid} /data/data/{pkg}/app_webview '{db_dir}' && chmod 700 /data/data/{pkg}/app_webview '{db_dir}'")
        pull_r = run_root(f"if [ -f '{db_remote}' ]; then cp '{db_remote}' '{tmp_db}' && chmod 666 '{tmp_db}'; fi")
        if pull_r.returncode != 0:
            raise RuntimeError(pull_r.stderr)
        patch_cookies_db(tmp_db, cookie)
        push_r = run_root(f"cp '{tmp_db}' '{db_remote}' && rm -f '{db_remote}-journal' '{db_remote}-wal' '{db_remote}-shm' && chown {uid}:{gid} '{db_remote}' && chmod 600 '{db_remote}' && {{ restorecon -R '/data/data/{pkg}/app_webview' 2>/dev/null || true; }}")
        if push_r.returncode != 0:
            raise RuntimeError(push_r.stderr)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    return {'ok': True, 'pkg': pkg, **meta}

def export_cookie_from_clone(pkg: str) -> dict:
    db_remote = f'/data/data/{pkg}/app_webview/Default/Cookies'
    tmp_dir = tempfile.mkdtemp(prefix='bss_cookie_exp_')
    tmp_db = os.path.join(tmp_dir, 'Cookies')
    try:
        r = run_root(f"cp '{db_remote}' '{tmp_db}' && chmod 666 '{tmp_db}'")
        if r.returncode != 0 or not os.path.exists(tmp_db):
            return {'ok': False, 'error': 'nobody has signed in there yet'}
        conn = sqlite3.connect(tmp_db)
        try:
            row = conn.execute("SELECT value FROM cookies WHERE name='.ROBLOSECURITY' ORDER BY last_access_utc DESC LIMIT 1").fetchone()
        except sqlite3.Error:
            row = None
        finally:
            conn.close()
        if not row or not row[0]:
            return {'ok': False, 'error': 'nobody has signed in there yet'}
        cookie = row[0]
        meta = validate_cookie(cookie)
        return {'ok': meta.get('ok', False), 'pkg': pkg, 'cookie': cookie, **meta}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
