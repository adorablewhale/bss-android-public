<div align="center">

# bss-android-public

**bee swarm accounts in bluestacks or on ugphone, with a small helper on your pc that sets them up and keeps them playing.**

</div>

**[download the helper for windows](https://github.com/adorablewhale/bss-android-public/releases/latest/download/bss-helper.zip)**, unpack it into a folder that stays, and open `run_pc_helper`.

### what it does

- **sets it up** — a page in your browser goes through the steps with you and says what is done and what is your turn.
- **keeps them playing** — a game that is kicked, frozen or closed is opened again and joins your private server.
- **says what is going on** — whether adb is connected, what the helper does right now, and why it opened a game again. honey, days and history are on [beeswarm67.sbs](https://beeswarm67.sbs/app).
- **several accounts** — side by side, each with a roblox of its own.
- **bss** — delta starts the bee swarm script by itself in every game, and it goes on where it was after a rejoin.
- **delta's key** — the helper opens delta's page when a game asks for the key. you do the ads there, it types the key in.
- **a new delta** — when roblox says its version is too old, the helper looks for the new delta and puts it in, one game after the other. it asks you once whether it may do that by itself.

### bluestacks or ugphone

the helper asks once and then shows only what belongs to it. you can change it later in its settings.

| | bluestacks | ugphone |
|---|---|---|
| **where** | on your windows pc | in the cloud. any other rooted android goes the same way |
| **plays** | while the pc, bluestacks and the helper are on | also while your pc is off |
| **you switch on** | android debug bridge: the gear, then advanced | root and adb, in the app of ugphone |
| **accounts** | one in each window of bluestacks | up to eight on one phone, as many as its memory holds |
| **tried** | since 24 december 2026, with android 9. not yet: days on end, several windows at once | for a long time, on android 10 |

a game takes about 1.6 gb of memory, on top of what android itself needs.

### how to use

1. unpack the zip into a folder that stays, open **run_pc_helper**. windows may warn you, because i didn't pay anybody to sign it. the files are plain text, so you can look into them first.
2. it is written in python. when your pc has none, or one older than 3.10, it gets its own from [python.org](https://www.python.org/downloads/): 12 mb, for the helper alone, nothing else on your pc changes.
3. a page opens. only your own pc can open it. the black window closes by itself then: the helper goes on without one, and its icon near the clock opens the page and ends it.
4. say where your games run, log in with discord, and take the next step it shows. every step in words, also what comes after: [bluestacks](https://beeswarm67.sbs/guides/bluestacks), [ugphone](https://beeswarm67.sbs/guides/ugphone).

you need a discord account, and roblox accounts you could do without: scripts are against roblox's rules, and an account can get banned for it.

### the login

the helper runs only for somebody who is logged in on [beeswarm67.sbs](https://beeswarm67.sbs). it goes with discord, there is no password to make up.

press **log in with discord** in the helper. a page of the site opens and shows four letters. press **connect** only when they are the same as in the helper: then it is yours and nobody else's.

when the site is down, the helper goes on for a day after its last answer. you can log out in the helper, or on the site in your settings, where every helper of yours is listed. the bee swarm script has a login of its own, once for every roblox account.

### updating

the helper looks for a new version when it starts and every six hours. it installs one by itself when nothing is going on, and the games stay open. you would rather decide yourself? switch off **install updates by itself** in its settings, under updates. then it only tells you.

an update is the zip from this page. the helper checks its checksum, tries the new version once, changes its files and starts again. one that doesn't run on your pc is taken back and not tried again. your settings, your logins and the games stay as they are. something is worse than before? **go back to the one before** is in the same place.

on ugphone the phone has a part of its own. with root it follows the helper by itself while the games play on, and one that doesn't start is taken back. without root the helper says when it is older and updates it with a press.

### what it sends, and what it doesn't

- **to beeswarm67.sbs:** the key it got at the login, its version, and whether you play in bluestacks or on ugphone. at the start, a few times a day, and when you change it. like every website it sees the address you come from. it keeps your discord name, number and picture, when you logged the helper in, when it was last on, its version, and that one word. nothing else about your pc or phone, unless you say yes to the next one.
- **its log, to the same site, only after your yes:** the helper asks once. it holds what the helper did and what went wrong, your roblox names, the versions of windows, bluestacks, android, delta and the helper, the name of your browser, the size of the screen, how many games are open, whether delta asks for its key, whether a private server is saved, and whether the games draw less to save power. it lies under your discord name for 30 days and only i see it. **sending the log** in its settings shows it, switches it off and has **delete what was sent**.
- **the live picture, to the same site, only if you switch it on:** **live on the website** in its settings is off until you say yes. then, and only while you look at an account on the site and pressed **watch live**, the picture of the whole phone or of the whole bluestacks window goes through beeswarm67.sbs to your own browser, also what isn't a game on it. only you can see it, logged in with your discord. nothing of it is kept, not there and not on your pc.
- **to github:** the question for the newest version, and the download of it, by itself or when you press the button.
- **to roblox:** your login, when you sign an account in, and on ugphone every few hours to see whether it still works. it goes from you to roblox and into the copy of roblox on your phone, nowhere else.
- **to discord:** a message in your own channel when a game is down, only if you switch that on.
- **never to me or to the site:** your roblox login, your private server link, delta's key, a password, files of yours, or a list of what is on your pc.
- what the bee swarm script records is its own question. it asks before it does anything, in the game or on the page of the helper.

### your accounts

- **a roblox cookie is a login.** whoever has it is in your account. never send it to anybody, me included.
- the helper keeps no copy of it, and it isn't in a log. in bluestacks it never even sees it: you sign in inside the game.
- the login of the helper lies on your pc, sealed by windows for your user. a copy of the file is worth nothing on another pc.
- the phone's part only answers the phone itself and the pc on its usb cable or adb. other apps on the phone and websites are turned away.
- your server link stands in `accounts.json` on the phone, which only termux and root can read. bss only shows the end of it.
- the files in here are plain python and javascript, look for yourself what they do with it. `SHA256SUMS` says how they left my pc: `sha256sum -c SHA256SUMS`.

### on the phone itself, without a pc

for ugphone and other phones with root. get [termux](https://f-droid.org/packages/com.termux/) from f-droid (the one from the play store makes trouble), open it and paste

```sh
curl -fsSL https://raw.githubusercontent.com/adorablewhale/bss-android-public/main/install.sh | sh
```

it takes a few minutes and about 3 gb of storage while the copies are made. your phone asks whether termux may have root: say yes. after that you only type `bss`: a menu, and enter always takes the next step. the same line again brings a new version, your accounts and the copies stay.

you don't need the words, but they are quicker. `bss help` shows all of them.

```sh
bss status             # what every game does
bss start              # opens all of them. bss start 2: only that one
bss stop               # closes them, and they stay closed
bss login 1            # signs account 1 in
bss link all '<link>'  # the private server. bss link 2 '<link>': a server of its own, bss link 2 none: takes it away again
bss key                # gives delta its key
bss connect            # the login of the script with discord
bss update             # new copies after an update of roblox
bss doctor             # what is missing and what to do about it
```

### what it changes

- **on your pc:** nothing outside of its own folder and `%LOCALAPPDATA%\bss-android`, where its settings are. with your press it lets windows install adb, a small program from google. it starts with windows only if you switch that on in its settings: one line in the registry, which goes when you switch it off.
- **in bluestacks:** it installs delta, puts the starter of bss into its folder and switches autoexecute on. the settings of bluestacks stay as they are.
- **on ugphone:** it installs termux, its own part and the copies of roblox. at the first start games open in windows, animations go off, the screen doesn't turn, and some memory settings of the kernel change until the phone is restarted. `bss restore` puts back what was there before.

the size of your screen stays as it is. it may still go off by itself, and the games stop soon after: `bss awake on` keeps it lit, `bss awake off` ends it.

### removing it completely

1. in the settings of the helper switch **start with windows** off, if it is on, and **log out**. then right click its icon near the clock, behind the small arrow there, and choose **quit**.
2. delete its folder, and the folder `%LOCALAPPDATA%\bss-android` (paste that into the address bar of the explorer).
3. bluestacks: uninstall roblox in it and delete the folder `Delta` in its files, or delete the whole window in the multi-instance manager.
4. ugphone: `bss restore`, then `bss down`, uninstall the copies of roblox like any app, and delete the folders `~/bss-android` and `~/.bss-android`. `bss boot` told you which file starts it with the phone, delete that one too.
5. what the site has of you is deleted in your settings on [beeswarm67.sbs](https://beeswarm67.sbs/app).

adb stays until you uninstall it in windows, like any program, and so does a python that you installed yourself. the one the helper got lies in the folder of step 2.

### what doesn't work

- a phone without root. only emulators let adb in from inside.
- the key of delta without its page: nothing here gets it for you.
- the same account in two places: roblox throws one of them out.
- some phones have windows switched off by their maker. the games then lie on top of each other, and android may freeze the ones behind.

### something broke?

what the messages mean is in the [guide for that](https://beeswarm67.sbs/guides/troubleshooting). if it isn't there, message me on [discord](https://discord.com/users/599705734002769920), it works way better than issues here. tell me what you were doing and what happened.

---

<div align="center"><sub>🐳 <b>adorablewhale</b> · <a href="https://adorablewhale.world/me">website</a> · <a href="https://discord.com/users/599705734002769920">discord</a> · <a href="https://github.com/adorablewhale">other projects</a></sub></div>
