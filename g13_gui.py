"""Settings window and tray icon for the G13 mapper.

Setup:  py -m pip install pystray pillow
Run:    py g13_gui.py
"""
import ctypes
import json
import queue
import signal
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog, ttk

from g13_map import CONFIG, SCAN, SETS, SHEET_STATE, is_timer, is_wait, keyboard_state, load_config

MAPPER = Path(__file__).with_name("g13_map.py")
FROZEN = getattr(sys, "frozen", False)  # True inside G13.exe
SHEET_PLACE = CONFIG.with_name("g13_sheet_place.json")
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# Rows roughly as they sit on the G13
ROWS = [[f"G{n}" for n in range(1, 8)], [f"G{n}" for n in range(8, 15)],
        [f"G{n}" for n in range(15, 20)], ["G20", "G21", "G22"],
        ["THUMB_LEFT", "THUMB_DOWN", "STICK_CLICK"]]
# (row, column) for each key; columns are half a key wide, to stagger rows
PLACES = {key: (row, (0, 0, 2, 4)[row] + 2 * i)
          for row, keys in enumerate(ROWS[:4]) for i, key in enumerate(keys)}
PLACES.update({"THUMB_LEFT": (3, 12), "THUMB_DOWN": (4, 10), "STICK_CLICK": (4, 12)})
HELP = {
    "Start here": """\
1. Pick a tab: M1, M2 or M3.
2. Click a key on the picture and type what it should do in the box below.
3. Click Save and start. Changes only apply after this.

Closing this window hides it. The G13 keeps working, and the icon near the clock
(it may be behind the ^ arrow) brings the window back.
Right-click the icon for Settings, Pause and Quit.

Ctrl+` quits from any window.
Start with Windows runs the app when you log in.""",

    "Keys": """\
Click a key, then type in the box under the picture.
Double-click a key (or use Press keys) to press a shortcut instead.
Right-click a key to name it. A key with nothing in it does nothing.
Use my photo... shows your own picture: click each key when asked.

Single key or shortcut (held while you hold the G key):
    a     space     ctrl+c     ctrl+shift+s

Key names:
    letters and numbers, f1 to f24, esc, tab, enter, space, backspace,
    delete, home, end, pageup, pagedown, up, down, left, right
    ctrl, shift, alt, win, rctrl, rshift, ralt
    minus, equals, comma, period, slash, backslash, semicolon,
    apostrophe, backtick, hash, leftbracket, rightbracket
    num0 to num9, numadd, numsubtract, nummultiply, numdivide,
    numdecimal, numenter""",

    "Actions": """\
open:notepad              opens a program
open:https://youtube.com  opens a website
type:Good game!           types text
playpause, nexttrack, prevtrack
volumeup, volumedown, mute
click, rightclick, middleclick, scrollup, scrolldown
togglemouse               switches the stick between mouse and keys
cheatsheet                shows or hides the cheat sheet
timer:90                  90 second countdown; press again to cancel

When a timer ends, the backlight blinks white and an alert sounds.""",

    "Macros": """\
Separate steps with commas:
    ctrl+a, ctrl+c
    ctrl+a, wait:500, ctrl+c      (waits are in milliseconds)
    repeat, click, wait:100       (repeats while you hold the key)
    toggle, space, wait:1000      (press to start, press again to stop)

Record on the G13:
1. Press MR.
2. Type the sequence.
3. Press a G key to save it there.
Press MR again to cancel.

MR records pauses: keeps the gaps between your key presses.
Delay variation: randomly shortens or lengthens delays by up to that much.
Switching profile stops running macros.

Do not record passwords: macros are saved as plain text.
Many online games ban macros, and using them can get your account suspended.""",

    "Profiles and sets": """\
M1 is the general profile. On M2 and M3 you can link a program, and the
G13 switches to that profile while the program is in front.
Press M1, M2 or M3 to switch by hand.

A set is a separate M1, M2 and M3, for example for one game.
    New...              copies the set you are viewing
    Use this set for    the program that loads it, such as isaac-ng.exe
The Default set is used when no other set matches.

Copy M1 layout here copies M1's keys and stick settings to M2 or M3.""",

    "Stick and sheet": """\
Stick
    The four Stick boxes set the keys for each direction.
    Tick Stick moves mouse to use it as a mouse, and set the speed.

Cheat sheet
    Put cheatsheet in a key's box, then press that key.
    Drag the list to move it, including to another monitor.
    Its position is remembered. Click X or press the key to close it.
    It may not show over a game in exclusive full screen.""",

    "Problems": """\
Back up... and Restore... cover only the set you are viewing.

"Already running": look for the icon near the clock.
"Can't reach the G13": check the cable and close Logitech software.
A game ignores the keys: if the game runs as administrator, run this app
as administrator too.

Some settings files sit beside the app: g13_config.json and the g13_sets
folder. Keep them when you move or rebuild it.""",
}

