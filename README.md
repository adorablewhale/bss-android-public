<div align="center">

# bss-android-public

**multi-account bee swarm manager for rooted android (termux) + pc helper.**

</div>

```sh
curl -fsSL https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/install.sh | sh
```

### what it does

- **one-command setup** — installs python, openjdk-17, aapt2, sqlite, apktool, uber-apk-signer, fflags, delta config, autoexec, and starts the background daemon on a fresh rooted phone.
- **on-device apk cloner** — builds, patches for freeform multi-window, signs, and installs `com.roblox.clien1..4` right on the phone (`bss update`).
- **cookie login** — validates `.ROBLOSECURITY` and injects it straight into each clone's webview database via root (`bss login`).
- **tiled freeform + watchdog** — launches 1–4 clones into tiled windows, joins your private server, opens all cpu cores, guards `oom_score_adj`, and auto-rejoins kicks or freezes.
- **pc helper** — optional local web dashboard (`run_pc_helper.bat`) with one-click delta key flow in a dedicated brave window that closes when done.

### how to use

on a fresh rooted phone with termux installed, run the one-liner above, then:

```sh
bss update      # download & build com.roblox.clien1..4
bss login 1     # inject .ROBLOSECURITY cookie (or use the pc helper)
bss start all   # launch tiled clones into your private server
```

optional pc helper (windows):

```bat
run_pc_helper.bat --phone http://<phone-ip>:8775 --adb <phone-ip>:5555
```

### something broke?

message me on [discord](https://discord.com/users/599705734002769920), it works way better than issues here. tell me what you were doing and what happened.

---

<div align="center"><sub>🐳 <b>adorablewhale</b> · <a href="https://adorablewhale.world/me">website</a> · <a href="https://discord.com/users/599705734002769920">discord</a> · <a href="https://github.com/adorablewhale">other projects</a></sub></div>
