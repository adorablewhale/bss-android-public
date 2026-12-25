import hmac
import ipaddress
import os
import re
import secrets
import socket
from .common import _HOME, DATA_DIR, FAR, PUBLIC_BUILD, is_android, rights, root_env, run_root, write_private
PASSWORD_PATH = os.path.join(DATA_DIR, 'password')
GIVEN = os.environ.pop('BSS_PASSWORD', '')
FIRST_APP_UID = 10000
PROC_NET = '/proc/net'

def is_own_device(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return ip.is_loopback or ip in ipaddress.ip_network('100.64.0.0/10')

def own_host(host: str) -> bool:
    name = re.sub(':\\d+$', '', host.strip().lower()).strip('[]').rstrip('.')
    return is_own_device(name) or bool(re.fullmatch('[a-z][a-z0-9-]*|[a-z0-9.-]+\\.ts\\.net', name))

def from_a_page(headers) -> str | None:
    if headers.get('Origin') or headers.get('Sec-Fetch-Site', 'none') not in ('none', 'same-origin'):
        return 'web pages may not ask the phone'
    if headers.get('Host') and (not own_host(headers['Host'])):
        return "the phone isn't called that"
    return None

def _tables():
    for name in ('tcp', 'tcp6'):
        try:
            with open(f'{PROC_NET}/{name}', encoding='ascii') as f:
                yield f.read()
        except OSError:
            continue
    if is_android() and (not root_env()) and rights():
        try:
            yield (run_root(f'cat {PROC_NET}/tcp {PROC_NET}/tcp6', timeout=10).stdout or '')
        except (OSError, TimeoutError):
            pass

def peer_uid(client: tuple, port: int) -> int | None:
    ip = socket.inet_aton(client[0])[::-1].hex().upper()
    here, there = (f'{ip}:{client[1]:04X}', f'{port:04X}')
    for text in _tables():
        for r in map(str.split, text.splitlines()):
            if len(r) > 9 and r[1].endswith(here) and r[2].endswith(':' + there) and (r[3] == '01') and (r[9] != '0') and r[7].isdigit():
                return int(r[7])
    return None

def password() -> str:
    if GIVEN:
        return GIVEN
    try:
        with open(PASSWORD_PATH, encoding='utf-8') as f:
            kept = f.read().strip()
    except OSError:
        kept = ''
    if len(kept) < 32:
        kept = secrets.token_urlsafe(32)
        write_private(PASSWORD_PATH, kept + '\n')
    return kept

def knows_password(headers) -> bool:
    said = headers.get('Authorization', '')
    return said.startswith('Bearer ') and hmac.compare_digest(said[7:].strip().encode(), password().encode())

def refuse(client: tuple, port: int, headers) -> str | None:
    if not is_own_device(client[0]):
        return 'only from this phone or over tailscale'
    wrong = from_a_page(headers)
    if wrong or knows_password(headers):
        return wrong
    if FAR:
        return 'only the pc helper may ask here'
    if not client[0].startswith('127.'):
        return 'this needs the password: type bss password on the phone'
    uid = peer_uid(client, port)
    if uid is None:
        return "android doesn't say which app is asking, so this needs the password: type bss password on the phone"
    if uid < FIRST_APP_UID or uid == os.stat(_HOME).st_uid:
        return None
    return 'only the pc helper and termux may ask the phone, not other apps'
