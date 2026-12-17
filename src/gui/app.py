"""The native tkinter GUI: the same lifepath engine as the web UI, in a window.

The view renders the current step and turns button presses into Lifepath
commands (src/lifepath.py); it holds no rule of its own beyond what the
decision reports through its capabilities.
"""
import tkinter as tk
from tkinter import filedialog, ttk

import derived_stats
import pdf_sheet
from errors import DecisionError
from gui.choices import ChoicePanel
from gui.theme import THEME, apply_theme, theme_text_widget
from lifepath import Lifepath


class LifepathGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Mutant Chronicles 3E - Character Generator")
        root.geometry("1100x720")
        root.minsize(900, 600)
        apply_theme(root)

        self.lp: Lifepath | None = None
        self.error: str | None = None
        self.notice: str | None = None
        self.panel: ChoicePanel | None = None
        self.attr_spins: dict[str, ttk.Spinbox] = {}
        self.error_label: ttk.Label | None = None
        self.notice_label: ttk.Label | None = None
        self.apply_btn: ttk.Button | None = None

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

    def set_notice(self, message: str | None):
        self.notice = message

    def _make_error_label(self, parent):
        """Persistent status banners: updated in place so a failed action never
        rebuilds (and resets) the rest of the form."""
        style = "Error.TLabel" if self.error else "TLabel"
        self.error_label = ttk.Label(parent, text=self.error or "",
                                     style=style, wraplength=600)
        self.error_label.pack(anchor="w",
                              pady=(0, 6) if self.error else 0)
        notice_style = "Notice.TLabel" if self.notice else "TLabel"
        self.notice_label = ttk.Label(parent, text=self.notice or "",
                                      style=notice_style, wraplength=600)
        self.notice_label.pack(anchor="w",
                               pady=(0, 6) if self.notice else 0)

    def _show_error(self, message: str):
        """Show an error without rebuilding the form."""
        self.error = message
        label = self.error_label
        if label is not None and label.winfo_exists():
            label.config(text=message, style="Error.TLabel")
        self._update_header()

    def _attempt(self, command) -> bool:
        """Run a lifepath command; a rule violation is shown, not raised."""
        self.set_notice(None)
        try:
            command()
        except (DecisionError, ValueError) as exc:
            self._show_error(str(exc))
            return False
        self.set_error(None)
        self.refresh()
        return True

    def _answers(self) -> dict:
        return self.panel.answers() if self.panel else {}

    # ---------- rendering ------------------------------------------------

    def refresh(self):
        self._update_header()
        self._update_sidebar()
        for widget in self.content.winfo_children():
            widget.destroy()
        self.attr_spins = {}
        self.panel = None
        self.apply_btn = None
        self.error_label = None
        self.notice_label = None
        try:
            self._render_step()
        except (DecisionError, ValueError) as exc:
            # a data gap is a rule message, not a traceback in the window
            self.error = str(exc)
            self._make_error_label(self.content)

    def _render_step(self):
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
            self.header_lp.config(
                text=f"Life points available: {self.lp.lp_available()}")
        can_undo = self.lp is not None and self.lp.history
        self.btn_undo.config(state="normal" if can_undo else "disabled")

    def _update_sidebar(self):
        self.sidebar.config(state="normal")
        self.sidebar.delete("1.0", "end")
        if self.lp is None:
            self.sidebar.insert("end", "No character yet.\n", "h")
            self.sidebar.config(state="disabled")
            return
        character = self.lp.character
        self.sidebar.insert("end", "Attributes\n", "h")
        for name, value in character.attributes.items():
            self.sidebar.insert("end", f"  {name}: {value}\n")
        self.sidebar.insert("end", "Skills\n", "h")
        trained = sorted(character.skills.values(),
                         key=lambda skill: (skill.expertise < 1, skill.name))
        for skill in trained:
            tag = "sig" if skill.signature else None
            mark = " (Signature)" if skill.signature else ""
            self.sidebar.insert("end", f"  {skill.name}: E{skill.expertise} "
                                      f"F{skill.focus}{mark}\n", tag)
        if character.talents:
            self.sidebar.insert("end", "Talents\n", "h")
            for talent in character.talents:
                self.sidebar.insert("end", f"  {talent}\n")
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
        ttk.Button(self.content, text="Free Character (not implemented yet)",
                   state="disabled").pack(anchor="w", pady=2)

    def do_start(self, life_points: int, point_buy: bool):
        self.lp = Lifepath(life_points=life_points, point_buy=point_buy)
        self.set_error(None)
        self.set_notice(None)
        self.refresh()

    def do_new(self):
        self.lp = None
        self.set_error(None)
        self.set_notice(None)
        self.refresh()

    # ---------- Decision 1: attributes -------------------------------------

    def _render_attributes(self):
        self._make_error_label(self.content)
        decision = self.lp.current
        character = self.lp.character
        ttk.Label(self.content, text=decision.title,
                  style="H2.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=decision.prompt, wraplength=560,
                  justify="left").pack(anchor="w", pady=(0, 8))
        box = ttk.Frame(self.content)
        box.pack(anchor="w", pady=4)
        self.attr_spins = {}
        for index, (name, value) in enumerate(character.attributes.items()):
            row, column = divmod(index, 2)
            cell = ttk.Frame(box, padding=(0, 4, 24, 4))
            cell.grid(row=row, column=column, sticky="w")
            ttk.Label(cell, text=name).pack(anchor="w")
            spinbox = ttk.Spinbox(cell, from_=4, to=6, width=4,
                                  command=self._attr_total_refresh)
            spinbox.set(value)
            spinbox.pack(anchor="w")
            spinbox.bind("<KeyRelease>", lambda e: self._attr_total_refresh())
            self.attr_spins[name] = spinbox
        self.attr_total = ttk.Label(self.content, text="")
        self.attr_total.pack(anchor="w", pady=(8, 4))
        self._attr_total_refresh()
        self.apply_btn = ttk.Button(self.content, text="Confirm attributes",
                                    command=self.do_apply)
        self.apply_btn.pack(anchor="w", pady=(8, 0))

    def _attr_values(self) -> dict[str, int]:
        values = {}
        for name, spinbox in self.attr_spins.items():
            try:
                values[name] = int(spinbox.get())
            except ValueError:
                values[name] = -1
        return values

    def _attr_total_refresh(self):
        decision = self.lp.current if self.lp else None
        if not self.attr_spins or decision is None or decision.key != "d1":
            return
        total = sum(self._attr_values().values())
        lp_left = decision.life_points_for(total)
        self.attr_total.config(
            text=f"Attribute total: {total}   "
                 f"Life points left: {max(0, min(lp_left, self.lp.initial_lp))}"
                 f"   (one Life point per point above 40)")
        self._update_header()

    # ---------- generic decision screen -------------------------------------

    def _costed_button(self, item: dict, command):
        """A button for an option or re-roll, priced in Life points."""
        text = item["label"]
        if item.get("lp"):
            text += f"  [{item['lp']} LP]"
        if item.get("note"):
            text += f" - {item['note']}"
        too_expensive = item.get("lp", 0) > self.lp.lp_available()
        if too_expensive:
            text += "  (not enough Life points)"
        button = ttk.Button(self.content, text=text,
                            state="disabled" if too_expensive else "normal",
                            command=command)
        button.pack(anchor="w", pady=1)
        return button

    def _render_result(self, decision) -> ttk.Frame:
        box = ttk.Frame(self.content, padding=8, style="Panel.TFrame")
        box.pack(anchor="w", fill="x", pady=(0, 8))
        for key, value in decision.result_lines():
            ttk.Label(box, text=f"{key.replace('_', ' ').capitalize()}: {value}",
                      style="Panel.TLabel",
                      wraplength=600, justify="left").pack(anchor="w")
        test = decision.result.get("test")
        if test:
            verdict = "PASSED" if test["passed"] else "FAILED"
            ttk.Label(box, text=(f"Entry test {verdict}: {test['skill']} "
                                 f"TN {test['tn']} vs difficulty "
                                 f"{test['difficulty']}, rolled {test['dice']}"
                                 f" -> {test['successes']} successes"),
                      style="Panel.Accent.TLabel",
                      wraplength=600).pack(anchor="w")
        return box

    def _render_decision(self):
        lifepath = self.lp
        decision = lifepath.current
        self._make_error_label(self.content)
        ttk.Label(self.content, text=decision.title,
                  style="H2.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=decision.prompt, wraplength=620,
                  justify="left").pack(anchor="w", pady=(0, 8))

        if decision.result:
            self._render_result(decision)

        if decision.result is None and decision.can_roll():
            ttk.Button(self.content, text="Roll", width=24,
                       command=self.do_roll).pack(anchor="w", pady=(0, 6))

        if decision.result is None:
            self._render_options(decision)

        if decision.result:
            for reroll in decision.rerolls(lifepath.character):
                self._costed_button(reroll,
                                    lambda r=reroll: self.do_reroll(r))
            for extra in decision.extra_actions(lifepath.character):
                ttk.Button(self.content, text=extra["label"],
                           command=lambda e=extra: self.do_extra(e)
                           ).pack(anchor="w", pady=1)

        specs = (decision.choices(lifepath.character)
                 if decision.result or decision.key == "d8" else [])
        if specs:
            self.panel = ChoicePanel(self.content, on_change=self._gate_apply)
            self.panel.render(specs, lifepath.lp_available())

        if decision.key == "iconic" and decision.result \
                and decision.result.get("stage") == "test":
            self.apply_btn = ttk.Button(self.content, text="Take the entry test",
                                        command=self.do_test)
            self.apply_btn.pack(anchor="w", pady=(10, 0))
        else:
            label = "Confirm" if decision.key == "hub" else "Apply and continue"
            self.apply_btn = ttk.Button(self.content, text=label,
                                        command=self.do_apply)
            self.apply_btn.pack(anchor="w", pady=(10, 0))
        self._gate_apply()

    def _render_options(self, decision):
        options = decision.options(self.lp.character)
        if not options:
            return
        ttk.Label(self.content, text="Or pay Life points to choose:",
                  style="Muted.TLabel",
                  wraplength=600).pack(anchor="w")
        for option in options:
            self._costed_button(option, lambda o=option: self.do_option(o))

    def _gate_apply(self):
        """Disable the apply button until exact-count picks are complete."""
        button = self.apply_btn
        if button is None or not button.winfo_exists():
            return
        ok = self.panel.all_counts_met() if self.panel else True
        state = "normal" if ok else "disabled"
        if str(button.cget("state")) != state:
            button.config(state=state)

    # ---------- actions -----------------------------------------------------

    def do_roll(self):
        self._attempt(self.lp.roll_current)

    def do_option(self, option: dict):
        self._attempt(lambda: self.lp.claim_option(option["id"]))

    def do_reroll(self, reroll: dict):
        self._attempt(lambda: self.lp.reroll_result(reroll["id"]))

    def do_extra(self, extra: dict):
        self._attempt(lambda: self.lp.run_extra_action(extra["id"]))

    def do_test(self):
        def run():
            self.lp.run_entry_test(self._answers())
            # a failed test advances to the hub; surface why on the new page
            self.set_notice(self.lp.pop_notice())
        self._attempt(run)

    def do_apply(self):
        def apply():
            values = (self._attr_values()
                      if self.lp.current.answers_attributes else None)
            self.lp.apply_current(self._answers(), values)
        self._attempt(apply)

    def do_undo(self):
        if self.lp is None or not self.lp.history:
            return
        self.lp.undo()
        self.set_error(None)
        self.set_notice(None)
        self.refresh()

    # ---------- finished character screen -------------------------------------

    def _render_sheet(self):
        self._make_error_label(self.content)
        character = self.lp.character
        derived = derived_stats.derive(character)
        ttk.Label(self.content, text=f"{character.name or 'Unnamed character'}",
                  style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=(
            f"Faction: {character.faction or '-'}   "
            f"Heritage: {character.heritage or '-'}   "
            f"Age: {character.age}   Status: {character.social_status or '-'}"),
            wraplength=620).pack(anchor="w", pady=(0, 10))
        ttk.Label(self.content, text=(
            f"Chronicle points: {character.chronicle_points}   "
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
        for entry in character.background:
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
        except Exception as exc:  # noqa: BLE001 - the message is shown to the user
            self.set_error(f"PDF export failed: {exc}")
        self.refresh()
