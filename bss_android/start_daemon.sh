#!/system/bin/sh
# (re)starts the daemon: as root, so it outlives the shell and termux, or as termux itself where only adb gives rights (bss up knows which).
# used by `bss up`, the pc page and push_phone.sh
T=/data/data/com.termux/files
D=$(cd "$(dirname "$0")/.." && pwd)
# no .pyc files: root's would be in the way of the next update
export HOME=$T/home PREFIX=$T/usr TMPDIR=$T/usr/tmp PATH=$T/usr/bin:/system/bin:/system/xbin LD_LIBRARY_PATH=$T/usr/lib PYTHONPATH=$D PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
pkill -f 'bss_android.cli daemon' 2>/dev/null
sleep 1
cd "$D" || exit 1
mkdir -p $HOME/.bss-android
OUT=$HOME/.bss-android/daemon.out
( : >> "$OUT" ) 2>/dev/null || OUT=/dev/null  # an older root's file. no reason not to start
# started again if it ever ends: nothing else watches the clones.
# daemon.log is the daemon's own, dated and kept short (logbook.py). daemon.out holds what python prints when it crashes
# code 4: another daemon answers there already, because two of these scripts ran at once (after a restart of the phone, say). the second one gives up
setsid sh -c 'taken=0; while :; do
  [ "$(wc -c < "$0/daemon.out")" -gt 200000 ] && : > "$0/daemon.out"
  python -m bss_android.cli daemon --port 8775; code=$?
  if [ $code = 4 ]; then taken=$((taken+1)); else taken=0; fi
  [ $taken -ge 5 ] && exit
  echo "$(date "+%Y-%m-%d %H:%M:%S") [bss-android] the daemon ended (code $code), starting it again" >> "$0/daemon.log"
  sleep 5
done' $HOME/.bss-android >> $OUT 2>&1 < /dev/null &
# "started" means it answers, not only that python runs
n=0
while [ $n -lt 25 ]; do
  sleep 1
  n=$((n+1))
  if command -v curl >/dev/null 2>&1; then
    curl -s -o /dev/null -m 3 http://127.0.0.1:8775/ && { echo started; exit 0; }
  elif [ $n -ge 3 ] && pgrep -f 'bss_android.cli daemon' >/dev/null; then
    echo started
    exit 0
  fi
done
echo "the daemon doesn't answer. it said:"
tail -n 5 "$OUT"
exit 1
