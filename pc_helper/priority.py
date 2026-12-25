import contextlib
import ctypes
import os
import subprocess
import threading
IDLE, BELOW, USUAL = (64, 16384, 32)
AS_USUAL = getattr(subprocess, 'NORMAL_PRIORITY_CLASS', 0)
_turn = threading.Lock()

def _windows():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    kernel.GetPriorityClass.argtypes, kernel.GetPriorityClass.restype = ([ctypes.c_void_p], ctypes.c_uint32)
    kernel.SetPriorityClass.argtypes, kernel.SetPriorityClass.restype = ([ctypes.c_void_p, ctypes.c_uint32], ctypes.c_int)
    return (kernel, kernel.GetCurrentProcess())

def mine() -> int:
    if os.name != 'nt':
        return 0
    kernel, me = _windows()
    return kernel.GetPriorityClass(me)

def _put(what: int) -> bool:
    kernel, me = _windows()
    return bool(kernel.SetPriorityClass(me, what))

def lower() -> bool:
    return os.name != 'nt' or mine() == IDLE or (_put(BELOW) and mine() == BELOW)

@contextlib.contextmanager
def as_usual():
    with _turn:
        low = mine() == BELOW and _put(USUAL)
        try:
            yield
        finally:
            if low:
                _put(BELOW)
