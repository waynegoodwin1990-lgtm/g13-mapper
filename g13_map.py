"""G13 mapper for Windows: keys, macros, M1-M3 profiles, stick and backlight.

Keep g13_test.py in the same folder. Run:  py g13_map.py   (Ctrl+C to quit)
Edit g13_config.json (created on first run), then restart.

In the config:
  "ctrl+c"                  held for as long as the G key is held
  ["ctrl+a", "ctrl+c"]      macro: each step is tapped in order
"""
import ctypes
import json
import os
import random
import subprocess
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

from g13_lcd import show_profile
from g13_test import VENDOR_ID, PRODUCT_ID, decode, hid

# In the packaged app, keep settings beside G13.exe
HOME = Path(sys.executable if getattr(sys, "frozen", False) else __file__)
CONFIG = HOME.with_name("g13_config.json")  # the Default set
SETS = HOME.with_name("g13_sets")  # one file per named set
SHEET_STATE = HOME.with_name("g13_sheet_state.json")  # what the cheat sheet shows
DEFAULT = {
    "M1": {"color": [0, 80, 255], "stick": ["w", "a", "s", "d"], "keys": {
        "G1": "1", "G2": "2", "G3": "3", "G4": "4", "G5": "5",
        "G8": "tab", "G9": "q", "G10": "e", "G11": "r", "G12": "f",
        "G15": "shift", "G16": "z", "G17": "x", "G18": "c", "G19": "v",
        "G20": "ctrl", "G21": "alt", "G22": "space"}},
    "M2": {"color": [0, 255, 80], "stick": ["up", "left", "down", "right"], "keys": {
        "G1": "ctrl+c", "G2": "ctrl+v", "G3": "ctrl+x", "G4": "ctrl+z",
        "G5": "ctrl+y", "G6": "ctrl+s", "G7": ["ctrl+a", "ctrl+c"]}},
    "M3": {"color": [255, 40, 0], "stick": ["w", "a", "s", "d"], "keys": {}},
}

# Keyboard scan codes; values above 0xFF are "extended" keys
SCAN = dict(zip("1234567890", range(0x02, 0x0C)))
for start, row in ((0x10, "qwertyuiop"), (0x1E, "asdfghjkl"), (0x2C, "zxcvbnm")):
    SCAN.update(zip(row, range(start, start + len(row))))
SCAN.update({f"f{n}": 0x3A + n for n in range(1, 11)})
SCAN.update({"f11": 0x57, "f12": 0x58, "esc": 0x01, "tab": 0x0F, "enter": 0x1C,
             "space": 0x39, "backspace": 0x0E, "ctrl": 0x1D, "shift": 0x2A,
             "alt": 0x38, "win": 0x15B, "up": 0x148, "down": 0x150,
             "left": 0x14B, "right": 0x14D, "delete": 0x153, "home": 0x147,
             "end": 0x14F, "pageup": 0x149, "pagedown": 0x151})

MEDIA = {"mute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF,
         "nexttrack": 0xB0, "prevtrack": 0xB1, "playpause": 0xB3}
MOUSE = {"click": (0x02, 0x04, 0), "rightclick": (0x08, 0x10, 0),
         "middleclick": (0x20, 0x40, 0), "scrollup": (0x800, 0, 120),
         "scrolldown": (0x800, 0, -120)}
SCAN.update(dict.fromkeys([*MEDIA, *MOUSE, "togglemouse", "repeat", "toggle", "cheatsheet"], 0))  # so they pass the name checks
SPECIAL = ("type:", "open:", "timer:")  # text, a program or website, or seconds


def type_text(text):
    for unit in memoryview(text.encode("utf-16-le")).cast("H"):
        for flags in (0x0004, 0x0006):  # Unicode key down, then up
            event = INPUT(1, UNION(ki=KEYBDINPUT(0, unit, flags, 0, 0)))
            ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))

