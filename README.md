# Typist

<img src="typist.svg" width="96" align="right" alt="Typist icon">

Types out text as real keystrokes, for places that block pasting. Paste your text in, press Start, click where you want it, and Typist types it out key by key.

Made for Linux Mint, and should work on any Linux desktop running X11. Free and open source.

![Typist window](typist-demo.gif)

## Features

- Speed in words per minute
- Human mode: uneven rhythm, with pauses after full stops, commas and new lines
- Optional typos: now and then hits a nearby key, then backspaces and fixes it. The finished text is still exact
- Esc pauses from any window. Press it again to carry on
- Change speed, human mode and typos while paused
- Resume after a stop, from where it got to
- Handles symbols, accented letters and £
- Settings for code editors: strip indentation, tabs to spaces
- Remembers your settings
- Hover over any setting for an explanation

## Install

### Easiest: the .deb package

1. Download `typist_1.0.2_all.deb` from the [Releases page](https://github.com/sebastian-belmont/Typist/releases).
2. Double-click it and press Install. It pulls in everything it needs.
3. Typist appears in your app menu under Accessories.

To remove it, right-click Typist in the menu and choose Uninstall, or run `sudo apt remove typist`.

From a terminal instead: `sudo apt install ./typist_1.0.2_all.deb`

### From source

```
git clone https://github.com/sebastian-belmont/Typist.git
cd Typist
sh install.sh
```

This installs for your user only. To remove it, even after deleting the download:

```
sh ~/.local/share/typist/uninstall.sh
```

To run it without installing anything:

```
sudo apt install xdotool python3-gi gir1.2-gtk-3.0
python3 typist.py
```

### Building the .deb yourself

```
sh build-deb.sh 1.0.2
```

## Use

1. Paste or type your text into the box. The Paste button grabs whatever is on the clipboard.
2. Press Start typing.
3. Click into the box you want it typed into before the countdown ends.
4. Keep your hands off the keyboard while it types.

Esc pauses from anywhere. Fix whatever went wrong, click back where it was typing, then press Esc again. It counts down 3 seconds and carries on. Press Stop in the window to end a run early. Resume then picks up from where it stopped.

## Settings

| Setting | What it does |
| --- | --- |
| Speed | Words per minute. 60 to 90 looks natural. |
| Countdown | Seconds you get to click into the target box. |
| Minimise while typing | Hides the window while it types. |
| Human mode | Uneven rhythm and natural pauses. |
| Typos | Human mode only. Occasional mistakes that get corrected. |
| Strip indentation | Removes spaces at the start of each line, for code editors that auto-indent. |
| Tabs to spaces | Types tabs as four spaces. A real tab often jumps out of web text boxes. |

## Requirements

- Linux with an X11 session. This is the default on Linux Mint Cinnamon, MATE and Xfce.
- Python 3 with GTK 3 bindings (`python3-gi`, `gir1.2-gtk-3.0`)
- `xdotool`

Wayland sessions are not supported, because Wayland blocks apps from sending keystrokes to other windows.

## Known limits

- Don't touch the keyboard while it types. Keys you hold down, like Shift, will mix in.
- Code editors that auto-close brackets or quotes may double them up. Turn that off in the editor first.
- Emoji may not type in every app.

## Credits

Inspired by [TyperX](https://github.com/Meghdut-Mandal/TyperX). Typist is a separate project written from scratch.

## Licence

MIT. See [LICENSE](LICENSE).
