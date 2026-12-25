#!/data/data/com.termux/files/usr/bin/sh
# puts bss-android on an android phone or emulator, or updates it. type this in termux:
#   curl -fsSL https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/install.sh | sh
# it changes nothing outside of termux except delta's own settings and its autoexec folder.
# without a terminal (the pc helper starts it like that) it asks nothing and every line of it starts with [bss]. it ends with 0 only when all of it worked.
set -eu

STEPS=7
STEP=0
PRETTY=""
CHILD=""
COLS=40
BOLD="$(printf '\033[1m')"
OFF="$(printf '\033[0m')"

# a narrow screen, and no word is broken: the text, what stands before it, as many blanks, bold or not
words() {
  set -f
  line=""
  before=$2
  for word in $1; do
    if [ -n "$line" ] && [ $((${#3} + ${#line} + ${#word} + 2)) -gt "$COLS" ]; then
      printf '%s%s%s\n' "$before${4:-}" "$line" "${4:+$OFF}"
      before=$3
      line=$word
    else
      line="${line:+$line }$word"
    fi
  done
  printf '%s%s%s\n' "$before${4:-}" "$line" "${4:+$OFF}"
  set +f
}

say() { if [ -n "$PRETTY" ]; then words "$*" "     " "     "; else echo "[bss] $*"; fi; }

fail() {
  trap - INT TERM
  if [ -n "$PRETTY" ]; then { echo; words "$1" " ${BOLD}x " "   " "$BOLD"; words "${2:-}" "   " "   "; echo; } >&2; else echo "[bss] it didn't work: $1. ${2:-}" >&2; fi
  exit 1
}

step() {
  STEP=$((STEP + 1))
  WHAT=$1
  if [ -n "$PRETTY" ]; then words "$1${2:+ ($2)}" " $(printf '\033[90m')$STEP/$STEPS$OFF " "     "; else echo "[bss] step $STEP of $STEPS: $1${2:+ ($2)}"; fi
}

clock() { printf '%d:%02d' $(($1 / 60)) $(($1 % 60)); }

# runs something long: what it prints goes into the log, and one can see that it still works
work() {
  began=$(date +%s)
  "$@" >>"$LOG" 2>&1 </dev/null &
  CHILD=$!
  n=0
  next=30
  while kill -0 "$CHILD" 2>/dev/null; do
    took=$(($(date +%s) - began))
    if [ -n "$PRETTY" ]; then
      dots=$((n % 10)); [ "$dots" -lt 6 ] || dots=$((10 - dots))
      printf '\r     \033[90m%s-(")%s  %s\033[0m\033[K' "$(printf '%.*s' $((dots * 2)) ..........)" "$(printf '%.*s' $((10 - dots * 2)) ..........)" "$(clock "$took")"
      n=$((n + 1))
    elif [ "$took" -ge "$next" ]; then
      echo "[bss] still $WHAT, $(clock "$took")"
      next=$((next + 30))
    fi
    if [ -n "$PRETTY" ] || [ "$took" -lt 2 ]; then sleep 0.2 2>/dev/null || sleep 1; else sleep 1; fi
  done
  [ -z "$PRETTY" ] || printf '\r\033[K'
  if wait "$CHILD"; then CHILD=""; return 0; else CHILD=""; return 1; fi
}

last_words() {
  say "the last lines of $(short "$LOG"):" >&2
  tail -n 6 "$LOG" 2>/dev/null | while IFS= read -r said; do if [ -n "$PRETTY" ]; then printf '     %s\n' "$said"; else echo "[bss]   $said"; fi; done >&2 || true
}

stopped() {
  trap - INT TERM
  [ -z "$CHILD" ] || { pkill -P "$CHILD" 2>/dev/null || true; kill "$CHILD" 2>/dev/null || true; }
  [ -z "$PRETTY" ] || printf '\r\033[K'
  say "stopped. type the same line again, it goes on where it was"
  exit 130
}

# everything is read before anything runs: through `curl | sh` a program that reads from the keyboard would eat the rest of this file
main() {
  # the pc helper may start this through root, and then none of termux' own words are set
  [ -n "${PREFIX:-}" ] && [ -e "$PREFIX/bin/pkg" ] || PREFIX=/data/data/com.termux/files/usr
  case "${HOME:-/}" in /|/data|/root|/sdcard*|/storage*) HOME=/data/data/com.termux/files/home ;; esac
  case ":$PATH:" in *":$PREFIX/bin:"*) ;; *) PATH="$PREFIX/bin:$PATH" ;; esac
  [ -w "${TMPDIR:-/nowhere}" ] || TMPDIR="$PREFIX/tmp"
  export PREFIX HOME PATH TMPDIR
  REPO_URL="${BSS_ANDROID_REPO:-https://github.com/adorablewhale/bss-android-public.git}"
  BRANCH="${BSS_ANDROID_BRANCH:-main}"
  DIR="${BSS_ANDROID_DIR:-$HOME/bss-android}"
  LOG="$HOME/.bss-android/install.log"

  if [ -t 1 ] && [ -z "${NO_COLOR:-}" ] && [ "${TERM:-dumb}" != dumb ]; then PRETTY=yes; fi
  if [ -n "$PRETTY" ]; then
    COLS="$( { stty size </dev/tty | cut -d ' ' -f 2; } 2>/dev/null || true)"
    case "$COLS" in ''|*[!0-9]*|?) COLS=${COLUMNS:-40} ;; esac
    [ "$COLS" -le 76 ] || COLS=76
    title
  fi
  [ -e "$PREFIX/bin/pkg" ] || fail "this isn't termux" "it belongs into the app termux on the phone, the one from f-droid or github. the one in the play store is different"
  [ "$(id -u)" != 0 ] || fail "this runs as root" "type it as the normal termux user"
  mkdir -p "$HOME/.bss-android" "$TMPDIR" || fail "termux can't write into its own folder" "is the storage full? delete something, then run this again"
  : >"$LOG" || fail "$LOG can't be written" "it belongs to root from an earlier time. delete it, then run this again"
  trap stopped INT TERM
  if [ "${1:-}" = --files ]; then only_files; return; fi

  step "looking at this phone"
  look_at_phone
  # an emulator (a pc's processor) is asked through adb first: magisk lets adb's shell in without a question on the screen
  if emulator || ! find_root; then WAY=later; fi

  step "bringing termux up to date" "some minutes"
  export DEBIAN_FRONTEND=noninteractive
  work heal || true
  # termux wants everything new or nothing: a new python with an old library doesn't start
  work new_packages || { last_words; fail "termux couldn't get its packages" "is the phone online? type termux-change-repo and take another mirror, then run this again"; }

  step "getting python, git and the tools for clones" "some minutes"
  if [ "$WAY" = later ]; then
    work packages install android-tools || { last_words; fail "adb didn't install" "run this again"; }
    find_adb || { emulator && find_root; } || no_rights
    [ "$WAY" != adb ] || say "this device gives no root, so bss takes adb's rights. they are enough for nearly everything"
  fi
  # aapt brings zipalign, android-tools brings adb
  work packages install python git curl aapt aapt2 android-tools || { last_words; fail "a package didn't install" "run this again"; }

  step "getting java" "it is big, some minutes"
  command -v java >/dev/null 2>&1 || work packages install openjdk-17 || work packages install openjdk-21 || { last_words; fail "java didn't install" "run this again"; }

  step "putting bss into $(short "$DIR")"
  was="$(version)"
  put_files
  is="$(version)"
  [ -z "$is" ] || say "this is bss $is$(if [ -n "$was" ] && [ "$was" != "$is" ]; then echo ", it was $was"; fi)"
  wrapper || fail "the command bss couldn't be written" "is the storage full? delete something, then run this again"
  # what root wrote there before would be in the way
  [ "$WAY" = adb ] || as_root "chown -R $(id -u):$(id -g) '$DIR' '$HOME/.bss-android' 2>/dev/null; true" >>"$LOG" 2>&1 || true

  # the downloads folder. without it bss reads there with root
  if ! ls /sdcard/Download >/dev/null 2>&1 && command -v termux-setup-storage >/dev/null 2>&1; then
    say "termux asks for your files now: that is for finding delta in your downloads. no is fine too"
    termux-setup-storage </dev/null >/dev/null 2>&1 || true
  fi

  # (unbuffered: java writes into the same log, and the lines have to stay in their order)
  step "getting the clone maker, and telling delta to start the script" "about a minute"
  work "$PREFIX/bin/bss" doctor --fix || { last_words; fail "something is still missing, the lines above say what" "run this again"; }

  step "starting the phone part"
  work "$PREFIX/bin/bss" up || { last_words; fail "the phone part didn't start" "bss doctor says what is missing"; }
  if work "$PREFIX/bin/bss" boot; then say "it starts again by itself when the phone restarts"; else say "after a restart of the phone open termux and type bss"; fi

  trap - INT TERM
  if [ -n "$PRETTY" ] && (: </dev/tty) 2>/dev/null; then
    printf '\n \033[1mbss is ready.\033[0m from now on you only type: bss\n\n'
    sleep 2
    exec "$PREFIX/bin/bss" </dev/tty
  fi
  say "done. next: type bss in termux, it leads you through the rest"
}

