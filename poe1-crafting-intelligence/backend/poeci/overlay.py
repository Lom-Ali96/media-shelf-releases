"""Small always-on-top window for crafting: lists the rolls you want, and after Ctrl+Alt+C on an
item in game it shows which of them the item has and what to do next. Every copied item is also
saved in the app, which analyses it (base, item level, mods, crafting routes); this window says
when it was saved and when the analysis is complete.

It starts with the app, shows itself while Path of Exile is open (or when you click 'Show in
overlay') and closes when the app is closed.

To know that the game is open it only looks for a window titled "Path of Exile". It only reads the clipboard after it changed (you copied something), ignores everything that is
not a Path of Exile item, and talks only to this app on your own PC.

With "Watch the screen" ticked (off by default) the app also reads the item text around the mouse
every 2 seconds while the game is the active window, with Windows' own text recognition. The
picture is deleted at once. Lines it is not sure about are shown with ✓ / ✗ so you can correct
them. It never sends keys or clicks to the game and never reads the game's memory.

Windows only."""
from __future__ import annotations

import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
import urllib.error
import winsound
import urllib.request

URL = f"http://127.0.0.1:{os.environ.get('POECI_PORT', '8765')}"
BG, FG, MUTED = "#14110d", "#e6dccb", "#9c8f7a"
GAME_TITLE = "Path of Exile"
COLOURS = {"done": "#7ccf7c", "bench": "#e8d45b", "go on": "#e8a33c", "hit": "#7ccf7c", "low tier": "#e8a33c", "missing": "#e06a5b", "maybe": "#9fb9ff"}
MARKS = {"wanted": "•", "hit": "✓", "low tier": "↓", "missing": "✗", "bench": "⚒", "maybe": "?"}


def is_item(text: str) -> bool:
    return text.startswith("Item Class:") and "Rarity:" in text


