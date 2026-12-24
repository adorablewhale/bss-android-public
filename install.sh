#!/data/data/com.termux/files/usr/bin/sh
# One-command fresh-install bootstrap for bss-android on Termux + root.
# Usage:
#   sh install.sh
#   curl -fsSL https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/install.sh | sh
set -eu

T_HOME="${HOME:-/data/data/com.termux/files/home}"
T_USR="${PREFIX:-/data/data/com.termux/files/usr}"
REPO_URL="${BSS_ANDROID_REPO:-https://github.com/adorablewhale/bss-android-public.git}"
INSTALL_DIR="${BSS_ANDROID_DIR:-$T_HOME/bss-android}"

echo "[bss-android] checking root access..."
if [ "$(su -c 'id -u' 2>/dev/null || echo '')" != "0" ]; then
  echo "[bss-android] error: root (su) is required. grant Termux root access first, then re-run."
  exit 1
fi

echo "[bss-android] installing Termux packages (python, openjdk-17, aapt2, sqlite, git, curl)..."
yes | pkg update -y >/dev/null 2>&1 || pkg update -y
for pkg_name in python openjdk-17 aapt2 sqlite git curl; do
  if ! dpkg -s "$pkg_name" >/dev/null 2>&1; then
    pkg install -y "$pkg_name"
  fi
done

# If run from inside an existing checkout, sync/use it; otherwise clone/pull
if [ -f "./bss_android/cli.py" ] && [ "$(pwd)" = "$INSTALL_DIR" ]; then
  echo "[bss-android] using existing checkout at $INSTALL_DIR"
elif [ -f "./bss_android/cli.py" ]; then
  echo "[bss-android] copying local files into $INSTALL_DIR"
  mkdir -p "$INSTALL_DIR"
  cp -rf ./* "$INSTALL_DIR/"
elif [ -d "$INSTALL_DIR/.git" ]; then
  echo "[bss-android] updating $INSTALL_DIR"
  git -C "$INSTALL_DIR" pull --ff-only || true
else
  echo "[bss-android] cloning $REPO_URL -> $INSTALL_DIR"
  git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
fi

echo "[bss-android] installing 'bss' command into $T_USR/bin/bss..."
mkdir -p "$T_USR/bin" "$T_HOME/.bss-android/tools" "$T_HOME/.bss-android/work" "$T_HOME/.bss-android/out"
cat << EOF > "$T_USR/bin/bss"
#!/data/data/com.termux/files/usr/bin/sh
export HOME='$T_HOME'
export PREFIX='$T_USR'
export PATH='$T_USR/bin:/system/bin:/system/xbin:'"\$PATH"
export LD_LIBRARY_PATH='$T_USR/lib'
export PYTHONPATH='$INSTALL_DIR'
exec '$T_USR/bin/python3' -m bss_android.cli "\$@"
EOF
chmod 755 "$T_USR/bin/bss"

echo "[bss-android] running setup (apk tools, fflags, delta config, autoexec, display optimizations)..."
"$T_USR/bin/bss" doctor --fix

echo "[bss-android] checking boot persistence..."
"$T_USR/bin/bss" boot || true

echo "[bss-android] starting background daemon on :8775..."
su -c "sh '$INSTALL_DIR/bss_android/start_daemon.sh'"

echo ""
echo "[bss-android] install complete!"
echo "  next steps:"
echo "    1. bss update        # download/build/install com.roblox.clien1..4"
echo "    2. bss login 1       # inject .ROBLOSECURITY cookie into clone 1 (or use PC helper)"
echo "    3. bss start all     # launch tiled clones into your private server"
echo "    4. bss               # interactive menu"