# Named by position, because "," and "+" already separate macro steps and chords
PUNCTUATION = {"minus": 0x0C, "equals": 0x0D, "leftbracket": 0x1A, "rightbracket": 0x1B,
               "semicolon": 0x27, "apostrophe": 0x28, "backtick": 0x29, "hash": 0x2B,
               "backslash": 0x56, "comma": 0x33, "period": 0x34, "slash": 0x35}
SCAN.update(PUNCTUATION)
SCAN.update(zip([f"num{n}" for n in range(10)],
                (0x52, 0x4F, 0x50, 0x51, 0x4B, 0x4C, 0x4D, 0x47, 0x48, 0x49)))
SCAN.update({"numdecimal": 0x53, "numadd": 0x4E, "numsubtract": 0x4A,
             "nummultiply": 0x37, "numdivide": 0x135, "numenter": 0x11C,
             "rctrl": 0x11D, "rshift": 0x36, "ralt": 0x138, "f24": 0x76})
SCAN.update({f"f{n}": 0x64 + n - 13 for n in range(13, 24)})


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):  # only here so INPUT has the right size
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class UNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", UNION)]


def send(name, down):
    user32 = ctypes.windll.user32
    if name in ("togglemouse", "repeat", "toggle", "cheatsheet"):
        return  # not keys: handled elsewhere
    if name in MEDIA:
        user32.keybd_event(MEDIA[name], 0, 0 if down else 2, 0)
        return
    if name in MOUSE:
        press, release, wheel = MOUSE[name]
        flag = press if down else release
        if flag:
            user32.mouse_event(flag, 0, 0, wheel, 0)
        return
    code = SCAN[name]
    flags = 0x0008 | (0 if down else 0x0002) | (0x0001 if code > 0xFF else 0)
    event = INPUT(1, UNION(ki=KEYBDINPUT(0, code & 0xFF, flags, 0, 0)))
    ctypes.windll.user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))


def is_wait(text):
    return text.lower().startswith("wait:") and text[5:].strip().isdigit()


def vary(seconds, percent):
    """The base delay, randomly up to percent% shorter or longer."""
    return seconds * random.uniform(1 - percent / 100, 1 + percent / 100)


def is_timer(action):
    return (isinstance(action, str) and action.lower().startswith("timer:")
            and action[6:].strip().isdigit() and int(action[6:]) > 0)


def run_macro(steps, stop, loop, variation=0):
    while not stop.is_set():
        for step in steps:
            if stop.is_set():
                return
            if is_wait(step):
                stop.wait(vary(int(step[5:]) / 1000, variation))
            else:
                chord(step, True)
                time.sleep(vary(0.03, variation))  # how long the key is held
                chord(step, False)
                stop.wait(vary(0.03, variation))
        if not loop or stop.wait(0.01):
            return


def chord(text, down):
    if is_wait(text):
        return  # only means something inside a macro
    if text.lower().startswith(SPECIAL):
        kind, value = text.split(":", 1)
        if kind.lower() == "timer":
            return  # handled in the main loop
        if down and kind.lower() == "type":
            type_text(value)
        elif down:
            try:
                os.startfile(value.strip())
            except OSError as error:
                print("Couldn't open:", error)
        return
    names = text.lower().split("+")
    for name in names if down else reversed(names):
        send(name, down)