def call(path: str, body: dict | None = None, timeout: float = 5) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(URL + path, data, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


class Overlay:
    def __init__(self) -> None:
        self.root = root = tk.Tk()
        root.title("PoE crafting check")
        root.configure(bg=BG)
        root.attributes("-topmost", True, "-alpha", 0.93)
        root.geometry("+40+200")
        root.resizable(False, False)
        self.goal = self._label(FG, 9, "bold")
        self.verdict = self._label(FG, 14, "bold")
        self.mods = tk.Frame(root, bg=BG)
        self.mods.pack(fill="x")
        self.next = self._label(FG, 10)
        self.info = self._label(MUTED, 8)
        self.notice = self._label(COLOURS["hit"], 9)
        self.capture_id, self.capture_at = None, 0.0
        bar = tk.Frame(root, bg=BG)
        bar.pack(fill="x", padx=6, pady=(0, 6))
        self.watching, self.sound = tk.BooleanVar(value=False), tk.BooleanVar(value=True)
        for text, var in (("Watch the screen", self.watching), ("Sound", self.sound)):
            tk.Checkbutton(bar, text=text, variable=var, bg=BG, fg=MUTED, selectcolor=BG, activebackground=BG, activeforeground=FG,
                           font=("Segoe UI", 8)).pack(side="left")
        self.help = self._instructions()
        tk.Button(bar, text="Help", command=self.toggle_help, bg=BG, fg=MUTED, activebackground=BG, activeforeground=FG,
                  relief="flat", font=("Segoe UI", 8, "underline"), cursor="hand2").pack(side="right")
        self.reading, self.last_read, self.confirmed, self.hits = False, None, {}, set()
        self.seq = self._sequence()  # what was copied before the start is not read
        self.shown_goal, self.offline = None, 0
        self.requested = "--show" in sys.argv  # opened with the button: show it even without the game
        root.withdraw()
        self.watch()
        self.poll()
        self.look()

    INSTRUCTIONS = (  # what the user does; this window itself never presses keys or clicks in the game
        ("Ctrl+Alt+C", "Hover an item in the game and press these keys: the game copies the item, this window checks it."),
        ("Route Planner", "In the app, open Route Planner or Recipes and click 'Show in overlay' to choose the rolls to check."),
        ("✓ ↓ ✗", "Wanted roll is there · there but a lower tier · missing. ⚒ = add it at the crafting bench."),
        ("Watch the screen", "Optional: reads the item text around the mouse every 2 s while the game is active. Off by default."),
        ("Sound", "A short sound when a new wanted roll shows up, and when the app has finished analysing a copied item."),
        ("App", "Every copied item is also saved and analysed in the app (base, item level, mods, routes)."),
    )

    def _instructions(self) -> tk.Frame:
        box = tk.Frame(self.root, bg=BG, highlightthickness=1, highlightbackground="#4a3f30")
        tk.Label(box, text="Instructions", bg=BG, fg=FG, font=("Segoe UI", 9, "bold")).pack(pady=(4, 2))
        for key, text in self.INSTRUCTIONS:
            row = tk.Frame(box, bg=BG)
            row.pack(fill="x", padx=6, pady=1)
            tk.Label(row, text=key, bg="#3a3226", fg="#e8c07a", font=("Segoe UI", 8, "bold"), padx=4, width=14).pack(side="left", anchor="n")
            tk.Label(row, text=text, bg=BG, fg=FG, font=("Segoe UI", 8), wraplength=230, justify="left", anchor="w").pack(side="left", fill="x", padx=(6, 0))
        tk.Label(box, text="It never sends keys or clicks to the game and never reads its memory.", bg=BG, fg=MUTED,
                 font=("Segoe UI", 7), wraplength=330, justify="left").pack(padx=6, pady=(2, 5), anchor="w")
        return box

    def toggle_help(self) -> None:
        if self.help.winfo_ismapped():
            self.help.pack_forget()
        else:
            self.help.pack(fill="x", padx=6, pady=(0, 6))

    def _label(self, colour: str, size: int, style: str = "normal", parent=None) -> tk.Label:
        lb = tk.Label(parent or self.root, bg=BG, fg=colour, font=("Segoe UI", size, style), justify="left", anchor="w", wraplength=340)
        lb.pack(fill="x", padx=10, pady=2)
        return lb

    @staticmethod
    def _sequence() -> int:
        return ctypes.windll.user32.GetClipboardSequenceNumber()

    @staticmethod
    def _game_open() -> bool:
        return bool(ctypes.windll.user32.FindWindowW(None, GAME_TITLE))

    @staticmethod
    def _game_active() -> bool:
        game = ctypes.windll.user32.FindWindowW(None, GAME_TITLE)
        return bool(game) and ctypes.windll.user32.GetForegroundWindow() == game

    # ---- live screen reading: only looks, never acts in the game
    def look(self) -> None:
        if self.watching.get() and not self.reading and self.root.state() != "withdrawn" and self._game_active():
            self.reading = True
            threading.Thread(target=self._read_screen, daemon=True).start()
        self.root.after(2000, self.look)

    def _read_screen(self) -> None:
        try:
            r = call("/api/overlay/screen", {}, timeout=30)
        except (OSError, ValueError):
            r = None
        self.root.after(0, self.show_screen, r)

    def show_screen(self, r: dict | None) -> None:
        self.reading = False
        if r and r.get("captured"):
            self.saved(r["captured"])
        if not r or not r["seen"]:
            return  # nothing readable near the mouse: keep the last result
        key = [(m["state"], m["line"]) for m in r["mods"]]
        if key == self.last_read:
            return
        self.last_read = key
        self.goal.config(text=f"Goal: {r['name']}")
        self.screen_rows = r["mods"]
        self.info.config(text=f"Read from screen {time.strftime('%H:%M:%S')}" + (f" · {r['base']}" if r["base"] else ""))
        self.show_result()

    def show_result(self) -> None:
        """Screen result with the user's corrections; alert when a wanted mod newly appears or the item is done."""
        rows = [dict(m, state=("hit" if self.confirmed[m["line"]] else "missing") if m["state"] == "maybe" and m["line"] in self.confirmed else m["state"])
                for m in self.screen_rows]
        hits = {m["mod_type"] for m in rows if m["state"] == "hit"}
        open_ = [m for m in rows if m["state"] != "hit"]
        verdict = "done" if not open_ else "bench" if all(m["state"] == "bench" for m in open_) else "go on"
        titles = {"done": "DONE, STOP!", "bench": "BENCH IT", "go on": f"{len(hits)} of {len(rows)} mods"}
        self.verdict.config(text=titles[verdict], fg=COLOURS[verdict])
        self.next.config(text={"done": "All wanted mods are there. Stop: do not use more currency.",
                               "bench": "Only bench crafts are left: craft them at the bench."}.get(verdict, "Not finished: carry on with your route."))
        self.show_mods(rows)
        if hits - self.hits or (verdict == "done" and self.hits != hits):
            self.alert()
        self.hits = hits

    def confirm(self, line: str, yes: bool) -> None:
        self.confirmed[line] = yes
        self.show_result()

    def alert(self) -> None:
        if self.sound.get():
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        for i in range(6):  # flash the verdict
            self.root.after(i * 250, lambda on=i % 2 == 0: self.verdict.config(bg="#2f5a2f" if on else BG))

    def capture(self, text: str) -> None:
        try:
            self.saved(call("/api/captures", {"text": text, "source": "copy"}))
        except (OSError, ValueError):
            self.notice.config(text="Could not save the item: is PoE Crafting running?", fg=COLOURS["missing"])

    def saved(self, cap: dict) -> None:
        self.capture_id, self.capture_at = cap["id"], time.time()
        what = " · ".join(x for x in (cap["name"], cap["base"]) if x) or "item"
        self.notice.config(text=f"Saved: {what}. Analysis started in the app.", fg=COLOURS["maybe"])

    def follow_capture(self) -> None:
        """Say when the app window has finished analysing the saved item."""
        cap = call("/api/captures/latest")
        if cap["id"] != self.capture_id:
            self.capture_id = None
        elif cap["status"] == "done":
            self.notice.config(text=f"Analysis complete: {cap['note'] or 'see the app'}.", fg=COLOURS["hit"])
            self.capture_id = None
            self.alert()
        elif cap["status"] == "failed":
            self.notice.config(text=f"Analysis failed: {cap['note']}", fg=COLOURS["missing"])
            self.capture_id = None
        elif cap["status"] == "new" and time.time() - self.capture_at > 8:
            self.notice.config(text="Saved. Open the PoE Crafting window to analyse it.", fg=COLOURS["go on"])

    def watch(self) -> None:
        """Every 2 seconds: take over a new goal, show or hide, follow a saved item, quit when the app is gone."""
        try:
            if self.capture_id:
                self.follow_capture()
            goal = call("/api/overlay")
            self.offline = 0
            if goal != self.shown_goal:
                self.requested = self.requested or self.shown_goal is not None  # set while we run: the user clicked
                self.shown_goal = goal
                self.show_goal(goal)
        except urllib.error.HTTPError:  # the app runs, but the saved goal no longer fits the game data
            self.offline = 0
            self.verdict.config(text="Set your goal again in the app")
        except (OSError, ValueError):
            self.offline += 1
            if self.offline > 5:
                self.root.destroy()
                return
        visible = self.root.state() != "withdrawn"
        if (self.requested or self._game_open()) != visible:
            self.root.withdraw() if visible else self.root.deiconify()
        self.root.after(2000, self.watch)

    def show_goal(self, goal: dict) -> None:
        self.show_mods(goal["mods"])
        if goal["wants"]:
            self.goal.config(text=f"Goal: {goal['name']}")
            self.verdict.config(text="Rolls you want", fg=FG)
            self.next.config(text=goal["first_step"])
            self.info.config(text="Hover your item and press Ctrl+Alt+C to check it.")
        else:
            self.goal.config(text="PoE Crafting")
            self.verdict.config(text="No goal yet", fg=FG)
            self.next.config(text="In the app, open Route Planner or Recipes and click 'Show in overlay'.")

    def poll(self) -> None:
        seq = self._sequence()
        if self.root.state() == "withdrawn":
            self.seq = seq  # hidden: copied text is not read
        elif seq != self.seq:
            try:
                text = self.root.clipboard_get()
                self.seq = seq
                if is_item(text):
                    self.capture(text)
                    if self.shown_goal and self.shown_goal["wants"]:
                        self.check(text)
            except tk.TclError:  # no text, or another program holds the clipboard for a moment
                if seq == getattr(self, "failed", None):
                    self.seq = seq
                self.failed = seq
        self.root.after(250, self.poll)

    def check(self, text: str) -> None:
        self.show_mods([])
        self.info.config(text="")
        try:
            r = call("/api/overlay/check", {"text": text})
        except urllib.error.HTTPError as e:
            self.verdict.config(text="Cannot check this item", fg=COLOURS["missing"])
            self.next.config(text=json.load(e).get("detail", str(e)))
            return
        except (OSError, ValueError):
            self.verdict.config(text="App not reachable", fg=COLOURS["missing"])
            self.next.config(text="Start PoE Crafting first, then copy the item again.")
            return
        self.goal.config(text=f"Goal: {r['name']}")
        hits = sum(m["state"] == "hit" for m in r["mods"])
        titles = {"done": "DONE, STOP!", "bench": "BENCH IT", "go on": f"{hits} of {len(r['mods'])} mods"}
        self.verdict.config(text=titles[r["verdict"]], fg=COLOURS[r["verdict"]])
        self.show_mods(r["mods"])
        self.next.config(text=r["next"])
        self.info.config(text=f"{r['base']} · open: {r['open_prefixes']} prefix, {r['open_suffixes']} suffix" + (f"\n{r['warning']}" if r["warning"] else ""))

    def show_mods(self, mods: list[dict]) -> None:
        for w in self.mods.winfo_children():
            w.destroy()
        for m in mods:
            self._label(COLOURS.get(m["state"], FG), 10, parent=self.mods).config(
                text=f"{MARKS[m['state']]} {m['text'].replace(chr(10), ' / ')}" + (" (tier too low)" if m["state"] == "low tier" else ""))
            if m["state"] == "maybe":  # not sure what was read: the user decides
                row = tk.Frame(self.mods, bg=BG)
                row.pack(fill="x", padx=22)
                tk.Label(row, text=f"Read: {m['line']}  Is it there?", bg=BG, fg=MUTED, font=("Segoe UI", 8), wraplength=240, justify="left").pack(side="left")
                for text, yes in (("✓", True), ("✗", False)):
                    tk.Button(row, text=text, width=2, command=lambda ln=m["line"], y=yes: self.confirm(ln, y)).pack(side="left", padx=2)


if __name__ == "__main__":
    Overlay().root.mainloop()
