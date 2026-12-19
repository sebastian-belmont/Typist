#!/usr/bin/env python3
"""Typist: types out text as simulated keystrokes.

Useful where pasting is blocked. Built for Linux Mint (Cinnamon), works on most X11 desktops.
Needs: python3-gi, gir1.2-gtk-3.0, xdotool.
"""

import ctypes
import json
import ctypes.util
import os
import random
import re
import shutil
import subprocess
import threading
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

APP_NAME = "Typist"
APP_SLUG = "typist"
HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(os.path.expanduser("~/.config"), APP_SLUG, "settings.json")
CORNER_PX = 10  # mouse this close to any screen corner stops typing

CSS = b"""
.typer-text { font-family: monospace; font-size: 11pt; }
.status { opacity: 0.75; }
.big-count { font-size: 32pt; font-weight: bold; }
.time-left { font-size: 13pt; }
"""


def xdotool(*args):
    return subprocess.run(["xdotool", *args], capture_output=True, text=True)


class StopWatcher:
    """Talks to X directly (no extra installs) to spot the stop key or the
    mouse in a screen corner, whichever window has focus."""

    XK_ESCAPE = 0xFF1B

    def __init__(self):
        self.x = ctypes.cdll.LoadLibrary(ctypes.util.find_library("X11") or "libX11.so.6")
        self.x.XOpenDisplay.restype = ctypes.c_void_p
        self.x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x.XDefaultRootWindow.restype = ctypes.c_ulong
        self.x.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        self.x.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x.XQueryKeymap.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        self.x.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.x.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.x.XDefaultScreen.argtypes = [ctypes.c_void_p]
        self.x.XCloseDisplay.argtypes = [ctypes.c_void_p]
        u = ctypes.c_ulong
        i = ctypes.c_int
        self.x.XQueryPointer.argtypes = [
            ctypes.c_void_p, u, ctypes.POINTER(u), ctypes.POINTER(u),
            ctypes.POINTER(i), ctypes.POINTER(i), ctypes.POINTER(i),
            ctypes.POINTER(i), ctypes.POINTER(ctypes.c_uint),
        ]
        self.dpy = self.x.XOpenDisplay(None)
        if not self.dpy:
            raise RuntimeError("cannot open X display")
        self.root = self.x.XDefaultRootWindow(self.dpy)
        self.esc = self.x.XKeysymToKeycode(self.dpy, self.XK_ESCAPE)
        scr = self.x.XDefaultScreen(self.dpy)
        self.w = self.x.XDisplayWidth(self.dpy, scr)
        self.h = self.x.XDisplayHeight(self.dpy, scr)

    def esc_down(self):
        keys = ctypes.create_string_buffer(32)
        self.x.XQueryKeymap(self.dpy, keys)
        return bool(keys.raw[self.esc // 8] & (1 << (self.esc % 8)))

    def mouse_in_corner(self):
        r, c = ctypes.c_ulong(), ctypes.c_ulong()
        rx, ry, wx, wy = (ctypes.c_int() for _ in range(4))
        m = ctypes.c_uint()
        self.x.XQueryPointer(self.dpy, self.root, r, c, rx, ry, wx, wy, m)
        near_x = rx.value <= CORNER_PX or rx.value >= self.w - 1 - CORNER_PX
        near_y = ry.value <= CORNER_PX or ry.value >= self.h - 1 - CORNER_PX
        return near_x and near_y

    def close(self):
        self.x.XCloseDisplay(self.dpy)


NEIGHBOURS = {}
_ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]
for _r, _row in enumerate(_ROWS):
    for _c, _ch in enumerate(_row):
        near = []
        for dr in (-1, 0, 1):
            rr = _r + dr
            if 0 <= rr < len(_ROWS):
                for dc in (-1, 0, 1):
                    cc = _c + dc
                    if (dr or dc) and 0 <= cc < len(_ROWS[rr]):
                        near.append(_ROWS[rr][cc])
        NEIGHBOURS[_ch] = near


def load_settings():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(data):
    try:
        os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
        with open(CONFIG, "w") as f:
            json.dump(data, f, indent=2)
    except OSError:
        pass


def prepare_text(text, strip_indent, tabs_to_spaces):
    text = text.replace("\r\n", "\n")
    if tabs_to_spaces:
        text = text.replace("\t", "    ")
    if strip_indent:
        # Code editors auto-indent new lines, so typed indentation doubles up.
        text = "\n".join(line.lstrip(" \t") for line in text.split("\n"))
    return text


class Typer:
    """Runs on a background thread and reports back to the UI through callbacks."""

    TYPO_RATE = 0.025  # chance per letter, when typos are on

    def __init__(self, text, wpm, countdown, human, on_status, on_progress, on_done,
                 typos=False):
        self.text = text
        self.typos = typos
        self.position = 0  # characters of text typed so far
        self.set_wpm(wpm)
        self.countdown = countdown
        self.human = human
        self.on_status = on_status
        self.on_progress = on_progress
        self.on_done = on_done
        self.stop_event = threading.Event()
        self.finished = threading.Event()
        self.paused = threading.Event()
        self.paused_total = 0.0  # seconds spent paused, for the time-left estimate

    def set_wpm(self, wpm):
        self.base_delay = 60.0 / (max(wpm, 1) * 5)  # 5 chars per word

    def start(self):
        self.stop_reason = "Stopped."
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        try:
            watcher = StopWatcher()
        except Exception:
            return  # Stop button still works
        try:
            was_down = False
            while not self.stop_event.is_set() and not self.finished.is_set():
                down = watcher.esc_down()
                if down and not was_down:  # each press toggles pause
                    if self.paused.is_set():
                        self.paused.clear()
                    else:
                        self.paused.set()
                was_down = down
                if watcher.mouse_in_corner():
                    self.stop_reason = "Stopped (mouse in corner)."
                    self.stop_event.set()
                time.sleep(0.03)
        finally:
            watcher.close()

    def stop(self):
        self.stop_event.set()

    def _sleep(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if self.stop_event.is_set():
                return False
            if self.paused.is_set():
                return self._hold()
            time.sleep(min(0.03, max(0.0, end - time.monotonic())))
        return True

    def _hold(self):
        """Wait out a pause, then count back in. Returns False if stopped."""
        while self.paused.is_set():
            t0 = time.monotonic()
            self.on_status("Paused. You can change speed, human mode and typos. Esc to carry on.", -1)
            while self.paused.is_set():
                if self.stop_event.is_set():
                    return False
                time.sleep(0.03)
            for i in (3, 2, 1):
                self.on_status(f"Click back where it was typing. Carrying on in {i}...", i)
                end = time.monotonic() + 1
                while time.monotonic() < end and not self.paused.is_set():
                    if self.stop_event.is_set():
                        return False
                    time.sleep(0.03)
                if self.paused.is_set():
                    break  # paused again during the count, go round
            self.paused_total += time.monotonic() - t0
        self.on_status("Typing. Press Esc to pause.", 0)
        return True

    def _delay_for(self, ch):
        if not self.human:
            return self.base_delay
        d = self.base_delay * random.lognormvariate(0, 0.35)
        if ch in ".!?":
            d += random.uniform(0.3, 0.8)
        elif ch in ",;:":
            d += random.uniform(0.1, 0.3)
        elif ch == "\n":
            d += random.uniform(0.4, 1.2)
        elif ch == " " and random.random() < 0.03:
            d += random.uniform(0.8, 2.0)  # the odd thinking pause
        return d

    def _type_chunk(self, chunk):
        # xdotool handles shift and symbols. Newlines go as a real Return key
        # (some apps ignore a typed linefeed), and non-ASCII characters (é, £)
        # go as Unicode keysyms, which is more reliable than "type".
        for part in re.findall(r"\n|[^\x00-\x7f]|[^\n\x80-\U0010ffff]+", chunk):
            if part == "\n":
                xdotool("key", "--clearmodifiers", "Return")
            elif ord(part[0]) > 0x7F:
                xdotool("key", "--clearmodifiers", f"U{ord(part):04X}")
            else:
                xdotool("type", "--clearmodifiers", "--delay", "0", "--", part)

    def _maybe_typo(self, ch):
        """Hit a neighbouring key, notice, backspace. Returns False if stopped."""
        low = ch.lower()
        if not (self.typos and low in NEIGHBOURS and random.random() < self.TYPO_RATE):
            return True
        wrong = random.choice(NEIGHBOURS[low])
        self._type_chunk(wrong.upper() if ch.isupper() else wrong)
        if not self._sleep(random.uniform(0.2, 0.6)):
            return False
        xdotool("key", "--clearmodifiers", "BackSpace")
        return self._sleep(random.uniform(0.1, 0.25))

    def _run(self):
        try:
            self.on_done(self._type_all())
        except Exception as exc:  # never leave the window stuck in "typing"
            self.on_done(f"Stopped by an error: {exc}")
        finally:
            self.finished.set()

    def _type_all(self):
        for i in range(self.countdown, 0, -1):
            self.on_status(f"Click into the target window. Typing in {i}...", i)
            if not self._sleep(1):
                return self.stop_reason

        self.on_status("Typing. Press Esc to pause.", 0)
        total = len(self.text)
        done_chars = 0
        word = re.compile(r"\S+|\s")
        while done_chars < total:
            if self.stop_event.is_set() or (self.paused.is_set() and not self._hold()):
                return self.stop_reason
            # Settings can change while paused, so pick the chunk size each time:
            # human mode or slow speeds go a character at a time, fast mode a word.
            if self.human or self.base_delay >= 0.02:
                chunk = self.text[done_chars]
            else:
                chunk = word.match(self.text, done_chars).group()
            if len(chunk) == 1 and not self._maybe_typo(chunk):
                return self.stop_reason
            t0 = time.monotonic()
            self._type_chunk(chunk)
            done_chars += len(chunk)
            self.position = done_chars
            self.on_progress(done_chars, total)
            wait = self._delay_for(chunk[-1]) * len(chunk) - (time.monotonic() - t0)
            if not self._sleep(max(0.0, wait)):
                return self.stop_reason
        return f"Done. Typed {total} characters."


class Window(Gtk.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title=APP_NAME)
        self.set_default_size(760, 580)
        self.typer = None
        self.resume_text = None
        self.run_text = ""
        self.run_offset = 0
        self.run_started = 0.0
        icon = os.path.join(HERE, f"{APP_SLUG}.svg")
        if os.path.exists(icon):
            self.set_icon_from_file(icon)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Header bar
        header = Gtk.HeaderBar(show_close_button=True, title=APP_NAME)
        header.set_subtitle("Types your text for you")
        self.set_titlebar(header)

        paste_btn = Gtk.Button(label="Paste")
        paste_btn.set_tooltip_text("Replace the text with what is on the clipboard")
        paste_btn.connect("clicked", self.on_paste)
        header.pack_start(paste_btn)

        clear_btn = Gtk.Button(label="Clear")
        clear_btn.set_tooltip_text("Empty the text box")
        clear_btn.connect("clicked", lambda *_: self.buffer.set_text(""))
        header.pack_start(clear_btn)

        self.start_btn = Gtk.Button(label="Start typing")
        self.start_btn.set_tooltip_text("Start the countdown, then type the text from the beginning")
        self.start_btn.get_style_context().add_class("suggested-action")
        self.start_btn.connect("clicked", self.on_start)
        header.pack_end(self.start_btn)

        self.resume_btn = Gtk.Button(label="Resume")
        self.resume_btn.set_tooltip_text("Carry on from where the last run was stopped")
        self.resume_btn.connect("clicked", self.on_resume)
        self.resume_btn.set_no_show_all(True)
        header.pack_end(self.resume_btn)

        self.stop_btn = Gtk.Button(label="Stop")
        self.stop_btn.set_tooltip_text("End this run. Resume can still pick it up later. Esc only pauses")
        self.stop_btn.get_style_context().add_class("destructive-action")
        self.stop_btn.connect("clicked", self.on_stop)
        self.stop_btn.set_no_show_all(True)
        header.pack_end(self.stop_btn)

        # Body
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.add(outer)

        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE)
        outer.pack_start(self.stack, True, True, 0)

        scroller = Gtk.ScrolledWindow(hexpand=True, vexpand=True)
        self.view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD_CHAR, left_margin=14,
                                 right_margin=14, top_margin=12, bottom_margin=12)
        self.view.get_style_context().add_class("typer-text")
        self.buffer = self.view.get_buffer()
        self.buffer.connect("changed", self.update_count)
        scroller.add(self.view)
        self.stack.add_named(scroller, "edit")

        self.count_label = Gtk.Label()
        self.count_label.get_style_context().add_class("big-count")
        running_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12,
                              valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        running_box.pack_start(self.count_label, False, False, 0)
        self.time_left = Gtk.Label()
        self.time_left.get_style_context().add_class("time-left")
        running_box.pack_start(self.time_left, False, False, 0)
        hint = Gtk.Label(label="Esc pauses and carries on. Stop ends it.")
        hint.get_style_context().add_class("status")
        running_box.pack_start(hint, False, False, 0)
        self.stack.add_named(running_box, "running")

        outer.pack_start(Gtk.Separator(), False, False, 0)

        # Settings
        grid = Gtk.Grid(column_spacing=18, row_spacing=10, margin=14)
        outer.pack_start(grid, False, False, 0)

        self.wpm = Gtk.SpinButton.new_with_range(10, 1500, 10)
        self.wpm.set_value(80)
        self.wpm.connect("value-changed", self.update_count)
        self.countdown = Gtk.SpinButton.new_with_range(1, 30, 1)
        self.countdown.set_value(5)
        self.human = Gtk.Switch(active=True, halign=Gtk.Align.START)
        self.strip = Gtk.Switch(active=False, halign=Gtk.Align.START)
        self.tabs = Gtk.Switch(active=True, halign=Gtk.Align.START)
        self.minimise = Gtk.Switch(active=True, halign=Gtk.Align.START)
        self.typos = Gtk.Switch(active=False, halign=Gtk.Align.START)
        self.human.connect("notify::active", self.on_live_setting)
        self.typos.connect("notify::active", self.on_live_setting)
        self.wpm.connect("value-changed", self.on_live_setting)

        def row(text, widget, tip, col, line):
            lbl = Gtk.Label(label=text, xalign=0)
            for w in (lbl, widget):
                w.set_tooltip_text(tip)
            grid.attach(lbl, col, line, 1, 1)
            grid.attach(widget, col + 1, line, 1, 1)

        row("Speed (words per minute)", self.wpm,
            "How fast it types. 60 to 90 looks like a real person. Can be changed while paused.", 0, 0)
        row("Countdown (seconds)", self.countdown,
            "Time you get after pressing Start to click into the box you want it typed into.", 0, 1)
        row("Minimise while typing", self.minimise,
            "Hides this window once typing starts so it is out of the way.", 0, 2)
        row("Human mode", self.human,
            "Types with an uneven rhythm and pauses after full stops, commas and new lines, "
            "like a person would. Can be changed while paused.", 2, 0)
        row("Strip indentation", self.strip,
            "Removes spaces at the start of each line. Turn on for code editors that "
            "auto-indent, or the indents double up.", 2, 1)
        row("Typos", self.typos,
            "Human mode only. Now and then hits a nearby key by mistake, then backspaces "
            "and fixes it. The final text is still exact. Can be changed while paused.", 4, 0)
        row("Tabs to spaces", self.tabs,
            "Types tabs as four spaces. A real tab often jumps out of web text boxes.", 4, 1)

        # Status bar
        status_box = Gtk.Box(spacing=12, margin_start=14, margin_end=14, margin_bottom=12)
        outer.pack_start(status_box, False, False, 0)
        self.status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END)
        self.status.get_style_context().add_class("status")
        status_box.pack_start(self.status, True, True, 0)
        self.progress = Gtk.ProgressBar(valign=Gtk.Align.CENTER)
        self.progress.set_tooltip_text("How much has been typed so far")
        self.progress.set_size_request(200, -1)
        status_box.pack_end(self.progress, False, False, 0)

        self.apply_settings(load_settings())
        self.connect("delete-event", lambda *_: save_settings(self.current_settings()) and False)
        self.update_count()
        self.check_environment()

    # Settings
    def switches(self):
        return {"human": self.human, "typos": self.typos, "strip_indent": self.strip,
                "tabs_to_spaces": self.tabs, "minimise": self.minimise}

    def current_settings(self):
        data = {k: w.get_active() for k, w in self.switches().items()}
        data["wpm"] = int(self.wpm.get_value())
        data["countdown"] = int(self.countdown.get_value())
        return data

    def apply_settings(self, data):
        for k, w in self.switches().items():
            if isinstance(data.get(k), bool):
                w.set_active(data[k])
        for k, w in (("wpm", self.wpm), ("countdown", self.countdown)):
            if isinstance(data.get(k), int):
                w.set_value(data[k])
        self.typos.set_sensitive(self.human.get_active())

    # UI helpers
    def check_environment(self):
        if not shutil.which("xdotool"):
            self.set_status("xdotool is missing. Run: sudo apt install xdotool")
            self.start_btn.set_sensitive(False)
        elif os.environ.get("XDG_SESSION_TYPE") == "wayland":
            self.set_status("Wayland session detected. Log in with the X11 session for this to work.")

    def set_status(self, text):
        self.status.set_text(text)

    def update_count(self, *_):
        if self.resume_text is not None and _ and _[0] is self.buffer:
            self.set_resume(None)  # text edited, old position no longer valid
        n = self.buffer.get_char_count()
        wpm = self.wpm.get_value() if hasattr(self, "wpm") else 80
        secs = n / (wpm * 5 / 60)
        self.set_status(f"{n} characters, about {self.fmt_time(secs)} to type")

    @staticmethod
    def fmt_time(secs):
        secs = int(secs)
        return f"{secs // 60}m {secs % 60}s" if secs >= 60 else f"{secs}s"

    def set_running(self, running):
        self.start_btn.set_visible(not running)
        self.stop_btn.set_visible(running)
        self.stack.set_visible_child_name("running" if running else "edit")
        if running:
            self.resume_btn.set_visible(False)
        for w in (self.wpm, self.countdown, self.human, self.strip, self.tabs,
                  self.minimise, self.typos, self.view):
            w.set_sensitive(not running)
        if not running:
            self.typos.set_sensitive(self.human.get_active())

    LIVE = ("wpm", "human", "typos")  # settings that can change while paused

    def on_live_setting(self, *_):
        human = self.human.get_active()
        if self.typer:
            self.typer.set_wpm(int(self.wpm.get_value()))
            self.typer.human = human
            self.typer.typos = human and self.typos.get_active()
            self.typos.set_sensitive(self.typer.paused.is_set() and human)
        else:
            self.typos.set_sensitive(human)

    def set_paused_ui(self, paused):
        self.wpm.set_sensitive(paused)
        self.human.set_sensitive(paused)
        self.typos.set_sensitive(paused and self.human.get_active())

    def set_resume(self, text):
        self.resume_text = text
        self.resume_btn.set_visible(bool(text))

    # Handlers
    def on_paste(self, *_):
        clip = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        text = clip.wait_for_text()
        if text:
            self.buffer.set_text(text)

    def on_start(self, *_):
        start, end = self.buffer.get_bounds()
        raw = self.buffer.get_text(start, end, False)
        text = prepare_text(raw, self.strip.get_active(), self.tabs.get_active())
        if not text:
            self.set_status("Nothing to type.")
            return
        self.run(text, 0)

    def on_resume(self, *_):
        if self.resume_text:
            full, offset = self.resume_text
            self.run(full, offset)

    def run(self, full_text, offset):
        save_settings(self.current_settings())
        self.run_text = full_text
        self.run_offset = offset
        self.run_started = 0.0
        self.progress.set_fraction(offset / len(full_text))
        self.time_left.set_text("")
        self.set_running(True)

        def status(msg, count):
            GLib.idle_add(self._status_cb, msg, count)

        def progress(done, total):
            GLib.idle_add(self._progress_cb, done, total)

        def done(msg):
            GLib.idle_add(self._done_cb, msg)

        self.typer = Typer(
            full_text[offset:],
            int(self.wpm.get_value()),
            int(self.countdown.get_value()),
            self.human.get_active(),
            status, progress, done,
            typos=self.human.get_active() and self.typos.get_active(),
        )
        self.typer.start()

    def _progress_cb(self, done, total):
        full = len(self.run_text)
        self.progress.set_fraction((self.run_offset + done) / full)
        if not self.run_started:
            self.run_started = time.monotonic()
            return
        paused = self.typer.paused_total if self.typer else 0.0
        elapsed = time.monotonic() - self.run_started - paused
        if elapsed > 2:
            left = elapsed / done * (total - done)
            self.time_left.set_text(f"About {self.fmt_time(left)} left")

    def _status_cb(self, msg, count):
        self.set_status(msg)
        self.count_label.set_text({0: "Typing", -1: "Paused"}.get(count, str(count)))
        if self.typer:
            self.set_paused_ui(count == -1)
        if count == 0 and not self.time_left.get_text():
            self.time_left.set_text("Working out time left...")
        if count == 0 and self.minimise.get_active():
            self.iconify()

    def _done_cb(self, msg):
        typed = self.typer.position if self.typer else 0
        self.typer = None
        pos = self.run_offset + typed
        if msg.startswith("Stopped") and 0 < pos < len(self.run_text):
            self.set_resume((self.run_text, pos))
            msg += f" {pos} of {len(self.run_text)} typed. Resume carries on from there."
        else:
            self.set_resume(None)
        self.set_running(False)
        self.deiconify()
        self.present()
        self.set_status(msg)

    def on_stop(self, *_):
        if self.typer:
            self.typer.stop()


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id=f"io.github.sebastian_belmont.{APP_SLUG}")

    def do_activate(self):
        win = self.props.active_window or Window(self)
        win.show_all()
        win.present()


if __name__ == "__main__":
    GLib.set_prgname(APP_SLUG)  # lets the panel match the window to its icon
    App().run(None)