# Windows virtual key codes, used to watch the keyboard while recording
VK = {c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz1234567890"}
VK.update({f"f{n}": 0x6F + n for n in range(1, 25)})
VK.update({f"num{n}": 0x60 + n for n in range(10)})
VK.update({"numdecimal": 0x6E, "numadd": 0x6B, "numsubtract": 0x6D,
           "nummultiply": 0x6A, "numdivide": 0x6F})
VK.update({"esc": 0x1B, "tab": 0x09, "enter": 0x0D, "space": 0x20, "backspace": 0x08,
           "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "delete": 0x2E,
           "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22})
MODIFIERS = {"ctrl": 0xA2, "shift": 0xA0, "alt": 0xA4, "win": 0x5B,
             "rctrl": 0xA3, "rshift": 0xA1, "ralt": 0xA5}


def keyboard_state():
    def is_down(code):
        return bool(ctypes.windll.user32.GetAsyncKeyState(code) & 0x8000)
    for name, scan in PUNCTUATION.items():  # depends on the keyboard layout
        VK[name] = ctypes.windll.user32.MapVirtualKeyW(scan, 1)
    modifiers = [m for m, code in MODIFIERS.items() if is_down(code)]
    if "ralt" in modifiers and "ctrl" in modifiers:
        modifiers.remove("ctrl")  # AltGr also reports a left Ctrl
    return modifiers, {name for name, code in VK.items() if code and is_down(code)}


def mouse_step(value, speed):
    """Pixels to move for one stick axis (0-255, centre 128)."""
    offset = value - 128
    if abs(offset) < 25:  # dead zone, so a resting stick doesn't drift
        return 0
    amount = min((abs(offset) - 25) / 100, 1.0) ** 2 * speed * 3
    return max(1, round(amount)) * (1 if offset > 0 else -1)


def foreground_program():
    """File name of the program in front, e.g. 'notepad.exe', or ''."""
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    path = ctypes.create_unicode_buffer(1024)
    size = wintypes.DWORD(len(path))
    found = kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
    kernel32.CloseHandle(process)
    return path.value.rsplit("\\", 1)[-1].lower() if found else ""


def set_for(program):
    """The settings file of the set linked to this program, else the default."""
    for path in sorted(SETS.glob("*.json")):
        try:
            linked = json.loads(path.read_text())["M1"].get("set_program", "")
        except (OSError, ValueError, KeyError):
            continue  # a damaged set must not stop the mapper
        if program and linked.lower() == program:
            return path
    return CONFIG


def load_config(path=CONFIG):
    if path == CONFIG and not CONFIG.exists():
        CONFIG.write_text(json.dumps(DEFAULT, indent=2))
    config = json.loads(path.read_text())
    for profile in config.values():  # catch typos before anything is pressed
        actions = list(profile["stick"])
        for action in profile["keys"].values():
            actions += action if isinstance(action, list) else [action]
        for action in actions:
            if action.lower().startswith("timer:") and not is_timer(action):
                sys.exit(f"Timer needs a number of seconds: {action!r}")
            if action.lower().startswith(SPECIAL) or is_wait(action):
                continue
            for name in action.lower().split("+"):
                if name not in SCAN:
                    sys.exit(f"Unknown key in config: {name!r}")
    return config


def set_lights(device, mode, profile):
    show_profile(device, mode, profile)
    device.send_feature_report([0x07, *profile["color"], 0])
    device.send_feature_report([0x05, 1 << (int(mode[1]) - 1), 0, 0, 0])


def popup(message):
    """Show a message box without holding up the mapper."""
    print(message)
    threading.Thread(target=ctypes.windll.user32.MessageBoxW, daemon=True,
                     args=(None, message, "G13 mapper", 0x30)).start()


def main():
    try:
        load_config()
    except (Exception, SystemExit) as error:
        ctypes.windll.user32.MessageBoxW(None, f"Problem in g13_config.json:\n{error}",
                                         "G13 mapper", 0x10)
        return
    warned = False
    try:
        while True:
            device = hid.device()
            try:
                device.open(VENDOR_ID, PRODUCT_ID)
                warned = False
                session(device, load_config())
            except (OSError, ValueError):
                device.close()
                if not warned:
                    warned = True
                    popup("Can't reach the G13. Check it's plugged in and that Logitech "
                          "software is closed. I'll keep trying.")
            time.sleep(2)
    except KeyboardInterrupt:
        print("\nStopped.")


def foreground_pid():
    pid = wintypes.DWORD()
    user32 = ctypes.windll.user32
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def show_on_sheet(mode, path):
    SHEET_STATE.write_text(json.dumps({"mode": mode, "path": str(path)}))


def open_sheet(mode, path):
    """Show the cheat sheet in its own process, so the mapper keeps running."""
    script = [] if getattr(sys, "frozen", False) else [str(HOME.with_name("g13_gui.py"))]
    return subprocess.Popen([sys.executable, *script, "--sheet", mode, str(path)])


def session(device, config):
    """Run until the connection fails."""
    mode, held, active = "M1", set(), {}  # active: G13 control -> chord held down
    set_lights(device, mode, config[mode])
    print("Running in M1.")
    pressed_at = 0.0  # when the last recorded key went down
    recording, typed = None, set()  # recording: list of steps while MR is on

    def mr_light(on):
        bits = 1 << (int(mode[1]) - 1) | (8 if on else 0)
        device.send_feature_report([0x05, bits, 0, 0, 0])

    macros = {}  # G key -> (stop signal, thread)
    sheet = None  # the cheat sheet window, while open
    shown = None  # the (mode, set) it was last told to show

    def stop_macro(key):
        stop, thread = macros.pop(key)
        stop.set()
        thread.join()

    def release_all():
        for key in list(macros):
            stop_macro(key)
        for text in active.values():
            chord(text, False)
        active.clear()

    front, checked = "", 0.0
    path = CONFIG  # the set currently loaded
    timers = {}  # G13 key -> when its countdown ends
    flash_until, lit = 0.0, True
    flipped, x, y, moved = set(), 128, 128, 0.0  # flipped: toggled by a G key
    last = time.time()
    try:
        while True:
            if time.time() - last > 10:  # the PC slept: reconnect
                return  # main() reopens the G13, with no warning
            last = time.time()
            if sheet and sheet.poll() is not None:
                sheet = None
            if recording is None and time.monotonic() - checked > 0.5:
                checked = time.monotonic()
                program = foreground_program()
                if sheet and foreground_pid() == sheet.pid:
                    program = front  # clicking the sheet mustn't switch profiles
                if program != front:
                    front = program
                    previous, wanted = path, set_for(program)
                    if wanted != path:
                        try:
                            loaded = load_config(wanted)
                        except (Exception, SystemExit) as error:
                            print("Couldn't load", wanted.name, error)
                        else:
                            release_all()
                            path, config = wanted, loaded
                            flipped.clear()
                    # M1 is the general profile for any program not linked elsewhere
                    target = next((m for m, p in config.items() if m != "M1" and program
                                   and p.get("program", "").lower() == program), "M1")
                    if target != mode or path != previous:
                        release_all()
                        mode = target
                        set_lights(device, mode, config[mode])
                        print("Profile", mode, "for", program,
                              "" if path == CONFIG else f"(set: {path.stem})")
            if sheet and shown != (mode, path):
                show_on_sheet(mode, path)
                shown = mode, path
            now = time.monotonic()
            for key in [k for k, end in timers.items() if now >= end]:
                del timers[key]
                flash_until = now + 3
                ctypes.windll.user32.MessageBeep(0x30)
                print("Timer finished:", key)
            if flash_until:  # blink white for three seconds, then restore
                on = now < flash_until and int(now * 4) % 2 == 0
                if on != lit or now >= flash_until:
                    color = [255, 255, 255] if on else config[mode]["color"]
                    if now < flash_until and not on:
                        color = [0, 0, 0]
                    device.send_feature_report([0x07, *color, 0])
                    lit = on
                if now >= flash_until:
                    flash_until = 0.0
            mouse = bool(config[mode].get("stick_mouse")) != (mode in flipped)
            report = device.read(64, 100 if recording is None and not mouse else 10)
            if mouse and recording is None and time.monotonic() - moved >= 0.01:
                moved = time.monotonic()
                speed = config[mode].get("mouse_speed", 5)
                dx, dy = mouse_step(x, speed), mouse_step(y, speed)
                if dx or dy:
                    ctypes.windll.user32.mouse_event(0x0001, dx, dy, 0, 0)
            if recording is not None:
                modifiers, down = keyboard_state()
                for name in sorted(down - typed):
                    now = time.monotonic()
                    # Playback already leaves about 60 ms between steps
                    gap = min(int((now - pressed_at) * 1000) - 60, 5000)
                    if recording and config[mode].get("record_timing") and gap >= 50:
                        recording.append(f"wait:{gap}")
                    pressed_at = now
                    recording.append("+".join(modifiers + [name]))
                typed = down
            if len(report) < 8 or report[0] != 1:
                continue
            pressed, x, y = decode(report)
            for name, on, direction in zip(
                    config[mode]["stick"], (y < 60, x < 60, y > 195, x > 195),
                    ("UP", "LEFT", "DOWN", "RIGHT")):
                if on and not mouse:
                    pressed.add("STICK_" + direction)
            new, gone = pressed - held, held - pressed
            held = pressed
            for key in gone:
                if key in macros and "repeat" in config[mode]["keys"].get(key, []):
                    stop_macro(key)
                if key in active:
                    chord(active.pop(key), False)
            switch = sorted(new & {"M1", "M2", "M3"})
            if switch:
                release_all()
                recording = None
                mode = switch[0]
                set_lights(device, mode, config[mode])
                print("Profile", mode)
            if "MR" in new:
                release_all()
                recording = [] if recording is None else None
                typed = keyboard_state()[1] if recording is not None else set()
                mr_light(recording is not None)
                print("Recording: type, then press a G key"
                      if recording is not None else "Recording cancelled")
            if recording is not None:
                target = sorted(k for k in new if k[0] == "G")
                if target and recording:
                    config = load_config(path)  # keep edits made since we started
                    config[mode]["keys"][target[0]] = recording
                    path.write_text(json.dumps(config, indent=2))
                    print("Saved to", target[0], recording)
                    recording = None
                    mr_light(False)
                continue
            profile = config[mode]
            stick = dict(zip(("STICK_UP", "STICK_LEFT", "STICK_DOWN", "STICK_RIGHT"),
                             profile["stick"]))
            for key in sorted(new):
                action = stick.get(key) or profile["keys"].get(key)
                if action == "cheatsheet":
                    if sheet:
                        sheet.terminate()
                        sheet = None
                    else:
                        show_on_sheet(mode, path)
                        shown = mode, path
                        sheet = open_sheet(mode, path)
                elif is_timer(action):
                    if timers.pop(key, None):
                        print("Timer cancelled:", key)
                    else:
                        timers[key] = time.monotonic() + int(action[6:])
                        print("Timer started:", key, action[6:].strip(), "seconds")
                elif action == "togglemouse":
                    flipped ^= {mode}
                    for direction in list(stick):  # let go of any held directions
                        if direction in active:
                            chord(active.pop(direction), False)
                        held.discard(direction)
                    print("Stick toggled")
                elif isinstance(action, list):
                    if key in macros:
                        running = macros[key][1].is_alive()
                        stop_macro(key)
                        if running and "toggle" in action:
                            continue  # second press stops it
                    steps = [s for s in action if s not in ("repeat", "toggle")]
                    stop = threading.Event()
                    thread = threading.Thread(target=run_macro, daemon=True, args=(
                        steps, stop, "repeat" in action or "toggle" in action,
                        config[mode].get("delay_variation", 0)))
                    macros[key] = stop, thread
                    thread.start()
                elif action:
                    chord(action, True)
                    active[key] = action
    finally:
        if sheet:
            sheet.terminate()
        release_all()
        device.close()


if __name__ == "__main__":
    main()