STICK = ["Stick up", "Stick left", "Stick down", "Stick right"]


def parse(text):
    """'ctrl+c' is a held key; 'ctrl+a, ctrl+c' is a macro."""
    if text.strip().lower().startswith("timer:") and not is_timer(text.strip()):
        raise ValueError("Timer needs a number of seconds, such as timer:90")
    if text.strip().lower().startswith(("type:", "open:", "timer:")):
        return text.lstrip()  # keep capitals, commas and spaces
    steps = [s.strip().lower() for s in text.split(",") if s.strip()]
    for step in steps:
        if is_wait(step):
            continue
        for name in step.split("+"):
            if name not in SCAN:
                raise ValueError(f"Unknown key: {name!r}")
    return steps[0] if len(steps) == 1 else steps


PHOTO = CONFIG.with_name("g13_photo.png")     # optional picture of your pad
LAYOUT = CONFIG.with_name("g13_layout.json")  # where each key is on that picture
WIDTH, HEIGHT = 720, 440
STICK_SPOTS = ["STICK_UP", "STICK_LEFT", "STICK_DOWN", "STICK_RIGHT"]
SPOTS = [key for row in ROWS for key in row] + STICK_SPOTS
# Top left corner of each key on the built-in drawing
DRAWN = {key: (40 + col * 42, 80 + row * 50) for key, (row, col) in PLACES.items()}
DRAWN.update(STICK_UP=(544, 340), STICK_LEFT=(460, 388),
             STICK_DOWN=(544, 388), STICK_RIGHT=(628, 388))


def short_name(key):
    return (key.replace("STICK_CLICK", "CLICK").replace("THUMB_", "THUMB ")
            .replace("STICK_", "STICK "))


class Binding(tk.StringVar if hasattr(tk, "StringVar") else object):
    """What one key does. Behaves like a text box, so it can be edited in one."""

    def delete(self, *args):
        self.set("")

    def insert(self, index, text):
        self.set(text)


def rounded(canvas, x1, y1, x2, y2, radius=10, **style):
    points = [x1 + radius, y1, x2 - radius, y1, x2, y1, x2, y1 + radius,
              x2, y2 - radius, x2, y2, x2 - radius, y2, x1 + radius, y2,
              x1, y2, x1, y2 - radius, x1, y1 + radius, x1, y1]
    return canvas.create_polygon(points, smooth=True, **style)


