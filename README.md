# G13 Mapper

Unofficial software for the Logitech G13 gameboard on Windows 11, written in Python.
It is not affiliated with or endorsed by Logitech.

![Settings window](docs/settings-window.png)

## Features

- Key bindings, shortcuts and macros, with pauses, repeat, toggle and delay variation
- Macro recording with the MR key
- M1, M2 and M3 profiles, plus named sets that switch with the program in front
- Thumbstick as keys or as a mouse
- Actions: open programs and websites, type text, media, volume, mouse buttons, timers
- Backlight colour per profile
- Movable on-screen cheat sheet
- Graphical settings window, with the option to use a photo of your own pad
- Tray icon, start with Windows, backup and restore

## Setup

1. Install Python 3 from [python.org](https://www.python.org/downloads/).
2. Close any Logitech software that is using the G13.
3. In a terminal opened in this folder:

```
py -m pip install -r requirements.txt
py g13_gui.py
```

Press **Help** in the window for a guide. **Ctrl+`** quits.

To build a standalone app, run `build_g13.bat`. The result is in `dist\G13`.

## Files

| File | Purpose |
|---|---|
| `g13_gui.py` | Settings window, tray icon and cheat sheet |
| `g13_map.py` | Reads the G13 and sends keys |
| `g13_lcd.py` | Screen drawing (experimental) |
| `g13_test.py` | Connection test and key decoding |

## Known limitations

- Text does not yet appear on the G13's own screen.
- Some games ignore simulated key presses. Many online games ban macros.
- If a game runs as administrator, run this app as administrator too.

## Licence

Released under the [MIT License](LICENSE).
