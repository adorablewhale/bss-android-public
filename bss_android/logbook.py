import os
import re
import sys
import threading
import time
from .common import DATA_DIR, like_its_folder
PATH = os.path.join(DATA_DIR, 'daemon.log')
LIMIT = 500000
ALOUD = False
SECRETS = re.compile('(?:_\\|WARNING|\\.ROBLOSECURITY).*|\\b[a-z]+://\\S+|\\b(?:KEY|FREE)_[\\w-]+|\\b\\w*(?:LinkCode|accessCode)=\\S+|[\\w+=|-]{80,}', re.I)
_lock = threading.Lock()
_said: dict[str, float] = {}

def hide(text) -> str:
    return SECRETS.sub('[hidden]', ' '.join(str(text).split()))

def log(text: str):
    line = hide(text)[:600]
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}"
    with _lock:
        try:
            os.makedirs(os.path.dirname(PATH), exist_ok=True)
            if os.path.exists(PATH) and os.path.getsize(PATH) > LIMIT:
                os.replace(PATH, PATH.replace('.log', '.old.log'))
            new = not os.path.exists(PATH)
            with open(PATH, 'a', encoding='utf-8', newline='\n') as f:
                f.write(line + '\n')
            if new:
                like_its_folder(PATH)
        except OSError:
            pass
    if ALOUD and sys.stdout and sys.stdout.isatty():
        print(line, flush=True)

def log_seldom(text: str, every: float=1800):
    now = time.monotonic()
    if now - _said.get(text, -1000000000.0) >= every:
        if len(_said) > 200:
            _said.clear()
        _said[text] = now
        log(text)
