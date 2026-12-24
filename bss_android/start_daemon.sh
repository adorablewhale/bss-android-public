#!/system/bin/sh
# (re)starts the daemon as root, so it outlives the shell and termux. used by the pc page and push_phone.sh
T=/data/data/com.termux/files
export HOME=$T/home PREFIX=$T/usr PATH=$T/usr/bin:/system/bin:/system/xbin LD_LIBRARY_PATH=$T/usr/lib PYTHONPATH=$T/home/bss-android PYTHONUNBUFFERED=1
pkill -f 'bss_android.cli daemon' 2>/dev/null
sleep 1
cd $T/home/bss-android
mkdir -p $HOME/.bss-android
# started again if it ever ends: nothing else watches the clones.
# daemon.log is the daemon's own, dated and kept short (logbook.py). daemon.out holds what python prints when it crashes
setsid sh -c 'while :; do
  [ "$(wc -c < "$0/daemon.out")" -gt 200000 ] && : > "$0/daemon.out"
  python -m bss_android.cli daemon --port 8775; code=$?
  echo "$(date "+%Y-%m-%d %H:%M:%S") [bss-android] the daemon ended (code $code), starting it again" >> "$0/daemon.log"
  sleep 5
done' $HOME/.bss-android >> $HOME/.bss-android/daemon.out 2>&1 < /dev/null &
sleep 2
pgrep -f 'bss_android.cli daemon' >/dev/null && echo started
