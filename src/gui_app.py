"""Native tkinter GUI for the character generator: an alternative to the
Flask webapp, driving the same Lifepath engine.

Run from the repository root with:
    python src/gui_app.py

A --selftest mode drives the whole lifepath without the main loop, so the
program (including the frozen .exe) can be verified automatically:
    python src/gui_app.py --selftest
"""
import json
import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from decisions import DecisionError
from lifepath import Lifepath

import pdf_sheet
import tables


# ---------------------------------------------------------------------------
# Theme: the same palette as the web UI (assets/style.css)
# ---------------------------------------------------------------------------

THEME = {
    "bg": "#14171d",
    "surface": "#1e232c",
    "surface2": "#262c37",
    "border": "#3a4150",
    "text": "#e8e6e1",
    "muted": "#b0b6c2",
    "accent": "#d9a441",
    "accent_hover": "#f0bd5e",
    "accent_press": "#b98a35",
    "accent_text": "#1b1b1b",
    "disabled_bg": "#3a3f4a",
    "disabled_fg": "#8a8f9a",
    "danger": "#ffa396",
    "danger_bg": "#3b2126",
    "danger_border": "#7a3b41",
}


def apply_theme(root: tk.Tk):
    """Dark steel + amber theme, matching the web application."""
    t = THEME
    style = ttk.Style(root)
    style.theme_use("clam")  # the only built-in theme that honors colors

    root.configure(background=t["bg"])
    root.option_add("*Font", ("Segoe UI", 10))

    style.configure(".", background=t["bg"], foreground=t["text"],
                    bordercolor=t["border"], lightcolor=t["bg"],
                    darkcolor=t["bg"], troughcolor=t["surface"])
    style.configure("TFrame", background=t["bg"])
    style.configure("TLabel", background=t["bg"], foreground=t["text"])
    style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"),
                    foreground=t["accent"])
    style.configure("H2.TLabel", font=("Segoe UI", 11, "bold"),
                    foreground=t["accent"])
    style.configure("LP.TLabel", font=("Segoe UI", 11, "bold"),
                    foreground=t["accent"])
    style.configure("Muted.TLabel", foreground=t["muted"])

    style.configure("TButton", background=t["accent"],
                    foreground=t["accent_text"],
                    bordercolor=t["accent_press"],
                    lightcolor=t["accent"], darkcolor=t["accent"],
                    focusthickness=1, focuscolor=t["border"],
                    padding=(10, 5))
    style.map("TButton",
              background=[("disabled", t["disabled_bg"]),
                          ("pressed", t["accent_press"]),
                          ("active", t["accent_hover"])],
              foreground=[("disabled", t["disabled_fg"])],
              lightcolor=[("disabled", t["border"])],
              darkcolor=[("disabled", t["border"])])

    # inset panels: result boxes, choice boxes, the sidebar
    style.configure("Panel.TFrame", background=t["surface"],
                    relief="groove", borderwidth=1)
    style.configure("Panel.TLabel", background=t["surface"],
                    foreground=t["text"])
    style.configure("Panel.H2.TLabel", background=t["surface"],
                    foreground=t["accent"], font=("Segoe UI", 11, "bold"))
    style.configure("Panel.Muted.TLabel", background=t["surface"],
                    foreground=t["muted"])
    style.configure("Panel.Accent.TLabel", background=t["surface"],
                    foreground=t["accent"])
    style.configure("Error.TLabel", background=t["danger_bg"],
                    foreground=t["danger"], borderwidth=1,
                    relief="solid", padding=(10, 6))

    style.configure("TSpinbox", fieldbackground=t["surface2"],
                    background=t["surface2"], foreground=t["text"],
                    arrowcolor=t["text"], bordercolor=t["border"],
                    lightcolor=t["surface2"], darkcolor=t["surface2"],
                    insertcolor=t["text"])
    style.map("TSpinbox", fieldbackground=[("readonly", t["surface2"])])
    style.configure("TCombobox", fieldbackground=t["surface2"],
                    background=t["surface2"], foreground=t["text"],
                    arrowcolor=t["text"], bordercolor=t["border"],
                    lightcolor=t["surface2"], darkcolor=t["surface2"],
                    insertcolor=t["text"])
    style.map("TCombobox",
              fieldbackground=[("readonly", t["surface2"])],
              selectbackground=[("readonly", t["surface2"])],
              selectforeground=[("readonly", t["text"])])
    # the combobox dropdown is a plain tk Listbox, not a ttk widget
    root.option_add("*TCombobox*Listbox.background", t["surface2"])
    root.option_add("*TCombobox*Listbox.foreground", t["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", t["accent"])
    root.option_add("*TCombobox*Listbox.selectForeground", t["accent_text"])

    style.configure("TEntry", fieldbackground=t["surface2"],
                    foreground=t["text"], bordercolor=t["border"],
                    insertcolor=t["text"])
    style.configure("TScrollbar", background=t["surface"],
                    troughcolor=t["bg"], bordercolor=t["bg"],
                    arrowcolor=t["text"])


def theme_text_widget(w: tk.Text):
    """Colors for the plain tk.Text widgets (sidebar, life path log)."""
    t = THEME
    w.configure(background=t["surface"], foreground=t["text"],
                insertbackground=t["text"],
                selectbackground=t["border"], selectforeground=t["text"],
                highlightbackground=t["border"],
                highlightcolor=t["accent"])


def theme_listbox(w: tk.Listbox):
    """Colors for the plain tk.Listbox multi-select widgets."""
    t = THEME
    w.configure(background=t["surface2"], foreground=t["text"],
                selectbackground=t["accent"],
                selectforeground=t["accent_text"], relief="flat",
                highlightthickness=1, highlightbackground=t["border"],
                highlightcolor=t["accent"])


class LifepathGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Mutant Chronicles 3E - Character Generator")
        root.geometry("1100x720")
        root.minsize(900, 600)
        apply_theme(root)

        self.lp: Lifepath | None = None
        self.error: str | None = None
        self.choice_widgets: dict[str, tuple[str, object, dict]] = {}
        self.attr_spins: dict[str, ttk.Spinbox] = {}
        self.error_label: ttk.Label | None = None
        self.apply_btn: ttk.Button | None = None
        self.multi_limits: dict[str, dict] = {}

        self._build_frame()
        self.refresh()

    # ---------- static layout ------------------------------------------

    def _build_frame(self):
        header = ttk.Frame(self.root, padding=(10, 8))
        header.pack(fill="x")
        ttk.Label(header, text="Mutant Chronicles 3E - Character Creation",
                  style="Title.TLabel").pack(side="left")
        self.header_lp = ttk.Label(header, text="", style="LP.TLabel")
        self.header_lp.pack(side="left", padx=20)
        self.btn_undo = ttk.Button(header, text="Undo last decision",
                                   command=self.do_undo, state="disabled")
        self.btn_undo.pack(side="right", padx=4)
        ttk.Button(header, text="New character",
                   command=self.do_new).pack(side="right", padx=4)

        main = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        main.pack(fill="both", expand=True)

        # left sidebar: current character state
        side = ttk.Frame(main, padding=6, style="Panel.TFrame")
        side.pack(side="left", fill="y", padx=(0, 10))
        ttk.Label(side, text="Character", style="Panel.H2.TLabel").pack(anchor="w")
        self.sidebar = tk.Text(side, width=34, wrap="word", borderwidth=0,
                               highlightthickness=0, state="disabled")
        theme_text_widget(self.sidebar)
        self.sidebar.pack(fill="both", expand=True)
        self.sidebar.tag_configure("h", font=("Segoe UI", 10, "bold"),
                                   foreground=THEME["accent"])
        self.sidebar.tag_configure("sig", foreground=THEME["accent"])

        self.content = ttk.Frame(main)
        self.content.pack(side="left", fill="both", expand=True)

    # ---------- helpers -------------------------------------------------

    def set_error(self, message: str | None):
        self.error = message

    def _make_error_label(self, parent):
        """Persistent error banner: updated in place so a failed action never
        rebuilds (and resets) the rest of the form."""
        style = "Error.TLabel" if self.error else "TLabel"
        self.error_label = ttk.Label(parent, text=self.error or "",
                                     style=style, wraplength=600)
        self.error_label.pack(anchor="w",
                              pady=(0, 6) if self.error else 0)

    def _show_error(self, message: str):
        """Show an error without rebuilding the form."""
        self.error = message
        label = self.error_label
        if label is not None and label.winfo_exists():
            label.config(text=message, style="Error.TLabel")
        self._update_header()

    # ---------- rendering ------------------------------------------------

    def refresh(self):
        self._update_header()
        self._update_sidebar()
        for w in self.content.winfo_children():
            w.destroy()
        self.choice_widgets = {}
        self.attr_spins = {}
        self.multi_limits = {}
        self.apply_btn = None
        self.error_label = None
        if self.lp is None:
            self._render_start()
        elif self.lp.done and self.lp.current is None:
            self._render_sheet()
        elif self.lp.current.key == "d1":
            self._render_attributes()
        else:
            self._render_decision()

    def _update_header(self):
        if self.lp is None or self.lp.current is None:
            self.header_lp.config(text="")
        else:
            avail = self.lp.character.life_points - self.lp.current.pending_lp
            self.header_lp.config(text=f"Life points available: {avail}")
        can_undo = self.lp is not None and self.lp.history
        self.btn_undo.config(state="normal" if can_undo else "disabled")

    def _update_sidebar(self):
        self.sidebar.config(state="normal")
        self.sidebar.delete("1.0", "end")
        if self.lp is None:
            self.sidebar.insert("end", "No character yet.\n", "h")
            self.sidebar.config(state="disabled")
            return
        c = self.lp.character
        self.sidebar.insert("end", "Attributes\n", "h")
        for name, v in c.attributes.items():
            self.sidebar.insert("end", f"  {name}: {v}\n")
        self.sidebar.insert("end", "Skills\n", "h")
        trained = sorted(c.skills.values(),
                         key=lambda s: (s.expertise < 1, s.name))
        for s in trained:
            tag = "sig" if s.signature else None
            mark = " (Signature)" if s.signature else ""
            self.sidebar.insert("end", f"  {s.name}: E{s.expertise} "
                                       f"F{s.focus}{mark}\n", tag)
        if c.talents:
            self.sidebar.insert("end", "Talents\n", "h")
            for t in c.talents:
                self.sidebar.insert("end", f"  {t}\n")
        self.sidebar.config(state="disabled")

    # ---------- start screen ---------------------------------------------

    def _render_start(self):
        self._make_error_label(self.content)
        ttk.Label(self.content, text="Choose a generation method",
                  style="H2.TLabel").pack(anchor="w", pady=(0, 8))
        ttk.Label(self.content, wraplength=560, justify="left", text=(
            "Standard Generation follows the full Life Path from the "
            "Players' Guide with 5 Life points.\n\n"
            "The 12 Points System skips the Life Path: you start with 12 "
            "points to distribute and no background rolls.")).pack(
            anchor="w", pady=(0, 12))
        ttk.Button(self.content, text="Standard Generation (5 Life points)",
                   command=lambda: self.do_start(5, False)).pack(
            anchor="w", pady=2)
        ttk.Button(self.content, text="Points System (12 points)",
                   command=lambda: self.do_start(12, True)).pack(
            anchor="w", pady=2)
        b = ttk.Button(self.content, text="Free Character (not implemented yet)",
                       state="disabled")
        b.pack(anchor="w", pady=2)

    def do_start(self, life_points: int, point_buy: bool):
        self.lp = Lifepath(life_points=life_points, point_buy=point_buy)
        self.set_error(None)
        self.refresh()

    def do_new(self):
        self.lp = None
        self.set_error(None)
        self.refresh()

    # ---------- Decision 1: attributes -------------------------------------

    def _render_attributes(self):
        self._make_error_label(self.content)
        d = self.lp.current
        c = self.lp.character
        ttk.Label(self.content, text=d.title,
                  style="H2.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=d.prompt, wraplength=560,
                  justify="left").pack(anchor="w", pady=(0, 8))
        box = ttk.Frame(self.content)
        box.pack(anchor="w", pady=4)
        self.attr_spins = {}
        for i, (name, value) in enumerate(c.attributes.items()):
            row, col = divmod(i, 2)
            cell = ttk.Frame(box, padding=(0, 4, 24, 4))
            cell.grid(row=row, column=col, sticky="w")
            ttk.Label(cell, text=name).pack(anchor="w")
            sp = ttk.Spinbox(cell, from_=4, to=6, width=4,
                             command=self._attr_total_refresh)
            sp.set(value)
            sp.pack(anchor="w")
            sp.bind("<KeyRelease>", lambda e: self._attr_total_refresh())
            self.attr_spins[name] = sp
        self.attr_total = ttk.Label(self.content, text="")
        self.attr_total.pack(anchor="w", pady=(8, 4))
        self._attr_total_refresh()
        self.apply_btn = ttk.Button(self.content, text="Confirm attributes",
                                    command=self.do_apply)
        self.apply_btn.pack(anchor="w", pady=(8, 0))

    def _attr_values(self) -> dict[str, int]:
        out = {}
        for name, sp in self.attr_spins.items():
            try:
                out[name] = int(sp.get())
            except ValueError:
                out[name] = -1
        return out

    def _attr_total_refresh(self):
        if not self.attr_spins or self.lp is None:
            return
        values = self._attr_values()
        total = sum(values.values())
        lp_left = self.lp.initial_lp - (total - 40)
        self.attr_total.config(
            text=f"Attribute total: {total}   "
                 f"Life points left: {max(0, min(lp_left, self.lp.initial_lp))}"
                 f"   (one Life point per point above 40)")
        self._update_header()

    # ---------- generic decision screen -------------------------------------

    def _render_decision(self):
        lp = self.lp
        d = lp.current
        c = lp.character
        self._make_error_label(self.content)
        avail = c.life_points - d.pending_lp
        ttk.Label(self.content, text=d.title,
                  style="H2.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=d.prompt, wraplength=620,
                  justify="left").pack(anchor="w", pady=(0, 8))

        if d.result:
            box = ttk.Frame(self.content, padding=8, style="Panel.TFrame")
            box.pack(anchor="w", fill="x", pady=(0, 8))
            for k, v in d.result_lines():
                ttk.Label(box, text=f"{k.replace('_', ' ').capitalize()}: {v}",
                          style="Panel.TLabel",
                          wraplength=600, justify="left").pack(anchor="w")
            test = d.result.get("test")
            if test:
                verdict = "PASSED" if test["passed"] else "FAILED"
                ttk.Label(box, text=(f"Entry test {verdict}: {test['skill']} "
                                     f"TN {test['tn']} vs difficulty "
                                     f"{test['difficulty']}, rolled {test['dice']}"
                                     f" -> {test['successes']} successes"),
                          style="Panel.Accent.TLabel",
                          wraplength=600).pack(anchor="w")

        if d.result is None and d.can_roll():
            ttk.Button(self.content, text="Roll", width=24,
                       command=self.do_roll).pack(anchor="w", pady=(0, 6))

        if d.result is None:
            options = d.options(c)
            if options:
                ttk.Label(self.content, text="Or pay Life points to choose:",
                          style="Muted.TLabel",
                          wraplength=600).pack(anchor="w")
                for opt in options:
                    cost = f"  [{opt['lp']} LP]" if opt.get("lp") else ""
                    note = f" - {opt['note']}" if opt.get("note") else ""
                    too_expensive = opt.get("lp", 0) > avail
                    state = "disabled" if too_expensive else "normal"
                    text = f"{opt['label']}{cost}{note}"
                    if too_expensive:
                        text += "  (not enough Life points)"
                    ttk.Button(self.content, text=text, state=state,
                               command=lambda o=opt: self.do_option(o)
                               ).pack(anchor="w", pady=1)

        if d.result:
            for rl in d.rerolls(c):
                cost = f"  [{rl['lp']} LP]" if rl.get("lp") else ""
                too_expensive = rl.get("lp", 0) > avail
                state = "disabled" if too_expensive else "normal"
                text = f"{rl['label']}{cost}"
                if too_expensive:
                    text += "  (not enough Life points)"
                ttk.Button(self.content, text=text, state=state,
                           command=lambda r=rl: self.do_reroll(r)
                           ).pack(anchor="w", pady=1)
            for ex in d.extra_actions(c):
                ttk.Button(self.content, text=ex["label"],
                           command=lambda e=ex: self.do_extra(e)
                           ).pack(anchor="w", pady=1)

        specs = d.choices(c) if (d.result or d.key == "d8") else []
        if specs:
            self._render_choices(specs)
            if d.key == "d8":
                self._wire_d8()

        if d.key == "iconic" and d.result and d.result.get("stage") == "test":
            self.apply_btn = ttk.Button(self.content, text="Take the entry test",
                                        command=self.do_test)
            self.apply_btn.pack(anchor="w", pady=(10, 0))
        else:
            label = "Confirm" if d.key == "hub" else "Apply and continue"
            self.apply_btn = ttk.Button(self.content, text=label,
                                        command=self.do_apply)
            self.apply_btn.pack(anchor="w", pady=(10, 0))
        self._gate_apply()

    def _render_choices(self, specs: list[dict]):
        box = ttk.Frame(self.content, padding=8, style="Panel.TFrame")
        box.pack(anchor="w", fill="x", pady=(6, 0))
        self.choice_widgets = {}
        for spec in specs:
            kind, name = spec["kind"], spec["name"]
            row = ttk.Frame(box, style="Panel.TFrame")
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=spec["label"], style="Panel.TLabel",
                      wraplength=560).pack(anchor="w")
            if kind == "select":
                w = ttk.Combobox(row, values=spec["options"],
                                 state="readonly", width=40)
                w.pack(anchor="w")
                if spec["options"]:
                    w.set(spec["options"][0])
            elif kind == "number":
                w = ttk.Spinbox(row, from_=spec.get("min", 0),
                                to=spec.get("max", 99), width=6)
                w.set(spec.get("min", 0))
                w.pack(anchor="w")
            elif kind == "text":
                w = ttk.Entry(row, width=42)
                w.pack(anchor="w")
            elif kind == "multi":
                count = spec.get("count")
                hint = f" (choose {count})" if count else ""
                ttk.Label(row, text=f"Select from the list{hint}",
                          style="Panel.Muted.TLabel").pack(anchor="w")
                holder = ttk.Frame(row, style="Panel.TFrame")
                holder.pack(anchor="w", fill="x")
                w = tk.Listbox(holder, selectmode=tk.MULTIPLE,
                               height=min(6, len(spec["options"]) or 1),
                               exportselection=False)
                theme_listbox(w)
                counter = ttk.Label(row, text="", style="Panel.Muted.TLabel")
                counter.pack(anchor="w")
                self.choice_widgets[name] = (kind, w, spec)
                self.multi_limits[name] = {"count": count, "budget": None,
                                           "counter": counter}
                w.bind("<<ListboxSelect>>",
                       lambda e, n=name: self._on_multi_select(n))
                sb = ttk.Scrollbar(holder, orient="vertical", command=w.yview)
                w.config(yscrollcommand=sb.set)
                sb.pack(side="right", fill="y")
                w.pack(side="left", fill="x", expand=True)
                for o in spec["options"]:
                    w.insert("end", o)
                self._update_counter(name)
            else:
                continue
            self.choice_widgets[name] = (kind, w, spec)

    def collect_choices(self) -> dict:
        choices = {}
        for name, (kind, w, spec) in self.choice_widgets.items():
            if kind == "select":
                choices[name] = w.get()
            elif kind == "number":
                try:
                    choices[name] = int(w.get())
                except ValueError:
                    choices[name] = w.get()
            elif kind == "text":
                choices[name] = w.get()
            elif kind == "multi":
                options = spec["options"]
                choices[name] = [options[i] for i in w.curselection()]
        return choices

    # ---------- input constraints -----------------------------------------

    def _update_counter(self, name: str):
        info = self.multi_limits.get(name)
        if not info:
            return
        kind, w, spec = self.choice_widgets[name]
        n = len(w.curselection())
        if info["budget"] is not None:
            text = f"{n} selected, {max(0, info['budget']())} Life points left"
        elif info["count"] is not None:
            text = f"{n} of {info['count']} selected"
        else:
            text = f"{n} selected"
        info["counter"].config(text=text)

    def _on_multi_select(self, name: str):
        """Keep a multi selection within its limit (exact count or budget)."""
        info = self.multi_limits.get(name)
        if not info:
            return
        kind, w, spec = self.choice_widgets[name]
        limit = info["budget"]() if info["budget"] is not None else info["count"]
        selected = list(w.curselection())
        if limit is not None and len(selected) > limit:
            for i in selected[:len(selected) - limit]:
                w.selection_clear(i)
        self._update_counter(name)
        self._gate_apply()

    def _gate_apply(self):
        """Disable the apply button until exact-count picks are complete."""
        btn = self.apply_btn
        if btn is None or not btn.winfo_exists():
            return
        ok = True
        for name, info in self.multi_limits.items():
            if info["count"] is None:
                continue
            w = self.choice_widgets[name][1]
            if len(w.curselection()) != info["count"]:
                ok = False
        state = "normal" if ok else "disabled"
        if str(btn.cget("state")) != state:
            btn.config(state=state)

    def _sync_pair(self, a_name: str, b_name: str):
        """Remove a's choice from b's options (e.g. two different attributes)."""
        wa = self.choice_widgets.get(a_name)
        wb = self.choice_widgets.get(b_name)
        if not wa or not wb:
            return
        a, b = wa[1], wb[1]
        values = [v for v in wb[2]["options"] if v != a.get()]
        current = b.get()
        b.config(values=values)
        if current not in values and values:
            b.set(values[0])
        self._gate_apply()

    def _wire_d8(self):
        """Dynamic D8 constraints: distinct attributes/skills, LP budget."""
        d = self.lp.current
        c = self.lp.character
        lp_total = c.life_points - d.pending_lp

        for a_name, b_name in (("attr_two_a", "attr_two_b"),
                               ("skill_1", "skill_2")):
            if a_name in self.choice_widgets and b_name in self.choice_widgets:
                self._sync_pair(a_name, b_name)
                self.choice_widgets[a_name][1].bind(
                    "<<ComboboxSelected>>",
                    lambda e, a=a_name, b=b_name: self._sync_pair(a, b))
                self.choice_widgets[b_name][1].bind(
                    "<<ComboboxSelected>>",
                    lambda e, a=b_name, b=a_name: self._sync_pair(a, b))

        if all(n in self.choice_widgets for n in ("lp_cp", "lp_assets",
                                                  "lp_skills")):
            cp = self.choice_widgets["lp_cp"][1]
            assets = self.choice_widgets["lp_assets"][1]

            def budget() -> int:
                try:
                    return lp_total - int(cp.get()) - int(assets.get())
                except ValueError:
                    return lp_total

            def clamp(_event=None):
                try:
                    cp_v = int(cp.get())
                except ValueError:
                    return
                cp_max = int(cp.cget("to"))
                if cp_v > cp_max:
                    cp.set(cp_max)
                    cp_v = cp_max
                as_max = min(int(assets.cget("to")), max(0, lp_total - cp_v))
                as_min = int(assets.cget("from"))
                if as_max < as_min:
                    as_max = as_min
                assets.config(to=as_max)
                try:
                    if int(assets.get()) > as_max:
                        assets.set(as_max)
                except ValueError:
                    pass
                self._on_multi_select("lp_skills")

            self.multi_limits["lp_skills"]["budget"] = budget
            cp.config(command=clamp)
            cp.bind("<KeyRelease>", clamp)
            assets.config(command=clamp)
            assets.bind("<KeyRelease>", clamp)
            clamp()

    # ---------- actions (shared by widgets and the selftest) ----------------

    def do_roll(self):
        d = self.lp.current
        try:
            if d.result is not None:
                raise DecisionError("Already rolled; pick or apply instead.")
            d.roll(self.lp.character)
        except (DecisionError, ValueError) as e:
            self._show_error(str(e))
            return
        self.set_error(None)
        self.refresh()

    def do_option(self, opt: dict):
        d = self.lp.current
        c = self.lp.character
        try:
            if d.result is not None:
                raise DecisionError("Already resolved; you cannot spend Life "
                                    "points after seeing the roll.")
            if opt["lp"] + d.pending_lp > c.life_points:
                raise DecisionError("Not enough Life points.")
            prev_pending = d.pending_lp
            d.pending_lp += opt["lp"]
            try:
                if opt["action"] == "pick":
                    d.pick(c, opt["id"])
                else:
                    d.roll_target(c, opt["id"])
            except (DecisionError, ValueError):
                d.pending_lp = prev_pending
                raise
        except (DecisionError, ValueError) as e:
            self._show_error(str(e))
            return
        self.set_error(None)
        self.refresh()

    def do_reroll(self, rl: dict):
        d = self.lp.current
        c = self.lp.character
        try:
            if rl["lp"] + d.pending_lp > c.life_points:
                raise DecisionError("Not enough Life points.")
            prev_pending = d.pending_lp
            d.pending_lp += rl["lp"]
            try:
                d.reroll(c, rl["id"])
            except (DecisionError, ValueError):
                d.pending_lp = prev_pending
                raise
        except (DecisionError, ValueError) as e:
            self._show_error(str(e))
            return
        self.set_error(None)
        self.refresh()

    def do_extra(self, ex: dict):
        try:
            self.lp.current.run_extra(self.lp.character, ex["id"])
        except (DecisionError, ValueError) as e:
            self._show_error(str(e))
            return
        self.set_error(None)
        self.refresh()

    def do_test(self):
        lp = self.lp
        d = lp.current
        prev_pending = d.pending_lp
        try:
            test = d.run_test(lp.character, self.collect_choices())
        except (DecisionError, ValueError) as e:
            d.pending_lp = prev_pending
            self._show_error(str(e))
            return
        if not test["passed"]:
            lp.commit_iconic_fail()
        self.set_error(None)
        self.refresh()

    def do_apply(self):
        lp = self.lp
        d = lp.current
        try:
            if d.key == "d1":
                values = self._attr_values()
                lp.commit({"result": {"values": values}, "choices": {},
                           "lp_spent": 0})
            else:
                if d.result is None and d.key != "d8":
                    raise DecisionError("Roll or pick a result first.")
                lp.commit({"result": d.result,
                           "choices": self.collect_choices(),
                           "lp_spent": d.pending_lp})
        except (DecisionError, ValueError) as e:
            self._show_error(str(e))
            return
        self.set_error(None)
        self.refresh()

    def do_undo(self):
        if self.lp is None or not self.lp.history:
            return
        self.lp.undo()
        self.set_error(None)
        self.refresh()

    # ---------- finished character screen -------------------------------------

    def _render_sheet(self):
        self._make_error_label(self.content)
        c = self.lp.character
        ttk.Label(self.content, text=f"{c.name or 'Unnamed character'}",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=(
            f"Faction: {c.faction or '-'}   Heritage: {c.heritage or '-'}   "
            f"Age: {c.age}   Status: {c.social_status or '-'}"),
            wraplength=620).pack(anchor="w", pady=(0, 10))
        derived = c.derived()
        ttk.Label(self.content, text=(
            f"Chronicle points: {c.chronicle_points}   "
            f"Ranged bonus: +{derived['ranged_bonus']}   "
            f"Close combat bonus: +{derived['close_combat_bonus']}   "
            f"Influence: +{derived['influence']}   "
            f"Mental wounds: {derived['mental_wounds']}"),
            wraplength=620).pack(anchor="w")
        buttons = ttk.Frame(self.content)
        buttons.pack(anchor="w", pady=14)
        ttk.Button(buttons, text="Export JSON",
                   command=self.export_json).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Export PDF character sheet",
                   command=self.export_pdf).pack(side="left", padx=(0, 8))
        ttk.Label(self.content, text="Life path log",
                  style="H2.TLabel").pack(anchor="w", pady=(6, 2))
        log = tk.Text(self.content, wrap="word", height=18, width=78)
        theme_text_widget(log)
        log.pack(anchor="w", fill="both", expand=True)
        for entry in c.background:
            log.insert("end", f"- {entry}\n")
        log.config(state="disabled")

    def export_json(self):
        filename = filedialog.asksaveasfilename(
            defaultextension=".json", initialfile="character.json",
            filetypes=[("JSON", "*.json")])
        if not filename:
            return
        with open(filename, "w", encoding="utf-8") as fp:
            fp.write(self.lp.to_json())
        self.set_error(None)
        self.refresh()

    def export_pdf(self):
        filename = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=(self.lp.character.name or "character") + ".pdf",
            filetypes=[("PDF", "*.pdf")])
        if not filename:
            return
        try:
            data = pdf_sheet.render_pdf(self.lp.character)
            with open(filename, "wb") as fp:
                fp.write(data)
            self.set_error(None)
        except Exception as e:
            self.set_error(f"PDF export failed: {e}")
        self.refresh()

    # ---------- selftest --------------------------------------------------------

    def _set_choice(self, name: str, value):
        kind, w, spec = self.choice_widgets[name]
        if kind == "select":
            w.set(value)
        elif kind == "number":
            w.set(value)
        elif kind == "text":
            w.delete(0, "end")
            w.insert(0, value)
        elif kind == "multi":
            options = spec["options"]
            w.selection_clear(0, "end")
            for v in (value if isinstance(value, list) else [value]):
                w.selection_set(options.index(v))

    def _first_options(self, spec_name: str, count: int) -> list:
        spec = self.choice_widgets[spec_name][2]
        return spec["options"][:count]

    def selftest(self) -> str:
        """Drive the full standard-method lifepath without the main loop."""
        self.do_start(5, False)
        d = self.lp.current
        assert d.key == "d1"
        values = {n: 5 for n in self.lp.character.attributes}
        values["Strength"] = 6
        values["Physique"] = 4
        for n, sp in self.attr_spins.items():
            sp.set(values[n])
        self.do_apply()
        assert self.lp.character.attributes["Strength"] == 6
        assert self.lp.character.life_points == 5

        while not self.lp.done:
            d = self.lp.current
            c = self.lp.character
            if d.key == "d2":
                self.do_roll()
                for spec in self.choice_widgets:
                    if spec == "freelancer_skill":
                        self._set_choice(spec, self._first_options(spec, 1)[0])
                self.do_apply()
            elif d.key in ("d3", "d4", "d5", "career"):
                self.do_roll()
                for spec in self.choice_widgets:
                    _, _, s = self.choice_widgets[spec]
                    if s["kind"] == "multi":
                        need = s.get("count") or 1
                        self._set_choice(spec, self._first_options(spec, need))
                self.do_apply()
            elif d.key == "hub":
                target = "career" if len(c.careers) < 2 else "d8"
                opt = next(o for o in d.options(c) if o["id"] == target)
                self.do_option(opt)
                self.do_apply()
            elif d.key == "d8":
                for spec, (kind, w, s) in self.choice_widgets.items():
                    if kind == "select":
                        self._set_choice(spec, s["options"][0])
                # two distinct +1 attributes
                attrs = list(self.choice_widgets["attr_two_a"][2]["options"])
                self._set_choice("attr_two_a", attrs[0])
                self._set_choice("attr_two_b", attrs[1])
                self._set_choice("attr_mode", "two attributes +1 each")
                # two distinct untrained skills for the 0 -> 1 increases
                names = sorted(tables.skill_names() - set(self.lp.character.skills))
                self._set_choice("skill_1", names[0])
                self._set_choice("skill_2", names[1])
                self._set_choice("character_name", "Selftest Character")
                self.do_apply()
            else:
                raise AssertionError(f"selftest: unexpected decision {d.key}")
        assert self.lp.done and self.lp.current is None
        c = self.lp.character
        assert c.name == "Selftest Character"
        assert c.faction and c.social_status and c.careers
        data = pdf_sheet.render_pdf(c)
        assert data[:5] == b"%PDF-"
        blob = self.lp.to_json()
        assert "Selftest Character" in blob
        restored = Lifepath.from_dict(json.loads(blob))
        assert restored.character.name == c.name
        assert restored.character.attributes == c.attributes
        self.do_new()
        return (f"selftest OK: {c.name}, faction {c.faction}, "
                f"age {c.age}, {len(c.talents)} talents, "
                f"careers: {', '.join(c.careers)}")


def main():
    root = tk.Tk()
    gui = LifepathGUI(root)
    if "--selftest" in sys.argv:
        root.withdraw()
        result = gui.selftest()
        if sys.stdout:
            print(result)
        if getattr(sys, "frozen", False):
            # no console in a windowed executable: report to a file instead
            out = os.path.join(tables.app_dir(), "selftest_result.txt")
            with open(out, "w", encoding="utf-8") as fp:
                fp.write(result + "\n")
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
