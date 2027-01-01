# what is new

what changed for people who use bss android and its helper, the newest first. the script has a list of its own.

## 0.3.9 - 2026-12-31
- retro swarm challenge: walks through the lobby, starts the script in the round, and brings the account home after it. needs script 2.3.7-beta.20
- bluestacks: a game that lands in roblox's own menu gets its link again after about 15 s. coming back takes about 40 s instead of 75
- bluestacks with several windows: every account says in which window it plays, "show me the window" brings that one to the front, and a closed window still says whose it is
- bluestacks: starting it is one button for each window, with its name and the account in it
- bluestacks: the same account in two windows is said, they would throw each other out for ever

## 0.3.8 - 2026-12-31
- bluestacks: when a game loses its connection or comes back from the hive hub and stays in roblox's own menu, its link goes out again after 45 s. before, that took more than four minutes
- bluestacks: the helper waits until a window has really started, so it no longer opens a game too early, says "android refused it", or sends the link twice
- bluestacks: roblox may crash twice right after a window has started. the helper tries four times now before it leaves the game closed
- bluestacks: your private server link can be saved while all windows are closed, and a game that never answers says that roblox may want you to sign in there
- two bluestacks windows are no longer mixed up in the first seconds after they open

## 0.3.7 - 2026-12-31
- live view: press watch live on an account's page on beeswarm67.sbs to see its game move. only you can see it and nothing is kept. it is off until you switch it on in the helper's settings
- when roblox says it is out of date, the helper presses not now, never upgrade, and looks for the new delta. it asks you once before it installs one, and does one clone after the other
- a clone that doesn't come back with the new delta gets the old one again, and the others keep theirs
- delta's key goes in more reliably: the helper finds the key box on more screens, and tries once more when a tap or a letter got lost
- a game whose window was hidden, or that android calls not responding, is brought back sooner

## 0.3.6 - 2026-12-28
- ugphone: when roblox ends the login of an account, the helper says so and stops opening its game again and again
- ugphone: "sign them all in" opens one window after the other, and each game starts by itself afterwards
- signing in as somebody else than the account of that place is refused, so nobody gets mixed up

## 0.3.5 - 2026-12-25
- hive hub: from the next version of the script on it goes there by itself for its quests and the free sticker. this version starts the script there too and brings the account back when it is done

## 0.3.4 - 2026-12-25
- ugphone: your vpn is left alone. 0.3.3 made tailscale the always-on vpn when it was installed: "put it back as it was" in the settings undoes that
- the helper runs below your games now. in 0.3.3 that didn't work, and nothing said so. bluestacks and your browser start as usual
- the readme says what the log holds, and how to close the helper for good

## 0.3.3 - 2026-12-25
- the helper runs without a black window now: an icon near the clock, a switch to start with windows, and a message when you are needed
- ugphone: tailscale is set to start on boot automatically when installed, and ugphone is no longer asked to restart for windows
- the helper runs at lower cpu priority on windows so games always come first

## 0.3.2 - 2026-12-24
- the helper asks once whether it may send its cleaned log to help fix what goes wrong on your pc, with a switch in settings and a button to delete what was sent

## 0.3.1 - 2026-12-24
- ugphone: the setup from the pc stopped with "root said no" although the phone has root. it finds it now
- ugphone: delta didn't get the script's loader at the first setup, and the setup ended with "something is still missing"
- a file that couldn't be written on the phone is said now, before it counted as done

## 0.3.0 - 2026-12-24
- bluestacks works too: one switch in its settings, and the helper on your pc does the rest. no root, no terminal
- the helper asks once where your games run, bluestacks or ugphone, and then shows only what belongs to it
- the helper has a page with steps now: it says what is done and what is your turn, from an empty phone to a playing game
- the steps say what to press and where, for somebody who never heard of adb, root or an executor. what you do by hand is told line by line
- one line on the helper's page says whether adb is connected and what the helper does right now
- open that line for the depth: address, android, when it answered last, every window of bluestacks, and the last ten things the helper did and why
- when adb loses the phone the page says since when, what it means and when it tries again, and has a button for it
- no python on your pc? the helper gets its own from python.org at the first start, 12 mb, checked before it is unpacked. nothing to install
- the black window tells what to do when that didn't work, when the zip wasn't unpacked, and when the helper runs already
- log in with discord on beeswarm67.sbs before you use the helper. when the site is down it goes on for a day
- new versions of the helper go in by themselves when nothing is going on, and the games stay open. a switch in the settings lets you decide yourself
- a new version that doesn't run on your pc is taken back, and one press goes back to the one before
- with root the phone's part follows the helper by itself, and so does the loader in bluestacks
- the phone's part answers only the phone itself and your pc over adb. in 0.1 every program in the same network could ask it
- games come back by themselves after a kick, a freeze, home, or when android closed them, and always into your private server
- on the phone you type bss and get a menu, and bss restore puts back every setting of android that was changed
- up to eight copies of roblox on one phone, and it says how many your memory is enough for
- the files are plain python and javascript now, in 0.1 they were packed

## 0.1.0 - 2026-12-24
- the first one: copies of roblox on a rooted phone, side by side in one private server