# an update by itself, from the pc helper: bss's own files and nothing else, while the games run. when the new one doesn't start, the one before comes back
only_files() {
  STEPS=2
  new="$(cd "$(dirname "$0")" && pwd -P)"
  before="$HOME/.bss-android/before"
  [ -f "$DIR/bss_android/cli.py" ] && [ -f "$new/bss_android/cli.py" ] || fail "there is no phone part to renew" "set the phone up first"
  find_root || find_adb || no_rights
  step "trying the new files"
  (cd "$new" && PYTHONPATH="$new" PYTHONDONTWRITEBYTECODE=1 work "$PREFIX/bin/python3" -c 'import bss_android.cli, bss_android.supervisor') ||
    { last_words; fail "the new files don't run with this phone's python, so nothing was changed" "set the phone up again"; }
  [ "$WAY" = adb ] || as_root "chown -R $(id -u):$(id -g) '$DIR' '$HOME/.bss-android' 2>/dev/null; true" >>"$LOG" 2>&1 || true
  rm -rf "$before" && mkdir -p "$before" && cp -r "$DIR/bss_android" "$DIR/autoexec" "$before/" || fail "the files that are there couldn't be kept, so nothing was changed" "is the storage full?"
  step "putting bss into $(short "$DIR")"
  if cp -rf "$new/." "$DIR/" && work "$PREFIX/bin/bss" up; then trap - INT TERM; say "this is bss $(version)"; return; fi
  last_words
  rm -rf "$DIR/bss_android" "$DIR/autoexec"
  cp -r "$before/." "$DIR/"
  work "$PREFIX/bin/bss" up || true
  fail "the new phone part didn't start, the one before is back" "set the phone up again in the helper"
}

