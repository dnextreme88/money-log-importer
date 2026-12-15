"""Money Log Importer: paste dated logs, preview them, then copy rows for each month's Excel sheet."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from urllib.error import HTTPError
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__, updater
from .output import HEADERS, build_months, copy_to_clipboard, day_rows
from .parser import (BUILTIN_NAMES, CAPITALIZE, CUSTOM, DEFAULT_KEYWORDS, FALLBACK_TAG, TAGS, TYPES, UPPER, NameBook,
                     NameDef, ParseResult, TagBook, TagDef, default_tag_defs, norm, parse, proper_name)

SETTINGS_FILE = Path.home() / ".money-log-importer.json"
DEFAULTS = {"draft": "", "include_notes": True, "resolve_ditto": True, "word_wrap": True,
            "decimals": False, "header": False, "geometry": "1400x840"}

RED, GREEN, MUTED = "#b3261e", "#1f7a3a", "#6b6a66"
WARN_BG, ERR_BG, DAY_BG = "#fff3cd", "#fde2df", "#eef3fb"

PLACEHOLDER = """10/24/26:
*did not receive change*
-15(fare camp 8 to town)
-15(fare town to camp 8 - abee)
-2309(pig out korean grill house dine-in - ")
-320(red green peppers takeout - XXX - card)
200(received from buyer //item was claimed on March 28// - abee)"""

FORMAT_HELP = """Start each day with its date, ending in a colon:

    10/24/26:

Then one line per money entry:

    <amount>(<description> //<non-money log for this row>// - <to whom / with> - <type>)

    -15(fare camp 8 to town)
    -2309(pig out korean grill house dine-in - abee)
    -320(red green peppers takeout - XXX - card)
    -30(fare camp 8 to village - ")
    +280(received //item was claimed on March 28// - abee)

Amount        - is money out.  + or no sign is money in.
Description   Required. Proper names are fixed (Manage → Proper
              Names), then only the first letter is capitalized.
To whom/with  Optional. XXX = empty. Written as a proper name:
              "sir jAmEs" → "Sir James".
              " copies the To whom / with of the last entry on the
              same date that has one. If there is none, it's a problem.
Type          Optional: card, cash or online (gcash / maya also mean
              online). Empty or XXX = Cash.

XXX means "leave this part empty" in any position, e.g. to give a
type without a person: -320(red peppers - XXX - card).

\\\\text\\\\ is kept as written: a dash inside it never splits
the line.
    -447(grabfood (paid via gcash \\\\-\\\\ 250th order))
    → description "Grabfood (paid via GCash - 250th order)"

The transaction tag is never written: it's worked out from the
description.
    "... dine-in ..."   → Food (Dine-in)
    "... takeout ..."   → Food (Take-out)
    "fare ..."          → Fare
    "... withdrawal"    → Withdraw
    These four words are also removed from the description:
    "bpi atm withdrawal" → "BPI ATM". Plus the other built-in
    rules, your own keywords and tag names (Manage → Transaction
    Tags). Anything else → Misc.

Non-money logs go in the NON-MONEY LOGS column. There are two kinds:

  //text//   Inside a money entry, right after the description.
             It belongs to that row: -15(fare //no change given//)
  *text*     On its own line, for the day:  *did not receive change*

A row's own //text// always wins. The day's *text* logs then fill the
other money rows in order (rows that already have a //text// are
skipped), and any left over get rows of their own with 0 in AMOUNT
and TYPE."""


def peso(n: float) -> str:
    return f"₱{abs(n):,.2f}"


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = self._load_settings()
        self.tagbook = self._make_tagbook()
        self.namebook = self._make_namebook()
        self.result = ParseResult([], [], [])
        self.months = []
        self._after = None

        root.title("Money Log Importer")
        root.geometry(self.settings["geometry"])
        root.minsize(1000, 600)
        self._fonts()
        self._style()
        self._build()

        self.text.insert("1.0", self.settings["draft"])
        self.text.edit_modified(False)
        self._refresh()
        root.protocol("WM_DELETE_WINDOW", self._close)

    # ---------- setup ----------
    def _fonts(self):
        fams = set(tkfont.families())
        mono = next((f for f in ("Cascadia Mono", "Consolas", "JetBrains Mono", "Menlo", "DejaVu Sans Mono") if f in fams), "Courier")
        ui = next((f for f in ("Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "DejaVu Sans") if f in fams), "TkDefaultFont")
        self.f_mono = (mono, 11)
        self.f_ui = (ui, 10)
        self.f_ui_b = (ui, 10, "bold")
        self.f_title = (ui, 14, "bold")
        self.f_big = (ui, 13, "bold")
        tkfont.nametofont("TkDefaultFont").configure(family=ui, size=10)

    def _style(self):
        st = ttk.Style()
        if sys.platform not in ("win32", "darwin"):
            st.theme_use("clam")
        st.configure("Treeview", rowheight=26, font=self.f_ui)
        st.configure("Treeview.Heading", font=self.f_ui_b)
        st.configure("Title.TLabel", font=self.f_title)
        st.configure("Muted.TLabel", foreground=MUTED)
        st.configure("Stat.TLabel", font=self.f_big)
        st.configure("Out.TLabel", font=self.f_big, foreground=RED)
        st.configure("In.TLabel", font=self.f_big, foreground=GREEN)
        st.configure("Accent.TButton", font=self.f_ui_b, padding=(14, 6))

    def _build_menu(self):
        bar = tk.Menu(self.root)
        help_menu = tk.Menu(bar, tearoff=False)
        help_menu.add_command(label="Transaction Tags", command=lambda: self._help_list("Transaction Tags", self.tagbook.names))
        help_menu.add_command(label="Transaction Types", command=lambda: self._help_list("Transaction Types", TYPES))
        help_menu.add_separator()
        help_menu.add_command(label="Log Format", command=self._help_format)
        help_menu.add_separator()
        help_menu.add_command(label="About", command=self._about)
        help_menu.add_command(label="Check for Updates…", command=self._check_updates)
        manage_menu = tk.Menu(bar, tearoff=False)
        manage_menu.add_command(label="Transaction Tags…", command=self._manage_tags)
        manage_menu.add_command(label="Proper Names…", command=self._manage_names)
        bar.add_cascade(label="Manage", menu=manage_menu)
        bar.add_cascade(label="Help", menu=help_menu)
        self.root.configure(menu=bar)

    def _help_window(self, title: str, body: str, mono: bool = False, width: int = 34):
        win = tk.Toplevel(self.root)
        win.title(title)
        win.transient(self.root)
        win.resizable(False, False)
        frame = ttk.Frame(win, padding=18)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=title, font=self.f_big).pack(anchor="w", pady=(0, 10))
        lines = body.count("\n") + 1
        t = tk.Text(frame, width=width, height=min(lines, 34), wrap="none", relief="flat",
                    font=self.f_mono if mono else (self.f_ui[0], 11), padx=10, pady=8,
                    highlightthickness=1, highlightbackground="#ddd8cc")
        t.insert("1.0", body)
        t.configure(state="disabled")  # read-only, but still selectable and copyable
        t.pack(fill="both", expand=True)
        ttk.Button(frame, text="Close", command=win.destroy).pack(anchor="e", pady=(12, 0))
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        y = self.root.winfo_rooty() + 80
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.focus_set()

    def _check_updates(self):
        def work():
            try:
                result = updater.latest_release()
            except Exception as e:  # noqa: BLE001 - any failure is shown to the user, never a crash
                result = e
            self.root.after(0, self._update_result, result)
        threading.Thread(target=work, daemon=True).start()

    def _update_result(self, result):
        title = "Check for Updates"
        if isinstance(result, HTTPError) and result.code == 404:
            return messagebox.showinfo(title, "No release has been published yet.", parent=self.root)
        if isinstance(result, Exception):
            return messagebox.showerror(title, "Couldn't reach GitHub. Check your internet connection and try "
                                               f"again.\n\n({result})", parent=self.root)
        tag, exe_url, page = result
        if not updater.is_newer(tag, __version__):
            return messagebox.showinfo(title, f"You're on the latest version ({__version__}).", parent=self.root)
        if not getattr(sys, "frozen", False) or not exe_url:
            if messagebox.askyesno(title, f"{tag} is available. Open the release page?", parent=self.root):
                webbrowser.open(page)
            return
        if not messagebox.askyesno(title, f"{tag} is available (you have {__version__}).\n\nDownload it now?",
                                   parent=self.root):
            return
        win, bar, head, note = self._download_window(tag)
        got = [0, 0]  # bytes done, total: written by the download thread, shown by tick() on the Tk thread

        def tick():
            if not win.winfo_exists():
                return
            done, total = got
            # shortcut: with no Content-Length the bar stays empty until done; GitHub always sends one.
            if total:
                bar["value"] = done * 100 / total
            win.after(100, tick)
        tick()

        def work():
            try:
                result = updater.install(exe_url, lambda d, t: got.__setitem__(slice(None), [d, t]))
            except Exception as e:  # noqa: BLE001 - install() already put the old .exe back
                result = e
            self.root.after(0, done, result)

        def done(result):
            if isinstance(result, Exception):
                win.destroy()
                return messagebox.showerror(title, "The update couldn't be installed, so nothing was changed."
                                                   f"\n\n({result})", parent=self.root)
            bar["value"] = 100
            head.config(text=f"{tag} has been downloaded.")
            note.config(text="Restart the app to finish updating.")

            def restart():
                win.destroy()
                # --updated shows "Updated to …" on start; the env var tells PyInstaller it's a fresh app, not our child.
                subprocess.Popen([str(result), "--updated"], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
                self._close()
            btn = ttk.Button(note.master, text="Restart Now", command=restart)
            btn.pack(anchor="e", pady=(18, 0))
            btn.focus_set()
            win.protocol("WM_DELETE_WINDOW", restart)  # the old .exe is already gone, so closing means restarting
        threading.Thread(target=work, daemon=True).start()

    def _download_window(self, tag: str):
        win = tk.Toplevel(self.root)
        win.title("Check for Updates")
        win.transient(self.root)
        win.resizable(False, False)
        win.protocol("WM_DELETE_WINDOW", lambda: None)  # can't cancel halfway; install() is all-or-nothing anyway
        f = ttk.Frame(win, padding=24)
        f.pack(fill="both", expand=True)
        head = ttk.Label(f, text=f"Downloading {tag}…")
        head.pack(anchor="w")
        note = ttk.Label(f, text="Please wait while the update downloads.", style="Muted.TLabel")
        note.pack(anchor="w", pady=(2, 12))
        bar = ttk.Progressbar(f, mode="determinate", maximum=100, length=320)
        bar.pack(fill="x")
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        win.geometry(f"+{max(x, 0)}+{self.root.winfo_rooty() + 120}")
        win.grab_set()  # keep the main window from being used mid-swap
        return win, bar, head, note

    def _help_list(self, title: str, items: list[str]):
        self._help_window(title, "\n".join(sorted(items, key=str.lower)))

    def _about(self):
        if getattr(self, "_about_win", None) and self._about_win.winfo_exists():
            self._about_win.lift()
            return
        win = self._about_win = tk.Toplevel(self.root)
        win.title("About Money Log Importer")
        win.transient(self.root)
        win.resizable(False, False)
        f = ttk.Frame(win, padding=24)
        f.pack(fill="both", expand=True)
        ttk.Label(f, text="Money Log Importer", font=self.f_title).pack(anchor="w")
        ttk.Label(f, text=f"Version {__version__}", style="Muted.TLabel").pack(anchor="w", pady=(2, 14))
        ttk.Label(f, wraplength=420, justify="left",
                  text="Turns quick, shorthand money logs into clean rows for your monthly Excel sheets. "
                       "Paste a backlog, check the preview, and copy each month straight into Excel. Tags, "
                       "proper names and capitalization are worked out for you, and every line is checked "
                       "before anything is copied.").pack(anchor="w")
        ttk.Separator(f).pack(fill="x", pady=14)
        details = [
            ("Tags", f"{len(self.tagbook.names)} ({sum(1 for d in self.tagbook.defs if d.name not in TAGS)} added)"),
            ("Proper names", str(len(self.namebook.defs))),
            ("Settings file", str(SETTINGS_FILE)),
            ("Python / Tk", f"{sys.version.split()[0]} / {tk.TkVersion}"),
        ]
        grid = ttk.Frame(f)
        grid.pack(anchor="w", fill="x")
        for r_, (k, v) in enumerate(details):
            ttk.Label(grid, text=k, style="Muted.TLabel").grid(row=r_, column=0, sticky="w", padx=(0, 14), pady=2)
            ttk.Label(grid, text=v, wraplength=320, justify="left").grid(row=r_, column=1, sticky="w", pady=2)
        ttk.Button(f, text="Close", command=win.destroy).pack(anchor="e", pady=(18, 0))
        win.bind("<Escape>", lambda e: win.destroy())
        win.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - win.winfo_width()) // 2
        win.geometry(f"+{max(x, 0)}+{self.root.winfo_rooty() + 90}")
        win.focus_set()

    def _help_format(self):
        self._help_window("Log Format", FORMAT_HELP, mono=True, width=70)

    # ---------- transaction tags ----------
    def _tag_defs(self) -> list[TagDef]:
        saved = self.settings.get("tags")
        if not isinstance(saved, list):
            return default_tag_defs()
        defs = [TagDef(str(d.get("name", "")), [str(k) for k in d.get("keywords", [])], bool(d.get("strip", False)))
                for d in saved if isinstance(d, dict)]
        if not self.settings.get("default_keywords_added"):
            # One-time upgrade: tags saved before the built-in keywords existed get them now.
            for d in defs:
                for k in DEFAULT_KEYWORDS.get(d.name, []):
                    d.strip = True
                    if k.lower() not in (x.lower() for x in d.keywords):
                        d.keywords.append(k)
            self.settings["tags"] = [{"name": d.name, "keywords": d.keywords, "strip": d.strip} for d in defs]
            self.settings["default_keywords_added"] = True
        return defs

    def _make_tagbook(self) -> TagBook:
        return TagBook(self._tag_defs())

    def _store_tags(self, defs: list[TagDef]):
        self.settings["tags"] = [{"name": d.name, "keywords": d.keywords, "strip": d.strip} for d in defs]
        self.settings["default_keywords_added"] = True
        self.tagbook = self._make_tagbook()
        self.namebook = self._make_namebook()
        self._save_settings()
        self._refresh()

    def _manage_tags(self):
        if getattr(self, "_tag_win", None) and self._tag_win.winfo_exists():
            self._tag_win.lift()
            return
        win = self._tag_win = tk.Toplevel(self.root)
        win.title("Manage Transaction Tags")
        win.transient(self.root)
        win.minsize(760, 440)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)
        ttk.Label(frame, text="Transaction Tags", font=self.f_big).grid(row=0, column=0, sticky="w", pady=(0, 8))

        tv = ttk.Treeview(frame, columns=("kw", "kind"), show="tree headings", selectmode="browse", height=14)
        tv.heading("#0", text="TAG")
        tv.column("#0", width=170, stretch=False)
        tv.heading("kw", text="YOUR KEYWORDS")
        tv.column("kw", width=300)
        tv.heading("kind", text="STATUS")
        tv.column("kind", width=80, stretch=False)
        tv.grid(row=1, column=0, sticky="nsew")
        sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
        sb.grid(row=1, column=1, sticky="ns")
        tv.configure(yscrollcommand=sb.set)

        form = ttk.Frame(frame, padding=(16, 0, 0, 0))
        form.grid(row=1, column=2, sticky="nsew")
        v_name, v_kw, v_strip = tk.StringVar(), tk.StringVar(), tk.BooleanVar()
        ttk.Label(form, text="Tag name").pack(anchor="w")
        e_name = ttk.Entry(form, textvariable=v_name, width=34)
        e_name.pack(anchor="w", fill="x", pady=(2, 10))
        ttk.Label(form, text="Keywords (comma-separated)").pack(anchor="w")
        ttk.Entry(form, textvariable=v_kw, width=34).pack(anchor="w", fill="x", pady=(2, 4))
        ttk.Checkbutton(form, text="Remove keywords from description", variable=v_strip).pack(anchor="w", pady=(0, 4))
        ttk.Label(form, style="Muted.TLabel", wraplength=260, justify="left",
                  text="Tags are worked out from each description. A description containing one of these "
                       "words gets this tag. Your keywords are checked before the built-in ones, and a tag's own "
                       "name counts too. Example: netflix, spotify. With \"Remove keywords\" on, the matched words "
                       "are taken out of the description (\"bpi atm withdrawal\" → \"BPI ATM\").").pack(anchor="w")
        msg = ttk.Label(form, foreground=RED, wraplength=260, justify="left")
        msg.pack(anchor="w", pady=(8, 0))
        btns = ttk.Frame(form)
        btns.pack(anchor="w", fill="x", pady=(10, 0))
        b_add = ttk.Button(btns, text="Add new tag")
        b_save = ttk.Button(btns, text="Save changes")
        b_del = ttk.Button(btns, text="Remove")
        for b in (b_add, b_save, b_del):
            b.pack(fill="x", pady=3)
        ttk.Separator(form).pack(fill="x", pady=12)
        b_reset = ttk.Button(form, text="Restore the original tags")
        b_reset.pack(fill="x")
        ttk.Button(frame, text="Close", command=win.destroy).grid(row=2, column=2, sticky="e", pady=(12, 0))

        def defs() -> list[TagDef]:
            return list(self.tagbook.defs)

        def keywords() -> list[str]:
            out = []
            for k in v_kw.get().split(","):
                k = " ".join(k.split())
                if k and k.lower() not in (x.lower() for x in out):
                    out.append(k)
            return out

        def fill(select: str | None = None):
            tv.delete(*tv.get_children())
            for d in sorted(defs(), key=lambda d: d.name.lower()):
                kind = "default" if norm(d.name) == norm(FALLBACK_TAG) else "built-in" if d.name in TAGS else "added"
                kw = ", ".join(d.keywords) + ("  (removed)" if d.strip and d.keywords else "")
                tv.insert("", "end", iid=d.name, text=d.name, values=(kw, kind))
            if select and tv.exists(select):
                tv.selection_set(select)
                tv.see(select)
            else:
                on_select()

        def selected() -> TagDef | None:
            sel = tv.selection()
            return next((d for d in defs() if d.name == sel[0]), None) if sel else None

        def on_select(_e=None):
            d = selected()
            msg.configure(text="")
            v_name.set(d.name if d else "")
            v_kw.set(", ".join(d.keywords) if d else "")
            v_strip.set(bool(d and d.strip))
            locked = bool(d) and (d.name in TAGS)
            e_name.state(["disabled"] if locked else ["!disabled"])
            b_save.state(["!disabled"] if d else ["disabled"])
            b_del.state(["!disabled"] if d and norm(d.name) != norm(FALLBACK_TAG) else ["disabled"])
            if locked:
                msg.configure(text="Built-in tags can't be renamed, but you can add keywords to them.",
                              foreground=MUTED)

        def valid_name(name: str, ignore: str | None = None) -> bool:
            if not name:
                msg.configure(text="Enter a tag name.", foreground=RED)
                return False
            if name.lower() == "xxx" or " - " in name:
                msg.configure(text="A tag name can't be XXX or contain “ - ”.", foreground=RED)
                return False
            if any(norm(d.name) == norm(name) and d.name != ignore for d in defs()):
                msg.configure(text=f"“{name}” already exists.", foreground=RED)
                return False
            return True

        def add():
            name = " ".join(v_name.get().split())
            if valid_name(name):
                self._store_tags(defs() + [TagDef(name, keywords(), v_strip.get())])
                fill(name)

        def save():
            d = selected()
            if not d:
                return
            name = d.name if d.name in TAGS else " ".join(v_name.get().split())
            if valid_name(name, ignore=d.name):
                self._store_tags([TagDef(name, keywords(), v_strip.get()) if x.name == d.name else x for x in defs()])
                fill(name)

        def remove():
            d = selected()
            if d and messagebox.askyesno("Remove tag", f"Remove the tag “{d.name}”?\n\nLines that use it will be "
                                         f"flagged or get a different tag.", parent=win):
                self._store_tags([x for x in defs() if x.name != d.name])
                fill()

        def reset():
            if messagebox.askyesno("Restore tags", "Go back to the original 13 tags? Tags you added will be removed "
                                   "and all keywords go back to the defaults.", parent=win):
                self._store_tags(default_tag_defs())
                fill()

        tv.bind("<<TreeviewSelect>>", on_select)
        b_add.configure(command=add)
        b_save.configure(command=save)
        b_del.configure(command=remove)
        b_reset.configure(command=reset)
        fill()
        win.update_idletasks()
        win.geometry(f"+{self.root.winfo_rootx() + 80}+{self.root.winfo_rooty() + 60}")

    # ---------- proper names ----------
    MODE_LABELS = {CAPITALIZE: "Capitalize every word", UPPER: "Capitalize all", CUSTOM: "Custom"}

    def _name_defs(self) -> list[NameDef]:
        saved = self.settings.get("proper_names")
        if not isinstance(saved, list):
            return [NameDef(n) for n in BUILTIN_NAMES]
        return [NameDef(str(d.get("string", "")), str(d.get("mode", CAPITALIZE)), str(d.get("custom", "")))
                for d in saved if isinstance(d, dict)]

    def _make_namebook(self) -> NameBook:
        return NameBook(self._name_defs())

    def _store_names(self, defs: list[NameDef]):
        self.settings["proper_names"] = [{"string": d.string, "mode": d.mode, "custom": d.custom} for d in defs]
        self.namebook = self._make_namebook()
        self._save_settings()
        self._refresh()

    def _manage_names(self):
        if getattr(self, "_name_win", None) and self._name_win.winfo_exists():
            self._name_win.lift()
            return
        win = self._name_win = tk.Toplevel(self.root)
        win.title("Manage Proper Names")
        win.transient(self.root)
        win.minsize(880, 440)
        frame = ttk.Frame(win, padding=16)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)
        ttk.Label(frame, text="Proper Names", font=self.f_big).grid(row=0, column=0, sticky="w")
        ttk.Label(frame, style="Muted.TLabel", wraplength=560, justify="left",
                  text="Places and names that should always be written the same way. Wherever one appears in a "
                       "description, a non-money log or To whom / with (in any capitalization), it's replaced with "
                       "its final string.").grid(row=1, column=0, sticky="w", pady=(2, 10))

        tv = ttk.Treeview(frame, columns=("mode", "final", "status"), show="tree headings", selectmode="browse",
                          height=14)
        for col, text, w, st in (("#0", "STRING", 170, False), ("mode", "MATCH CRITERIA", 170, False),
                                 ("final", "FINAL STRING", 200, True), ("status", "STATUS", 80, False)):
            tv.heading(col, text=text)
            tv.column(col, width=w, stretch=st)
        tv.grid(row=2, column=0, sticky="nsew")
        sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
        sb.grid(row=2, column=1, sticky="ns")
        tv.configure(yscrollcommand=sb.set)

        form = ttk.Frame(frame, padding=(16, 0, 0, 0))
        form.grid(row=1, column=2, rowspan=2, sticky="nsew")
        v_str, v_mode, v_final = tk.StringVar(), tk.StringVar(value=self.MODE_LABELS[CAPITALIZE]), tk.StringVar()
        ttk.Label(form, text="String (what to look for)").pack(anchor="w")
        e_str = ttk.Entry(form, textvariable=v_str, width=34)
        e_str.pack(anchor="w", fill="x", pady=(2, 10))
        ttk.Label(form, text="Match criteria").pack(anchor="w")
        cb = ttk.Combobox(form, textvariable=v_mode, state="readonly", values=list(self.MODE_LABELS.values()))
        cb.pack(anchor="w", fill="x", pady=(2, 10))
        ttk.Label(form, text="Final string (shown in the preview and copied)").pack(anchor="w")
        e_final = ttk.Entry(form, textvariable=v_final, width=34)
        e_final.pack(anchor="w", fill="x", pady=(2, 4))
        msg = ttk.Label(form, wraplength=270, justify="left")
        msg.pack(anchor="w", pady=(6, 0))
        btns = ttk.Frame(form)
        btns.pack(anchor="w", fill="x", pady=(10, 0))
        b_add, b_save, b_del = (ttk.Button(btns, text=t) for t in ("Add new name", "Save changes", "Remove"))
        for b in (b_add, b_save, b_del):
            b.pack(fill="x", pady=3)
        ttk.Separator(form).pack(fill="x", pady=12)
        b_reset = ttk.Button(form, text="Restore the original names")
        b_reset.pack(fill="x")
        ttk.Button(frame, text="Close", command=win.destroy).grid(row=3, column=2, sticky="e", pady=(12, 0))

        def defs() -> list[NameDef]:
            return list(self.namebook.defs)

        def mode() -> str:
            return next((m for m, label in self.MODE_LABELS.items() if label == v_mode.get()), CAPITALIZE)

        def say(text: str = "", error: bool = False):
            msg.configure(text=text, foreground=RED if error else MUTED)

        def sync_final(*_):
            # Capitalize every word / all: the final string is worked out and can't be edited.
            if mode() != CUSTOM:
                v_final.set(NameDef(v_str.get(), mode()).final)
                e_final.state(["disabled"])
            else:
                e_final.state(["!disabled"])
                if not v_final.get().strip():
                    v_final.set(proper_name(v_str.get()))

        def fill(select: str | None = None):
            tv.delete(*tv.get_children())
            builtin = [n.lower() for n in BUILTIN_NAMES]
            ordered = sorted(defs(), key=lambda d: (d.string.lower() not in builtin,
                                                    builtin.index(d.string.lower()) if d.string.lower() in builtin else 0,
                                                    d.string.lower()))
            for d in ordered:
                status = "built-in" if d.string.lower() in builtin else "added"
                tv.insert("", "end", iid=d.string, text=d.string,
                          values=(self.MODE_LABELS[d.mode], d.final, status))
            if select and tv.exists(select):
                tv.selection_set(select)
                tv.see(select)
            else:
                on_select()

        def selected() -> NameDef | None:
            sel = tv.selection()
            return next((d for d in defs() if d.string == sel[0]), None) if sel else None

        def on_select(_e=None):
            d = selected()
            say()
            v_str.set(d.string if d else "")
            v_mode.set(self.MODE_LABELS[d.mode] if d else self.MODE_LABELS[CAPITALIZE])
            v_final.set(d.final if d else "")
            builtin = bool(d) and d.string.lower() in [n.lower() for n in BUILTIN_NAMES]
            e_str.state(["disabled"] if builtin else ["!disabled"])
            b_save.state(["!disabled"] if d else ["disabled"])
            b_del.state(["!disabled"] if d else ["disabled"])
            if builtin:
                say("Built-in names can't be renamed, but you can change how they're written.")
            sync_final()

        def read_form(ignore: str | None = None) -> NameDef | None:
            string = " ".join(v_str.get().split())
            if not string:
                say("Enter the string to look for.", True)
                return None
            if string.lower() == "xxx" or any(c in string for c in '*"“”()'):
                say('A name can\'t be XXX or contain * " ( or ).', True)
                return None
            if any(d.string.lower() == string.lower() and d.string != ignore for d in defs()):
                say(f"“{string}” is already in the list.", True)
                return None
            custom = " ".join(v_final.get().split()) if mode() == CUSTOM else ""
            if mode() == CUSTOM and not custom:
                say("Enter the final string for a custom name.", True)
                return None
            return NameDef(string, mode(), custom)

        def add():
            d = read_form()
            if d:
                self._store_names(defs() + [d])
                fill(d.string)

        def save():
            cur = selected()
            if not cur:
                return
            if cur.string.lower() in [n.lower() for n in BUILTIN_NAMES]:
                v_str.set(cur.string)
            d = read_form(ignore=cur.string)
            if d:
                self._store_names([d if x.string == cur.string else x for x in defs()])
                fill(d.string)

        def remove():
            d = selected()
            if d and messagebox.askyesno("Remove name", f"Remove “{d.string}”? It will be left as typed from now on.",
                                         parent=win):
                self._store_names([x for x in defs() if x.string != d.string])
                fill()

        def reset():
            if messagebox.askyesno("Restore names", "Go back to the original names (Camp 8, Town)? Names you added "
                                   "will be removed.", parent=win):
                self._store_names([NameDef(n) for n in BUILTIN_NAMES])
                fill()

        v_str.trace_add("write", sync_final)
        cb.bind("<<ComboboxSelected>>", sync_final)
        tv.bind("<<TreeviewSelect>>", on_select)
        b_add.configure(command=add)
        b_save.configure(command=save)
        b_del.configure(command=remove)
        b_reset.configure(command=reset)
        fill()
        win.update_idletasks()
        win.geometry(f"+{self.root.winfo_rootx() + 60}+{self.root.winfo_rooty() + 50}")

    def _build(self):
        r = self.root
        self._build_menu()
        r.columnconfigure(0, weight=1)
        r.rowconfigure(1, weight=1)

        # Top bar
        top = ttk.Frame(r, padding=(14, 10))
        top.grid(row=0, column=0, sticky="ew")
        ttk.Label(top, text="Money Log Importer", style="Title.TLabel").pack(side="left")
        self.stats = ttk.Frame(top)
        self.stats.pack(side="left", padx=30)
        self.v_header = tk.BooleanVar(value=self.settings["header"])
        self.v_notes = tk.BooleanVar(value=self.settings["include_notes"])
        self.v_ditto = tk.BooleanVar(value=self.settings["resolve_ditto"])
        self.v_wrap = tk.BooleanVar(value=self.settings["word_wrap"])
        self.v_decimals = tk.BooleanVar(value=self.settings["decimals"])

        # Classic PanedWindow: each side has a minimum width, so the paste box can never be squashed to nothing.
        paned = tk.PanedWindow(r, orient="horizontal", sashwidth=8, sashrelief="flat", bd=0,
                               bg=ttk.Style().lookup("TFrame", "background") or "#f0f0f0")
        paned.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))

        # Left: input
        left = ttk.Frame(paned, padding=4)
        left.columnconfigure(1, weight=1)
        left.rowconfigure(1, weight=1)
        head = ttk.Frame(left)
        head.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 6))
        ttk.Label(head, text="1  Input", font=self.f_ui_b).pack(side="left")
        ttk.Button(head, text="Clear", command=self._clear).pack(side="right")
        ttk.Button(head, text="Open .txt…", command=self._open_txt).pack(side="right", padx=6)

        self.lines = tk.Canvas(left, width=44, highlightthickness=0, bg="#f1efe9")
        self.lines.grid(row=1, column=0, sticky="ns")
        self.text = tk.Text(left, wrap="word" if self.v_wrap.get() else "none", undo=True, font=self.f_mono, relief="flat", padx=10, pady=8,
                            highlightthickness=1, highlightbackground="#ddd8cc", highlightcolor="#1d4ed8")
        self.text.grid(row=1, column=1, sticky="nsew")
        ys = ttk.Scrollbar(left, orient="vertical", command=self._yview)
        ys.grid(row=1, column=2, sticky="ns")
        xs = ttk.Scrollbar(left, orient="horizontal", command=self.text.xview)
        xs.grid(row=2, column=1, sticky="ew")
        self.text.configure(yscrollcommand=lambda a, b: (ys.set(a, b), self._draw_lines()), xscrollcommand=xs.set)
        self.text.tag_configure("err", background=ERR_BG)
        self.text.tag_configure("warn", background=WARN_BG)
        self.text.tag_configure("hint", foreground="#a5a29a")
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<Configure>", lambda e: self._draw_lines())
        self.text.bind("<Control-Return>", lambda e: (self._copy(), "break")[1])

        fmt = tk.Frame(left, bg="#eef3fb", highlightthickness=1, highlightbackground="#cfd9ea")
        fmt.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        self.fmt_line = tk.Label(fmt, text="<amount>(<description> //<non-money log for this row>// - <to whom / with> - <type>)",
                                 bg="#eef3fb",
                                 fg="#1b1d21", font=(self.f_mono[0], 10, "bold"), anchor="w", justify="left")
        self.fmt_line.pack(fill="x", padx=10, pady=(7, 0))
        self.fmt_note = tk.Label(fmt, bg="#eef3fb", fg=MUTED, font=(self.f_ui[0], 9), anchor="w", justify="left",
                                 text="To whom: optional.  Type: card / cash / online (empty = Cash).  "
                                      "Tag: worked out from the description (dine-in, takeout, fare, withdraw, …; "
                                      "else Misc); those four words are removed from the description.\n"
                                      "//text// = non-money log for that row (optional).   *text* = non-money log for the "
                                      "day.\nXXX = leave blank.   \" = same To whom as earlier that day.   \\\\-\\\\ = a plain dash.   "
                                      "Date line: MM/DD/YY:")
        self.fmt_note.pack(fill="x", padx=10, pady=(2, 7))
        fmt.bind("<Configure>", lambda e: [w.configure(wraplength=max(e.width - 24, 200))
                                           for w in (self.fmt_line, self.fmt_note)])
        ttk.Label(left, text="Problems (click to jump to the line)", style="Muted.TLabel").grid(row=4, column=0, columnspan=3, sticky="w", pady=(8, 2))
        self.problems = tk.Text(left, height=7, relief="flat", font=self.f_ui, wrap="word", cursor="arrow",
                                padx=8, pady=6, highlightthickness=1, highlightbackground="#ddd8cc")
        self.problems.grid(row=5, column=0, columnspan=2, sticky="ew")
        pys = ttk.Scrollbar(left, orient="vertical", command=self.problems.yview)
        pys.grid(row=5, column=2, sticky="ns")
        self.problems.configure(yscrollcommand=pys.set)
        self.problems.tag_configure("err", background=ERR_BG, lmargin2=60, spacing1=2, spacing3=2)
        self.problems.tag_configure("warnp", background=WARN_BG, lmargin2=60, spacing1=2, spacing3=2)
        self.problems.tag_configure("ln", font=self.f_ui_b)
        self.problems.configure(state="disabled")
        paned.add(left, minsize=380, width=520, stretch="always")

        # Right: preview + copy
        right = ttk.Frame(paned, padding=4)
        right.columnconfigure(0, weight=1)
        right.rowconfigure(1, weight=1)
        rhead = ttk.Frame(right)
        rhead.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(rhead, text="2  Sheet Preview", font=self.f_ui_b).pack(side="left")
        ttk.Checkbutton(rhead, text="Fill \" in To whom / with", variable=self.v_ditto, command=self._refresh).pack(side="right", padx=(10, 0))
        ttk.Checkbutton(rhead, text="Include non-money logs", variable=self.v_notes, command=self._refresh).pack(side="right", padx=(10, 0))
        ttk.Checkbutton(rhead, text="Word wrapping", variable=self.v_wrap, command=self._apply_wrap).pack(side="right", padx=(10, 0))
        ttk.Checkbutton(rhead, text="Show decimals (.00)", variable=self.v_decimals, command=self._refresh).pack(side="right", padx=(10, 0))

        cols = ("day", "amount", "type", "tag", "desc", "notes", "whom")
        self.tree = ttk.Treeview(right, columns=cols, show="tree headings", selectmode="browse")
        widths = {"day": 50, "amount": 90, "type": 160, "tag": 160, "desc": 280, "notes": 330, "whom": 150}
        self.tree.heading("#0", text="DATE")
        self.tree.column("#0", width=92, stretch=False)
        for c, h in zip(cols, HEADERS):
            self.tree.heading(c, text=h)
            self.tree.column(c, width=widths[c], minwidth=widths[c], anchor="e" if c == "amount" else "w",
                             stretch=c in ("desc", "notes"))
        self.tree.grid(row=1, column=0, sticky="nsew")
        tys = ttk.Scrollbar(right, orient="vertical", command=self.tree.yview)
        tys.grid(row=1, column=1, sticky="ns")
        txs = ttk.Scrollbar(right, orient="horizontal", command=self.tree.xview)
        txs.grid(row=2, column=0, sticky="ew")
        self.tree.configure(yscrollcommand=tys.set, xscrollcommand=txs.set)
        ttk.Label(right, text="The preview shows exactly what gets copied.   Red background = problem to fix.   "
                              "Red text = ₱1,000 or more spent.   "
                              "Click a row to find its line.",
                  style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(4, 0))
        self.tree.tag_configure("dayrow", background=DAY_BG, font=self.f_ui_b)
        self.tree.tag_configure("out", foreground="#1b1d21")
        self.tree.tag_configure("in", foreground=GREEN)
        self.tree.tag_configure("bigout", foreground=RED)
        self.tree.tag_configure("bad", background=ERR_BG)
        self.tree.tag_configure("noteonly", foreground=MUTED)
        self.tree.bind("<<TreeviewSelect>>", self._jump_tree)

        copy = ttk.LabelFrame(right, text="3  Copy Rows", padding=10)
        copy.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        copy.columnconfigure(4, weight=1)
        ttk.Label(copy, text="Month").grid(row=0, column=0, padx=(0, 6))
        self.v_month = tk.StringVar()
        self.month_cb = ttk.Combobox(copy, textvariable=self.v_month, state="readonly", width=26)
        self.month_cb.grid(row=0, column=1)
        self.month_cb.bind("<<ComboboxSelected>>", lambda e: self._update_copy_hint())
        ttk.Checkbutton(copy, text="Include header row", variable=self.v_header, command=self._update_copy_hint).grid(row=0, column=2, padx=12)
        self.copy_btn = ttk.Button(copy, text="Copy rows", style="Accent.TButton", command=self._copy)
        self.copy_btn.grid(row=0, column=3)
        self.copy_hint = ttk.Label(copy, style="Muted.TLabel", wraplength=640, justify="left")
        self.copy_hint.grid(row=1, column=0, columnspan=5, sticky="w", pady=(8, 0))
        paned.add(right, minsize=560, stretch="always")

        self.status = ttk.Label(r, padding=(14, 4), style="Muted.TLabel")
        self.status.grid(row=2, column=0, sticky="ew")

    # ---------- line numbers ----------
    def _yview(self, *args):
        self.text.yview(*args)
        self._draw_lines()

    def _apply_wrap(self):
        self.text.configure(wrap="word" if self.v_wrap.get() else "none")
        self._draw_lines()
        self._save_settings()

    def _draw_lines(self):
        c = self.lines
        c.delete("all")
        bad = {p.line for p in self.result.errors}
        meh = {p.line for p in self.result.warnings}
        i = self.text.index("@0,0")
        while True:
            info = self.text.dlineinfo(i)
            if info is None:
                break
            n = int(i.split(".")[0])
            color = RED if n in bad else "#b7791f" if n in meh else "#9a988f"
            c.create_text(38, info[1] + info[3] / 2, anchor="e", text=str(n), fill=color,
                          font=(self.f_mono[0], 9, "bold" if color != "#9a988f" else "normal"))
            nxt = self.text.index(f"{i}+1line")
            if nxt == i:
                break
            i = nxt

    # ---------- parsing / rendering ----------
    def _on_modified(self, _e=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            if self._after:
                self.root.after_cancel(self._after)
            self._after = self.root.after(200, self._refresh)

    def _source(self) -> str:
        return self.text.get("1.0", "end-1c")

    def _refresh(self):
        self._after = None
        src = self._source()
        self.result = parse(src, fill_ditto=self.v_ditto.get(), tags=self.tagbook, names=self.namebook)
        self.months = build_months(self.result.days, include_notes=self.v_notes.get(), decimals=self.v_decimals.get())
        self._render_input_marks()
        self._render_problems()
        self._render_stats()
        self._render_tree()
        self._render_months()
        self._draw_lines()
        self._save_settings()

    def _render_input_marks(self):
        for t in ("err", "warn"):
            self.text.tag_remove(t, "1.0", "end")
        for p in self.result.warnings:
            self.text.tag_add("warn", f"{p.line}.0", f"{p.line}.end")
        for p in self.result.errors:
            self.text.tag_add("err", f"{p.line}.0", f"{p.line}.end")

    def _render_problems(self):
        p_ = self.problems
        p_.configure(state="normal")
        p_.delete("1.0", "end")
        items = sorted([(p, "err") for p in self.result.errors] + [(p, "warnp") for p in self.result.warnings],
                       key=lambda x: x[0].line)
        for k, (p, kind) in enumerate(items):
            tag = f"jump{k}"
            p_.insert("end", f"Line {p.line}:  ", (kind, tag, "ln"))
            p_.insert("end", p.message + "\n", (kind, tag))
            p_.tag_bind(tag, "<Button-1>", lambda e, n=p.line: self._jump_to(n))
            p_.tag_bind(tag, "<Enter>", lambda e: p_.configure(cursor="hand2"))
            p_.tag_bind(tag, "<Leave>", lambda e: p_.configure(cursor="arrow"))
        if not items:
            p_.insert("end", "No problems found." if self.result.days else "Start with a date line, e.g. 10/24/26:")
        p_.configure(state="disabled")

    def _render_stats(self):
        for w in self.stats.winfo_children():
            w.destroy()
        es = self.result.entries
        if not self.result.days:
            return
        out = sum(e.amount for e in es if e.amount < 0)
        inc = sum(e.amount for e in es if e.amount > 0)
        cells = [(str(len(self.result.days)), "days", "Stat.TLabel"), (str(len(es)), "entries", "Stat.TLabel"),
                 (peso(out), "spent", "Out.TLabel"), (peso(inc), "received", "In.TLabel")]
        if self.result.errors:
            cells.append((str(len(self.result.errors)), "errors", "Out.TLabel"))
        for val, lab, style in cells:
            f = ttk.Frame(self.stats)
            f.pack(side="left", padx=12)
            ttk.Label(f, text=val, style=style).pack(anchor="e")
            ttk.Label(f, text=lab, style="Muted.TLabel").pack(anchor="e")

    def _render_tree(self):
        self.tree.delete(*self.tree.get_children())
        self._tree_lines: dict[str, int] = {}
        notes_on = self.v_notes.get()
        for d in self.result.days:
            parent = self.tree.insert("", "end", text=d.label, values=("",) * 7,
                                      open=True, tags=("dayrow",))
            for row, e, n in day_rows(d, notes_on, self.v_decimals.get()):
                tags = []
                if e:
                    tags.append("bigout" if e.amount <= -1000 else "out" if e.amount < 0 else "in")
                    if e.issues:
                        tags.append("bad")
                else:
                    tags.append("noteonly")
                vals = list(row)
                iid = self.tree.insert(parent, "end", text="", tags=tuple(tags), values=vals)
                self._tree_lines[iid] = e.line if e else n.line
            self._tree_lines[parent] = min([x.line for x in d.entries] + [n.line for n in d.notes] or [0]) - 1

    def _render_months(self):
        labels = [f"{m.label}  ({len(m.rows)} rows)" for m in self.months]
        current = self.v_month.get().split("  (")[0]
        self.month_cb["values"] = labels
        pick = next((l for l in labels if l.startswith(current + "  (")), labels[0] if labels else "")
        self.v_month.set(pick)
        self._update_copy_hint()

    def _selected_month(self):
        name = self.v_month.get().split("  (")[0]
        return next((m for m in self.months if m.label == name), None)

    def _update_copy_hint(self):
        m = self._selected_month()
        self._save_settings()
        if not m:
            self.copy_btn.state(["disabled"])
            self.copy_hint.configure(text="Nothing to copy yet.")
            return
        self.copy_btn.state(["!disabled"])
        n = len(m.rows) + (1 if self.v_header.get() else 0)
        extra = "" if len(self.months) == 1 else f"  {len(self.months)} months in this log: copy and paste each one into its own sheet."
        if self.result.errors:
            self.copy_btn.state(["disabled"])
            self.copy_hint.configure(text=f"Fix the {len(self.result.errors)} problem(s) in red first (see Problems), "
                                          f"then copy.")
            return
        self.copy_hint.configure(text=f"Copies {n} rows × 7 columns. In your “{m.label.split()[0]}” sheet, click the first empty "
                                      f"DAY cell and paste (Ctrl+V).{extra}")

    # ---------- actions ----------
    def _copy(self):
        m = self._selected_month()
        if not m:
            return
        if self.result.errors:
            return
        mode = copy_to_clipboard(self.root, m.rows, self.v_header.get())
        how = "with the non-money logs in bold" if mode == "rich" else "as tab-separated text"
        self.status.configure(text=f"Copied {len(m.rows)} rows for {m.label} {how}. Paste them into the {m.label.split()[0]} sheet.")

    def _jump_to(self, line: int):
        if line <= 0:
            return
        self.text.see(f"{line}.0")
        self.text.tag_remove("sel", "1.0", "end")
        self.text.tag_add("sel", f"{line}.0", f"{line}.end")
        self.text.mark_set("insert", f"{line}.0")
        self._draw_lines()

    def _jump_tree(self, _e=None):
        sel = self.tree.selection()
        if sel:
            self._jump_to(self._tree_lines.get(sel[0], 0) or 0)

    def _open_txt(self):
        path = filedialog.askopenfilename(filetypes=[("Text files", "*.txt *.md *.log"), ("All files", "*.*")])
        if not path:
            return
        try:
            content = Path(path).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            content = Path(path).read_text(encoding="cp1252", errors="replace")
        cur = self._source().rstrip()
        self.text.delete("1.0", "end")
        self.text.insert("1.0", (cur + "\n\n" + content) if cur else content)
        self._refresh()

    def _clear(self):
        if not self._source().strip() or not messagebox.askyesno(
                "Clear log", "Clear the whole log? Everything in the Input box will be removed.", parent=self.root):
            return
        self.text.delete("1.0", "end")
        self._refresh()
        self.text.focus_set()

    # ---------- settings ----------
    def _load_settings(self) -> dict:
        try:
            return {**DEFAULTS, **json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))}
        except Exception:
            return {**DEFAULTS, "draft": PLACEHOLDER}  # first run: show an example

    def _save_settings(self):
        if not hasattr(self, "text"):
            return
        self.settings.update(draft=self._source(), include_notes=self.v_notes.get(),
                             resolve_ditto=self.v_ditto.get(), header=self.v_header.get(), word_wrap=self.v_wrap.get(),
                             decimals=self.v_decimals.get())
        if self.root.winfo_viewable() and self.root.state() == "normal":
            self.settings["geometry"] = self.root.geometry().split("+")[0]
        try:
            SETTINGS_FILE.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass

    def _close(self):
        self._save_settings()
        self.root.destroy()


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    try:
        if sys.platform == "win32" and (base / "app.ico").exists():
            root.iconbitmap(default=str(base / "app.ico"))
    except tk.TclError:
        pass
    updater.cleanup_old()
    App(root)
    if "--updated" in sys.argv:
        root.after(300, lambda: messagebox.showinfo("Check for Updates", f"Updated to {__version__}.", parent=root))
    root.mainloop()


if __name__ == "__main__":
    main()
