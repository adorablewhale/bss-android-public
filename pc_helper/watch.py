import os
import sys
import threading
TAKEN = 3

def end_with_the_helper(pipe, leave=os._exit):
    while pipe.read(1):
        pass
    leave(0)

def only_one(folder: str):
    f = open(os.path.join(folder, 'lock'), 'a+b')
    try:
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except ImportError:
        pass
    except OSError:
        f.close()
        return None
    return f

def main():
    threading.Thread(target=end_with_the_helper, args=(sys.stdin.buffer,), daemon=True).start()
    from bss_android.common import DATA_DIR
    from bss_android.supervisor import run_server_and_watchdog
    lock = only_one(DATA_DIR)
    if not lock:
        os._exit(TAKEN)
    run_server_and_watchdog(int(sys.argv[1]))
if __name__ == '__main__':
    main()
