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


class LifepathGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("Mutant Chronicles 3E - Character Generator")
        root.geometry("1100x720")
        root.minsize(900, 600)

        self.lp: Lifepath | None = None
        self.error: str | None = None
        self.choice_widgets: dict[str, tuple[str, object, dict]] = {}
        self.attr_spins: dict[str, ttk.Spinbox] = {}

        self._build_frame()
        self.refresh()

    # ---------- static layout ------------------------------------------

    def _build_frame(self):
        style = ttk.Style(self.root)
        default_font = ("Segoe UI", 10)
        self.root.option_add("*Font", default_font)
        style.configure("Title.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("H2.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("LP.TLabel", font=("Segoe UI", 11, "bold"),
                         foreground="#8c2f1a")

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
        side = ttk.Frame(main, padding=6, relief="groove")
        side.pack(side="left", fill="y", padx=(0, 10))
        ttk.Label(side, text="Character", style="H2.TLabel").pack(anchor="w")
        self.sidebar = tk.Text(side, width=34, wrap="word", borderwidth=0,
                               highlightthickness=0, state="disabled",
                               background=self.root.cget("background"))
        self.sidebar.pack(fill="both", expand=True)
        self.sidebar.tag_configure("h", font=("Segoe UI", 10, "bold"))
        self.sidebar.tag_configure("sig", foreground="#8c2f1a")

        self.content = ttk.Frame(main)
        self.content.pack(side="left", fill="both", expand=True)

    # ---------- helpers -------------------------------------------------

    def set_error(self, message: str | None):
        self.error = message

    def show_error(self, message: str):
        """Inline error: a red banner at the top of the content area."""
        self.set_error(message)

    # ---------- rendering ------------------------------------------------

    def refresh(self):
        self._update_header()
        self._update_sidebar()
        for w in self.content.winfo_children():
            w.destroy()
        self.choice_widgets = {}
        self.attr_spins = {}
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

    def _error_banner(self, parent):
        if self.error:
            ttk.Label(parent, text=self.error, foreground="#b00020",
                      wraplength=600).pack(anchor="w", pady=(0, 6))

    # ---------- start screen ---------------------------------------------

    def _render_start(self):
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
        self._error_banner(self.content)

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
        ttk.Button(self.content, text="Confirm attributes",
                   command=self.do_apply).pack(anchor="w", pady=(8, 0))
        self._error_banner(self.content)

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
        self._error_banner(self.content)
        ttk.Label(self.content, text=d.title,
                  style="H2.TLabel").pack(anchor="w")
        ttk.Label(self.content, text=d.prompt, wraplength=620,
                  justify="left").pack(anchor="w", pady=(0, 8))

        if d.result:
            box = ttk.Frame(self.content, relief="groove", padding=8)
            box.pack(anchor="w", fill="x", pady=(0, 8))
            for k, v in d.result_lines():
                ttk.Label(box, text=f"{k.replace('_', ' ').capitalize()}: {v}",
                          wraplength=600, justify="left").pack(anchor="w")
            test = d.result.get("test")
            if test:
                verdict = "PASSED" if test["passed"] else "FAILED"
                ttk.Label(box, text=(f"Entry test {verdict}: {test['skill']} "
                                     f"TN {test['tn']} vs difficulty "
                                     f"{test['difficulty']}, rolled {test['dice']}"
                                     f" -> {test['successes']} successes"),
                          foreground="#8c2f1a",
                          wraplength=600).pack(anchor="w")

        if d.result is None and d.can_roll():
            ttk.Button(self.content, text="Roll", width=24,
                       command=self.do_roll).pack(anchor="w", pady=(0, 6))

        if d.result is None:
            options = d.options(c)
            if options:
                ttk.Label(self.content, text="Or pay Life points to choose:",
                          wraplength=600).pack(anchor="w")
                for opt in options:
                    cost = f"  [{opt['lp']} LP]" if opt.get("lp") else ""
                    note = f" - {opt['note']}" if opt.get("note") else ""
                    ttk.Button(self.content,
                               text=f"{opt['label']}{cost}{note}",
                               command=lambda o=opt: self.do_option(o)
                               ).pack(anchor="w", pady=1)

        if d.result:
            for rl in d.rerolls(c):
                cost = f"  [{rl['lp']} LP]" if rl.get("lp") else ""
                ttk.Button(self.content, text=f"{rl['label']}{cost}",
                           command=lambda r=rl: self.do_reroll(r)
                           ).pack(anchor="w", pady=1)
            for ex in d.extra_actions(c):
                ttk.Button(self.content, text=ex["label"],
                           command=lambda e=ex: self.do_extra(e)
                           ).pack(anchor="w", pady=1)

        specs = d.choices(c) if (d.result or d.key == "d8") else []
        if specs:
            self._render_choices(specs)

        if d.key == "iconic" and d.result and d.result.get("stage") == "test":
            ttk.Button(self.content, text="Take the entry test",
                       command=self.do_test).pack(anchor="w", pady=(10, 0))
        else:
            label = "Confirm" if d.key == "hub" else "Apply and continue"
            ttk.Button(self.content, text=label, command=self.do_apply
                       ).pack(anchor="w", pady=(10, 0))

    def _render_choices(self, specs: list[dict]):
        box = ttk.Frame(self.content, relief="groove", padding=8)
        box.pack(anchor="w", fill="x", pady=(6, 0))
        self.choice_widgets = {}
        for spec in specs:
            kind, name = spec["kind"], spec["name"]
            row = ttk.Frame(box)
            row.pack(fill="x", pady=2)
            ttk.Label(row, text=spec["label"], wraplength=560).pack(anchor="w")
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
                          foreground="#555").pack(anchor="w")
                holder = ttk.Frame(row)
                holder.pack(anchor="w", fill="x")
                w = tk.Listbox(holder, selectmode=tk.MULTIPLE,
                               height=min(6, len(spec["options"]) or 1),
                               exportselection=False)
                sb = ttk.Scrollbar(holder, orient="vertical", command=w.yview)
                w.config(yscrollcommand=sb.set)
                sb.pack(side="right", fill="y")
                w.pack(side="left", fill="x", expand=True)
                for o in spec["options"]:
                    w.insert("end", o)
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

    # ---------- actions (shared by widgets and the selftest) ----------------

    def do_roll(self):
        d = self.lp.current
        try:
            if d.result is not None:
                raise DecisionError("Already rolled; pick or apply instead.")
            d.roll(self.lp.character)
            self.set_error(None)
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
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
            d.pending_lp += opt["lp"]
            if opt["action"] == "pick":
                d.pick(c, opt["id"])
            else:
                d.roll_target(c, opt["id"])
            self.set_error(None)
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
        self.refresh()

    def do_reroll(self, rl: dict):
        d = self.lp.current
        c = self.lp.character
        try:
            if rl["lp"] + d.pending_lp > c.life_points:
                raise DecisionError("Not enough Life points.")
            d.pending_lp += rl["lp"]
            d.reroll(c, rl["id"])
            self.set_error(None)
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
        self.refresh()

    def do_extra(self, ex: dict):
        try:
            self.lp.current.run_extra(self.lp.character, ex["id"])
            self.set_error(None)
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
        self.refresh()

    def do_test(self):
        lp = self.lp
        d = lp.current
        try:
            test = d.run_test(lp.character, self.collect_choices())
            self.set_error(None)
            if not test["passed"]:
                lp.commit_iconic_fail()
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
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
            self.set_error(None)
        except (DecisionError, ValueError) as e:
            self.set_error(str(e))
        self.refresh()

    def do_undo(self):
        if self.lp is None or not self.lp.history:
            return
        self.lp.undo()
        self.set_error(None)
        self.refresh()

    # ---------- finished character screen -------------------------------------

    def _render_sheet(self):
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
        log.pack(anchor="w", fill="both", expand=True)
        for entry in c.background:
            log.insert("end", f"- {entry}\n")
        log.config(state="disabled")
        self._error_banner(self.content)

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
