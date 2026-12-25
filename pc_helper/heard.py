import time

def lasted(s: float) -> str:
    return f'{max(0, round(s))} s' if s < 90 else f'{round(s / 60)} min' if s < 3570 else f'{s / 3600:.1f} h'

class Heard:

    def __init__(self):
        self.at: float | None = None
        self.took = 0.0
        self.away: float | None = None
        self.words = ''
        self.asked: float | None = None
        self.told = False

    def listen(self, ask, fine):
        began = self.asked = time.monotonic()
        try:
            got = ask()
        finally:
            self.asked = None
        if fine(got):
            self.at, self.took, self.away, self.words = (time.monotonic(), time.monotonic() - began, None, '')
        else:
            self.away, self.words = (self.away or time.time(), str(got.get('error') or ''))
        return got

    @property
    def ago(self) -> float | None:
        return None if self.at is None else time.monotonic() - self.at

    @property
    def waits(self) -> float:
        asked = self.asked
        return time.monotonic() - asked if asked else 0.0