title() {
  cat <<'ART'

  _                         __ _
 | |__  ___ ___            /  | \
 | '_ \/ __/ __|   . ' .   \_ |_/
 | |_) \__ \__ \ '      ' -(|||||")
 |_.__/|___/___/            ' ' '

ART
}

version() { sed -n 's/^VERSION = "\([^"]*\)".*/\1/p' "$DIR/bss_android/common.py" 2>/dev/null || true; }

# a path in termux' home, short enough for a narrow screen
short() { case "$1" in "$HOME"/*) printf '~/%s' "${1#"$HOME"/}" ;; *) printf '%s' "$1" ;; esac; }

look_at_phone() {
  sdk="$(getprop ro.build.version.sdk 2>/dev/null || true)"
  release="$(getprop ro.build.version.release 2>/dev/null || true)"
  case "$sdk" in ''|*[!0-9]*) sdk=29 ;; esac
  if [ "$sdk" -lt 28 ]; then say "android $release is older than what bss is made for (9 to 13). it may not work"; fi
  if [ "$sdk" -gt 33 ]; then say "android $release is newer than what bss was tried on (9 to 13). tell me if something is odd"; fi
  case "$(uname -m)" in
    aarch64|arm64|x86_64|amd64) ;;
    *) say "this phone is a 32 bit one ($(uname -m)). delta and the clones may not run on it" ;;
  esac
  free="$(df -k "$HOME" 2>/dev/null | tail -n 1 | tr -s ' ' | cut -d ' ' -f 4 || true)"
  case "$free" in ''|*[!0-9]*) free=9999999 ;; esac
  if [ "$free" -lt 700000 ]; then fail "only $((free / 1000)) mb of the storage are free" "this takes about 1 gb and the clones 3 more. delete something, then run this again"; fi
  if [ "$free" -lt 4000000 ]; then say "only $((free / 1000)) mb of the storage are free. making the clones needs about 3 gb, so delete something before that"; fi
}

emulator() { case "$(uname -m)" in x86_64|amd64|i?86) return 0 ;; *) return 1 ;; esac; }

# every su takes a command its own way
find_root() {
  command -v su >/dev/null 2>&1 || return 1
  say "asking for root. if the phone shows a window, allow it"
  for way in "su -c" "su 0 sh -c" "su root sh -c"; do
    if [ "$(as_root 'id -u' "$way" 2>/dev/null | tail -n 1 || true)" = 0 ]; then WAY=$way; return 0; fi
  done
  return 1
}

# also an emulator without root lets adb in, from termux itself too
find_adb() {
  tries=0
  while [ "$tries" -lt 12 ]; do
    adb connect 127.0.0.1:5555 >>"$LOG" 2>&1 </dev/null || true
    case "$(adb -s 127.0.0.1:5555 shell id -u 2>&1 </dev/null | tr -d '\r' | tail -n 1 || true)" in
      0) WAY=adb-root; return 0 ;;
      2000)
        WAY=adb
        if [ "$(as_root 'id -u' adb-su 2>/dev/null | tr -d '\r' | tail -n 1 || true)" = 0 ]; then WAY=adb-su; fi
        return 0 ;;
      *nauthorized*|*authorizing*)
        [ "$tries" -gt 0 ] || say "the phone asks whether termux may use adb. say yes, and tick always"
        sleep 5 ;;
      *offline*) sleep 2 ;;
      *) return 1 ;;
    esac
    tries=$((tries + 1))
  done
  return 1
}

no_rights() {
  if command -v su >/dev/null 2>&1; then
    fail "root said no" "allow termux in the phone's root app (magisk, kernelsu: superuser), then run this again"
  fi
  fail "this device has no root, and adb is off" "switch adb on (bluestacks: settings, advanced, android debug bridge), then run this again"
}

as_root() {
  case "${2:-$WAY}" in
    adb-su) adb -s 127.0.0.1:5555 shell "su -c '$(printf '%s' "$1" | sed "s/'/'\\\\''/g")'" </dev/null; return ;;
    adb*) adb -s 127.0.0.1:5555 shell "$1" </dev/null; return ;;
  esac
  # android's programs must not find termux's libraries first
  # shellcheck disable=SC2086
  env -u LD_PRELOAD -u LD_LIBRARY_PATH ${2:-$WAY} "$1" </dev/null
}

packages() {
  apt-get -y -o DPkg::Lock::Timeout=120 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@" </dev/null
}

heal() { dpkg --configure -a --force-confdef --force-confold; }  # when it was stopped in the middle the last time

new_packages() { { apt-get update || pkg update -y; } && packages full-upgrade; }

put_files() {
  here=""
  case "$0" in *install.sh) here="$(cd "$(dirname "$0")" && pwd -P)" ;; esac  # started from a file, not through curl
  if [ -n "$here" ] && [ -f "$here/bss_android/cli.py" ]; then
    mkdir -p "$DIR"
    if [ "$here" != "$(cd "$DIR" && pwd -P)" ]; then
      cp -rf "$here/." "$DIR/" || fail "the files couldn't be copied into $DIR" "is the storage full? delete something, then run this again"
    fi
  else
    work get_files || { last_words; fail "github didn't give the files" "is the phone online? then run this again"; }
  fi
  [ -f "$DIR/bss_android/cli.py" ] || fail "$DIR holds something else" "rename that folder, then run this again"
}

# your accounts.json isn't one of the files, so it stays
get_files() {
  if [ -d "$DIR/.git" ]; then
    git -C "$DIR" remote set-url origin "$REPO_URL" && git -C "$DIR" fetch -q --depth 1 origin "$BRANCH" && git -C "$DIR" reset -q --hard FETCH_HEAD
    return
  fi
  rm -rf "${HOME:?}/.bss-android/new"
  git clone -q --depth 1 -b "$BRANCH" "$REPO_URL" "$HOME/.bss-android/new" || return 1
  mkdir -p "$DIR"
  cp -rf "$HOME/.bss-android/new/." "$DIR/" || return 1  # an older copy without git, or an accounts.json that waits there, may be in it
  rm -rf "${HOME:?}/.bss-android/new"
}

wrapper() {
  cat >"$PREFIX/bin/bss" <<BSS && chmod 755 "$PREFIX/bin/bss"
#!$PREFIX/bin/sh
export HOME='$HOME' PREFIX='$PREFIX' PYTHONPATH='$DIR' PYTHONUNBUFFERED=1 LANG="\${LANG:-en_US.UTF-8}"
case ":\$PATH:" in *":\$PREFIX/bin:"*) ;; *) PATH="\$PREFIX/bin:\$PATH" ;; esac
[ -w "\${TMPDIR:-/nowhere}" ] || TMPDIR="\$PREFIX/tmp"
export PATH TMPDIR
exec "\$PREFIX/bin/python3" -m bss_android.cli "\$@"
BSS
}

main "$@"