class Pad:
    """The picture of the G13 on one profile tab."""

    def __init__(self, app, page, mode):
        self.app, self.mode = app, mode
        self.vars = {key: Binding(app.root) for key in SPOTS}
        self.selected, self.placing, self.pending = "G1", None, False
        self.image = None

        self.canvas = tk.Canvas(page, width=WIDTH, height=HEIGHT, bg="#14161b",
                                highlightthickness=0, cursor="hand2")
        self.canvas.grid(row=0, column=0, columnspan=6)
        self.canvas.bind("<Button-1>", self.click)
        self.canvas.bind("<Double-Button-1>", self.double_click)
        self.canvas.bind("<Button-3>", self.right_click)

        editor = ttk.Frame(page)
        editor.grid(row=1, column=0, columnspan=6, sticky="ew", pady=4)
        self.label = ttk.Label(editor, width=13, font=("Segoe UI", 10, "bold"))
        self.label.pack(side="left")
        self.entry = ttk.Entry(editor, width=38)
        self.entry.pack(side="left", padx=4)
        self.entry.bind("<Double-Button-1>", lambda event: app.capture(event.widget))
        ttk.Button(editor, text="Press keys", command=self.record).pack(side="left")
        self.name_button = ttk.Button(
            editor, text="Name...", command=lambda: app.rename(mode, self.selected))
        self.name_button.pack(side="left", padx=4)
        ttk.Button(editor, text="Use drawing", command=app.use_drawing).pack(side="right")
        ttk.Button(editor, text="Use my photo...",
                   command=lambda: app.choose_photo(self)).pack(side="right", padx=4)

        for var in self.vars.values():
            var.trace_add("write", lambda *args: self.later())
        self.select("G1")

    def select(self, key):
        self.canvas.focus_set()  # cancels a shortcut capture in progress
        self.selected = key
        self.entry.config(textvariable=self.vars[key])
        self.label.config(text=short_name(key))
        self.name_button.config(state="disabled" if key in STICK_SPOTS else "normal")
        self.draw()

    def record(self):
        self.entry.focus_set()
        self.app.capture(self.entry)

    def later(self):
        """Redraw once, however many keys just changed."""
        if not self.pending:
            self.pending = True
            self.canvas.after_idle(self.draw)

    def boxes(self):
        """Each key's rectangle, on the photo if there is one."""
        if not self.app.photo:
            return {key: (x, y, x + 78, y + 44) for key, (x, y) in DRAWN.items()}
        picture, spots = self.app.photo
        left, top = (WIDTH - picture.width) // 2, (HEIGHT - picture.height) // 2
        points = {key: (left + fx * picture.width, top + fy * picture.height)
                  for key, (fx, fy) in spots.items()}
        # Size the labels to fit the gap between the closest keys
        gaps = [max(abs(a[0] - b[0]), abs(a[1] - b[1]) * 1.6)
                for i, a in enumerate(points.values())
                for b in list(points.values())[i + 1:]]
        width = max(34, min(70, min(gaps, default=70) - 3))
        height = max(24, width * 0.56)
        return {key: (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
                for key, (x, y) in points.items()}

    def draw(self):
        self.pending = False
        canvas = self.canvas
        canvas.delete("all")
        if self.placing is not None:
            self.draw_placing()
            return
        color = "#%02x%02x%02x" % tuple(self.app.colors.get(self.mode, (0, 80, 255)))
        if self.app.photo:
            self.draw_picture(self.app.photo[0])
        else:
            rounded(canvas, 24, 8, 696, 330, 40, fill="#1d2027", outline="#343a47", width=2)
            rounded(canvas, 446, 335, 714, 438, 24, fill="#1d2027",
                    outline="#343a47", width=2)
            rounded(canvas, 214, 18, 506, 70, 8, fill="#05070a", outline=color, width=3)
            name = "Default" if self.app.path == CONFIG else self.app.path.stem
            canvas.create_text(360, 44, text=f"{name[:22]}  |  {self.mode}", fill=color,
                               font=("Consolas", 14, "bold"))
        names = self.app.config[self.mode].get("names", {})
        for key, (x1, y1, x2, y2) in self.boxes().items():
            value = self.vars[key].get()
            text = names.get(key) or value
            room = max(3, int((x2 - x1) / 7))
            if len(text) > room:
                text = text[:room - 2] + ".."
            chosen = key == self.selected
            rounded(canvas, x1, y1, x2, y2, 9,
                    fill="#3a4150" if chosen else "#262a34" if value else "#1a1d24",
                    outline="#ffffff" if chosen else color, width=3 if chosen else 1)
            middle = (x1 + x2) / 2
            small = ("Segoe UI", 7 if x2 - x1 < 60 else 8)
            canvas.create_text(middle, y1 + (y2 - y1) * 0.28, text=short_name(key),
                               fill="#8b93a5", font=small)
            canvas.create_text(middle, y1 + (y2 - y1) * 0.68, text=text, fill="#f2f4f8",
                               font=("Segoe UI", small[1] + 1, "bold"))

    def draw_picture(self, picture):
        from PIL import ImageTk
        self.image = ImageTk.PhotoImage(picture, master=self.canvas)  # keep a reference
        self.canvas.create_image(WIDTH // 2, HEIGHT // 2, image=self.image)

    def key_at(self, event):
        for key, (x1, y1, x2, y2) in self.boxes().items():
            if x1 <= event.x <= x2 and y1 <= event.y <= y2:
                return key

    def click(self, event):
        if self.placing is not None:
            self.place(event)
            return
        key = self.key_at(event)
        if key:
            self.select(key)

    def double_click(self, event):
        if self.placing is None and self.key_at(event):
            self.canvas.after(50, self.record)

    def right_click(self, event):
        if self.placing is not None:  # undo the last point
            if self.placing:
                self.placing.pop()
            self.draw()
            return
        key = self.key_at(event)
        if key:
            self.select(key)
            if key not in STICK_SPOTS:
                self.app.rename(self.mode, key)

    # ---- marking the keys on a new photo
    def start_placing(self, picture):
        self.new_picture, self.placing = picture, []
        self.canvas.focus_set()
        self.canvas.bind("<Escape>", lambda event: self.stop_placing())
        self.draw()

    def stop_placing(self):
        self.placing = None
        self.draw()

    def draw_placing(self):
        picture = self.new_picture
        self.draw_picture(picture)
        left, top = (WIDTH - picture.width) // 2, (HEIGHT - picture.height) // 2
        for fx, fy in self.placing:
            x, y = left + fx * picture.width, top + fy * picture.height
            self.canvas.create_oval(x - 5, y - 5, x + 5, y + 5, fill="#00e0ff", outline="black")
        key = SPOTS[len(self.placing)]
        prompt = (f"Click the centre of {short_name(key)}  ({len(self.placing) + 1} of "
                  f"{len(SPOTS)})   Right-click: undo   Esc: cancel")
        self.canvas.create_rectangle(0, 0, WIDTH, 26, fill="#000000", outline="")
        self.canvas.create_text(WIDTH // 2, 13, text=prompt, fill="#ffffff",
                                font=("Segoe UI", 10, "bold"))

    def place(self, event):
        picture = self.new_picture
        fx = (event.x - (WIDTH - picture.width) // 2) / picture.width
        fy = (event.y - (HEIGHT - picture.height) // 2) / picture.height
        if not (0 <= fx <= 1 and 0 <= fy <= 1):
            return  # clicked outside the picture
        self.placing.append((fx, fy))
        if len(self.placing) < len(SPOTS):
            self.draw()
        else:
            spots = dict(zip(SPOTS, self.placing))
            self.placing = None
            self.app.keep_photo(picture, spots)


def load_photo():
    """(picture, key positions) saved earlier, or None to use the drawing."""
    try:
        from PIL import Image
        spots = json.loads(LAYOUT.read_text())
        if set(spots) != set(SPOTS):
            return None
        with Image.open(PHOTO) as picture:
            return picture.convert("RGB"), spots
    except (OSError, ValueError, ImportError):
        return None


class App:
    def __init__(self, root):
        self.root, self.config, self.process = root, load_config(), None
        self.paused = False
        self.path = CONFIG  # the set being edited
        root.title("G13 settings")
        top = ttk.Frame(root, padding=(8, 8, 8, 0))
        top.pack(fill="x")
        ttk.Label(top, text="Set:").pack(side="left")
        self.chooser = ttk.Combobox(top, state="readonly", width=20)
        self.chooser.pack(side="left", padx=4)
        self.chooser.bind("<<ComboboxSelected>>", lambda event: self.choose_set())
        ttk.Button(top, text="New...", command=self.new_set).pack(side="left")
        ttk.Button(top, text="Delete", command=self.delete_set).pack(side="left", padx=4)
        self.help_window = None
        ttk.Button(top, text="Help", command=self.show_help).pack(side="right")
        linked = ttk.Frame(root, padding=(8, 4, 8, 0))
        linked.pack(fill="x")
        ttk.Label(linked, text="Use this set for:").pack(side="left")
        self.set_program = ttk.Entry(linked, width=28)
        self.set_program.pack(side="left", padx=4)
        self.set_browse = ttk.Button(linked, text="Browse...",
                                     command=lambda: self.browse(self.set_program))
        self.set_browse.pack(side="left")
        self.show_set()
        self.photo, self.pads, self.colors = load_photo(), {}, {}
        tabs = ttk.Notebook(root)
        tabs.pack(padx=8, pady=8)
        self.fields, self.stick = {}, {}
        self.programs, self.swatches = {}, {}
        self.mouse, self.speed = {}, {}
        self.timing, self.variation = {}, {}
        for mode, profile in self.config.items():
            page = ttk.Frame(tabs, padding=8)
            tabs.add(page, text=mode)
            self.colors[mode] = profile["color"]
            pad = self.pads[mode] = Pad(self, page, mode)
            for keys in ROWS:
                for key in keys:
                    action = profile["keys"].get(key, "")
                    if isinstance(action, list):
                        action = ", ".join(action)
                    self.fields[mode, key] = pad.vars[key]
                    pad.vars[key].set(action)
            self.stick[mode] = [pad.vars[spot] for spot in STICK_SPOTS]
            for var, value in zip(self.stick[mode], profile["stick"]):
                var.set(value)
            self.colors[mode] = profile["color"]
            button = tk.Button(page, text="Backlight colour")
            button.config(command=lambda m=mode, b=button: self.pick(m, b))
            self.paint(button, profile["color"])
            self.swatches[mode] = button
            self.mouse[mode] = tk.BooleanVar(value=profile.get("stick_mouse", False))
            ttk.Checkbutton(page, text="Stick moves mouse", variable=self.mouse[mode]).grid(
                row=len(ROWS) + 1, column=2, columnspan=2)
            self.speed[mode] = tk.IntVar(value=profile.get("mouse_speed", 5))
            tk.Scale(page, from_=1, to=10, orient="horizontal", label="Mouse speed",
                     variable=self.speed[mode]).grid(row=len(ROWS) + 1, column=4, columnspan=2)
            button.grid(row=len(ROWS) + 1, column=0, columnspan=2, pady=8, sticky="w")
            self.timing[mode] = tk.BooleanVar(value=profile.get("record_timing", False))
            ttk.Checkbutton(page, text="MR records pauses", variable=self.timing[mode]).grid(
                row=len(ROWS) + 3, column=2, columnspan=2)
            self.variation[mode] = tk.IntVar(value=profile.get("delay_variation", 0))
            tk.Scale(page, from_=0, to=50, orient="horizontal", label="Vary delay %",
                     variable=self.variation[mode]).grid(
                row=len(ROWS) + 3, column=4, columnspan=2)
            if mode != "M1":
                ttk.Button(page, text="Copy M1 layout here",
                           command=lambda m=mode: self.copy_m1(m)).grid(
                    row=len(ROWS) + 3, column=0, columnspan=2, pady=6, sticky="w")
            if mode == "M1":
                ttk.Label(page, text="General profile: used when no linked "
                          "program is in front.").grid(
                    row=len(ROWS) + 2, column=0, columnspan=6, sticky="w")
                continue
            ttk.Label(page, text="Switch to this profile for:").grid(
                row=len(ROWS) + 2, column=0, columnspan=2, sticky="w")
            entry = ttk.Entry(page)
            entry.insert(0, profile.get("program", ""))
            entry.grid(row=len(ROWS) + 2, column=2, columnspan=3, sticky="ew")
            ttk.Button(page, text="Browse...", command=lambda e=entry: self.browse(e)).grid(
                row=len(ROWS) + 2, column=5)
            self.programs[mode] = entry

        bar = ttk.Frame(root, padding=8)
        bar.pack(fill="x")
        ttk.Button(bar, text="Save and start", command=self.start).pack(side="left")
        ttk.Button(bar, text="Stop", command=self.stop).pack(side="left", padx=6)
        self.status = ttk.Label(bar, text="Stopped")
        self.status.pack(side="left")
        ttk.Button(bar, text="Restore...", command=self.restore).pack(side="right")
        ttk.Button(bar, text="Back up...", command=self.backup).pack(side="right", padx=6)
        self.autostart = tk.BooleanVar(value=autostart_enabled())
        ttk.Checkbutton(bar, text="Start with Windows", variable=self.autostart,
                        command=lambda: set_autostart(self.autostart.get())).pack(
            side="right", padx=12)
        self.saved_at = self.path.stat().st_mtime
        self.start_tray()
        root.protocol("WM_DELETE_WINDOW", root.withdraw)  # hide to the tray

    def start_tray(self):
        import pystray
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (64, 64), (0, 80, 255))
        ImageDraw.Draw(image).rectangle((14, 14, 50, 50), fill="white")
        self.requests = queue.Queue()  # tray runs on its own thread
        menu = pystray.Menu(
            pystray.MenuItem("Settings", lambda: self.requests.put("show"), default=True),
            pystray.MenuItem("Pause", lambda: self.requests.put("pause"),
                             checked=lambda item: self.paused),
            pystray.MenuItem("Quit", lambda: self.requests.put("quit")))
        self.tray = pystray.Icon("g13", image, "G13 mapper", menu)
        self.tray.run_detached()
        self.poll()

    def watch_quit_key(self):
        modifiers, down = keyboard_state()
        if "backtick" in down and ("ctrl" in modifiers or "rctrl" in modifiers):
            self.requests.put("quit")
        else:
            self.root.after(50, self.watch_quit_key)

    def reload_if_changed(self):
        """Show macros recorded on the G13, so saving doesn't overwrite them."""
        try:
            changed = self.path.stat().st_mtime
            if changed == self.saved_at:
                return
            config = load_config(self.path)
        except (OSError, ValueError):
            return
        self.saved_at, self.config = changed, config
        self.show_set()
        for (mode, key), entry in self.fields.items():
            action = config[mode]["keys"].get(key, "")
            entry.delete(0, "end")
            entry.insert(0, ", ".join(action) if isinstance(action, list) else action)
        for mode, profile in config.items():
            for entry, value in zip(self.stick[mode], profile["stick"]):
                entry.delete(0, "end")
                entry.insert(0, value)
            self.colors[mode] = profile["color"]
            self.paint(self.swatches[mode], profile["color"])
            self.mouse[mode].set(profile.get("stick_mouse", False))
            self.speed[mode].set(profile.get("mouse_speed", 5))
            self.timing[mode].set(profile.get("record_timing", False))
            self.variation[mode].set(profile.get("delay_variation", 0))
            if mode in self.programs:
                self.programs[mode].delete(0, "end")
                self.programs[mode].insert(0, profile.get("program", ""))
        self.refresh_pads()

    def poll(self):
        self.reload_if_changed()
        while not self.requests.empty():
            request = self.requests.get()
            if request == "show":
                self.root.deiconify()
                self.root.lift()
            elif request == "pause":
                self.toggle_pause()
            else:
                self.close()
                return
        self.root.after(200, self.poll)

    def rename(self, mode, key):
        """Give a key a friendly name, shown here and on the cheat sheet."""
        names = self.config[mode].setdefault("names", {})
        name = simpledialog.askstring(
            "Key name", f"Name for {key} on {mode}:",
            initialvalue=names.get(key, ""), parent=self.root)
        if name is not None:  # None means cancelled
            names[key] = name.strip()
            self.refresh_pads()
            self.status.config(text="Named: click Save and start")

    def refresh_pads(self):
        for pad in getattr(self, "pads", {}).values():
            pad.later()

    def choose_photo(self, pad):
        path = filedialog.askopenfilename(
            filetypes=[("Pictures", "*.jpg *.jpeg *.png *.bmp")])
        if not path:
            return
        try:
            from PIL import Image, ImageOps
            with Image.open(path) as original:
                picture = ImageOps.exif_transpose(original).convert("RGB")
        except (OSError, ValueError) as error:
            messagebox.showerror("Couldn't open picture", str(error))
            return
        picture.thumbnail((WIDTH, HEIGHT))
        pad.start_placing(picture)

    def keep_photo(self, picture, spots):
        picture.save(PHOTO)
        LAYOUT.write_text(json.dumps(spots))
        self.photo = picture, spots
        self.refresh_pads()

    def use_drawing(self):
        self.photo = None
        LAYOUT.unlink(missing_ok=True)
        self.refresh_pads()

    def capture(self, entry):
        """Fill a box with the next shortcut pressed on the keyboard."""
        before = entry.get()
        target = str(entry.cget("textvariable"))
        entry.delete(0, "end")
        entry.insert(0, "press keys...")
        entry.bind("<Key>", lambda event: "break")  # stop normal typing
        seen = keyboard_state()[1]

        def finish(text):
            if target:
                entry.setvar(target, text)
            else:
                entry.delete(0, "end")
                entry.insert(0, text)
            entry.unbind("<Key>")

        def watch():
            modifiers, down = keyboard_state()
            if self.root.focus_get() is not entry:
                finish(before)  # clicked elsewhere: cancel
            elif down - seen:
                text = "+".join(modifiers + [sorted(down - seen)[0]])
                self.root.after(150, lambda: finish(text))
            else:
                seen.intersection_update(down)
                self.root.after(20, watch)

        self.root.after(20, watch)
        return "break"

    def paint(self, button, color):
        button.config(bg="#%02x%02x%02x" % tuple(color))

    def pick(self, mode, button):
        rgb = colorchooser.askcolor("#%02x%02x%02x" % tuple(self.colors[mode]))[0]
        if rgb:
            self.colors[mode] = [int(v) for v in rgb]
            self.paint(button, self.colors[mode])
            self.refresh_pads()

    def copy_m1(self, mode):
        """Copy keys and stick settings; colour and linked program stay."""
        if not messagebox.askyesno("Copy M1", f"Replace the keys on {mode} with M1's?"):
            return
        pairs = [(self.fields["M1", key], self.fields[mode, key])
                 for m, key in self.fields if m == "M1"]
        for source, target in pairs + list(zip(self.stick["M1"], self.stick[mode])):
            target.delete(0, "end")
            target.insert(0, source.get())
        self.config[mode]["names"] = dict(self.config["M1"].get("names", {}))
        self.mouse[mode].set(self.mouse["M1"].get())
        self.speed[mode].set(self.speed["M1"].get())
        self.refresh_pads()
        self.status.config(text="Copied: click Save and start")

    def toggle_pause(self):
        self.paused = not self.paused
        if self.paused:
            self.stop()
            self.status.config(text="Paused")
        else:
            self.launch()
        self.tray.update_menu()

    def browse(self, entry):
        path = filedialog.askopenfilename(filetypes=[("Programs", "*.exe")])
        if path:
            entry.delete(0, "end")
            entry.insert(0, Path(path).name)

    def save(self):
        try:
            for mode, profile in self.config.items():
                for (m, key), entry in self.fields.items():
                    if m == mode:
                        action = parse(entry.get())
                        if action:
                            profile["keys"][key] = action
                        else:
                            profile["keys"].pop(key, None)
                stick = [parse(e.get()) for e in self.stick[mode]]
                if not all(isinstance(s, str) for s in stick):
                    raise ValueError("Each stick direction needs one key.")
                profile["stick"], profile["color"] = stick, self.colors[mode]
                profile["stick_mouse"] = self.mouse[mode].get()
                profile["mouse_speed"] = self.speed[mode].get()
                profile["record_timing"] = self.timing[mode].get()
                profile["delay_variation"] = self.variation[mode].get()
                if mode in self.programs:
                    profile["program"] = self.programs[mode].get().strip()
                else:
                    profile.pop("program", None)
        except ValueError as error:
            messagebox.showerror("Not saved", f"{mode}: {error}")
            return False
        linked = self.set_program.get().strip()
        if self.path != CONFIG:
            self.config["M1"]["set_program"] = linked
        self.path.write_text(json.dumps(self.config, indent=2))
        self.saved_at = self.path.stat().st_mtime
        return True

    def show_help(self):
        if self.help_window and self.help_window.winfo_exists():
            self.help_window.deiconify()
            self.help_window.lift()
            return
        self.help_window = window = tk.Toplevel(self.root)
        window.title("G13 help")
        tabs = ttk.Notebook(window)
        tabs.pack(fill="both", expand=True, padx=8, pady=8)
        for title, text in HELP.items():
            page = ttk.Frame(tabs)
            tabs.add(page, text=title)
            box = tk.Text(page, width=80, height=22, wrap="word", padx=8, pady=8,
                          font=("Consolas", 10))
            bar = ttk.Scrollbar(page, command=box.yview)
            box.config(yscrollcommand=bar.set)
            bar.pack(side="right", fill="y")
            box.pack(side="left", fill="both", expand=True)
            box.insert("1.0", text)
            box.config(state="disabled")  # read-only

    def show_set(self):
        default = self.path == CONFIG
        self.chooser.config(values=["Default"] + sorted(p.stem for p in SETS.glob("*.json")))
        self.chooser.set("Default" if default else self.path.stem)
        self.set_program.config(state="normal")
        self.set_program.delete(0, "end")
        if not default:
            self.set_program.insert(0, self.config["M1"].get("set_program", ""))
        self.set_program.config(state="disabled" if default else "normal")
        self.set_browse.config(state="disabled" if default else "normal")

    def open_set(self, path):
        try:
            load_config(path)
        except (Exception, SystemExit) as error:
            messagebox.showerror("Couldn't open set", str(error))
            self.show_set()
            return
        self.path, self.saved_at = path, None
        self.reload_if_changed()

    def choose_set(self):
        name = self.chooser.get()
        if not self.save():  # keep edits to the set being left
            self.show_set()
            return
        self.open_set(CONFIG if name == "Default" else SETS / f"{name}.json")

    def new_set(self):
        name = simpledialog.askstring("New set", "Name, for example the game:",
                                      parent=self.root)
        if not name:
            return
        name = "".join(c for c in name if c.isalnum() or c in " -_").strip()
        path = SETS / f"{name}.json"
        if not name or name.lower() == "default" or path.exists():
            messagebox.showerror("New set", "Choose a different name.")
            return
        if not self.save():
            return
        SETS.mkdir(exist_ok=True)
        copy = json.loads(self.path.read_text())  # start from the current set
        copy["M1"].pop("set_program", None)
        path.write_text(json.dumps(copy, indent=2))
        self.open_set(path)

    def delete_set(self):
        if self.path == CONFIG:
            messagebox.showinfo("Delete set", "The Default set can't be deleted.")
        elif messagebox.askyesno("Delete set", f"Delete the set '{self.path.stem}'?"):
            self.path.unlink()
            self.open_set(CONFIG)

    def backup(self):
        if not self.save():  # include what's on screen
            return
        path = filedialog.asksaveasfilename(
            defaultextension=".json", initialfile="g13_backup.json",
            filetypes=[("G13 backup", "*.json")])
        if path:
            Path(path).write_text(self.path.read_text())
            self.status.config(text="Backed up")

    def restore(self):
        path = filedialog.askopenfilename(filetypes=[("G13 backup", "*.json")])
        if not path:
            return
        try:
            config = load_config(Path(path))
            if set(config) != {"M1", "M2", "M3"} or any(
                    len(p["stick"]) != 4 or len(p["color"]) != 3 or "keys" not in p
                    for p in config.values()):
                raise ValueError("This isn't a G13 backup.")
        except (Exception, SystemExit) as error:  # load_config exits on bad keys
            messagebox.showerror("Not restored", str(error))
            return
        running = self.process is not None
        self.stop()
        # Keep the setup being replaced, in case this was the wrong file
        CONFIG.with_name("g13_before_restore.json").write_text(self.path.read_text())
        self.path.write_text(json.dumps(config, indent=2))
        self.saved_at = None
        self.reload_if_changed()
        if running:
            self.start()
        else:
            self.status.config(text="Restored")

    def start(self):
        if self.save():
            self.stop()
            self.launch()
            self.tray.update_menu()

    def launch(self):
        self.paused = False
        self.process = subprocess.Popen(
            [sys.executable, "--mapper"] if FROZEN else [sys.executable, str(MAPPER)],
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))  # ignores Ctrl+C
        self.status.config(text="Starting...")
        self.root.after(1500, self.check)

    def check(self):
        if self.process:
            running = self.process.poll() is None
            self.status.config(text="Running" if running else "Failed: see terminal")

    def stop(self):
        if self.process:
            self.process.terminate()
            self.process.wait()
            self.process = None
            # A forced stop skips the mapper's cleanup, so lift modifiers here
            from g13_map import send
            for name in ("ctrl", "shift", "alt", "win", "rctrl", "rshift", "ralt"):
                send(name, False)
        self.status.config(text="Stopped")

    def close(self):
        self.stop()
        self.tray.stop()
        self.root.destroy()


def on_screen(x, y):
    """Is this spot on a connected monitor?"""
    left, top, width, height = map(ctypes.windll.user32.GetSystemMetrics, (76, 77, 78, 79))
    return left <= x < left + width - 50 and top <= y < top + height - 50


def show_sheet(mode, path=CONFIG):
    """A movable, always-on-top list of the profile's keys."""
    window = tk.Tk()
    window.overrideredirect(True)
    window.attributes("-topmost", True)
    frame = ttk.Frame(window, padding=12, relief="solid", borderwidth=1)
    frame.pack()
    shown, grab = [None], [0, 0]

    def start_drag(event):
        grab[:] = event.x_root - window.winfo_x(), event.y_root - window.winfo_y()

    def drag(event):
        window.geometry(f"+{event.x_root - grab[0]}+{event.y_root - grab[1]}")

    def remember(event):
        SHEET_PLACE.write_text(json.dumps([window.winfo_x(), window.winfo_y()]))

    def draw(mode, path):
        profile = load_config(path)[mode]
        for old in frame.winfo_children():
            old.destroy()
        name = "" if path == CONFIG else f"{path.stem} - "
        ttk.Label(frame, text=f"{name}Profile {mode}", font=("Segoe UI", 12, "bold")).grid(
            row=0, column=0, columnspan=3, sticky="w")
        close = ttk.Label(frame, text="X", cursor="hand2", padding=(8, 0))
        close.grid(row=0, column=3, sticky="e")
        close.bind("<Button-1>", lambda event: window.destroy())
        rows = []
        for key in PLACES:
            action = profile["keys"].get(key)
            if action:
                text = ", ".join(action) if isinstance(action, list) else action
                rows.append((key, profile.get("names", {}).get(key) or text[:30]))
        half = (len(rows) + 1) // 2
        for i, (key, text) in enumerate(rows):
            row, col = i % half + 1, i // half * 2
            ttk.Label(frame, text=key).grid(row=row, column=col, sticky="w", padx=(0, 8))
            ttk.Label(frame, text=text).grid(row=row, column=col + 1, sticky="w", padx=(0, 20))
        for widget in [frame, *frame.winfo_children()]:
            if widget is not close:
                widget.bind("<Button-1>", start_drag)
                widget.bind("<B1-Motion>", drag)
                widget.bind("<ButtonRelease-1>", remember)

    def refresh():
        """Redraw when the mapper changes profile, or the settings are saved."""
        try:
            state = json.loads(SHEET_STATE.read_text())
            now = state["mode"], Path(state["path"])
        except (OSError, ValueError, KeyError):
            now = mode, path
        try:
            stamp = (*now, now[1].stat().st_mtime)
            if stamp != shown[0]:
                draw(*now)
                shown[0] = stamp
        except (Exception, SystemExit):
            pass  # half-written file: try again shortly
        window.after(300, refresh)

    refresh()
    window.update_idletasks()
    try:
        x, y = json.loads(SHEET_PLACE.read_text())
        if not on_screen(x, y):
            raise ValueError("that monitor is gone")
    except (OSError, ValueError):
        x, y = window.winfo_screenwidth() - window.winfo_reqwidth() - 20, 20
    window.geometry(f"+{x}+{y}")
    window.mainloop()


def autostart_enabled():
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, "G13Mapper")
        return True
    except OSError:
        return False


def set_autostart(on):
    import winreg
    pythonw = Path(sys.executable).with_name("pythonw.exe")  # no terminal window
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                        winreg.KEY_SET_VALUE) as key:
        if on:
            command = (f'"{sys.executable}" --tray' if FROZEN else
                       f'"{pythonw}" "{Path(__file__).resolve()}" --tray')
            winreg.SetValueEx(key, "G13Mapper", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "G13Mapper")
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    if "--sheet" in sys.argv:
        at = sys.argv.index("--sheet")
        show_sheet(sys.argv[at + 1], Path(sys.argv[at + 2]))
        sys.exit()
    if "--mapper" in sys.argv:  # the packaged app runs itself as the mapper
        import g13_map
        g13_map.main()
        sys.exit()
    # Two copies would double every key press, so allow only one
    lock = ctypes.windll.kernel32.CreateMutexW(None, False, "G13MapperSettings")
    if ctypes.windll.kernel32.GetLastError() == 183:  # already exists
        sys.exit("Already running: look for the icon near the clock.")
    window = tk.Tk()
    try:
        app = App(window)
    except (Exception, SystemExit) as error:  # no terminal to print to at start-up
        messagebox.showerror("G13 settings couldn't start", str(error))
        sys.exit(1)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Ctrl+` quits instead of Ctrl+C
    app.watch_quit_key()
    if "--tray" in sys.argv:
        window.withdraw()
        app.start()
    window.mainloop()
