"""The choice widgets of the native GUI.

A ChoicePanel renders the choice specs of the current step and reads the
answers back. It knows nothing about individual decisions: the constraints a
step needs (answers that must differ, a shared budget) are declared by the
specs themselves (see decisions.choices), so this panel only has to honour
them.
"""
import tkinter as tk
from tkinter import ttk

from decisions.choices import budget_groups, exclusive_pairs
from gui.theme import theme_listbox


class ChoicePanel:
    """The panel of form fields for one lifepath step."""

    def __init__(self, parent, on_change=None):
        self.frame = ttk.Frame(parent, padding=8, style="Panel.TFrame")
        self.frame.pack(anchor="w", fill="x", pady=(6, 0))
        self.on_change = on_change or (lambda: None)
        #: spec name -> (kind, widget, spec)
        self.widgets: dict[str, tuple[str, object, dict]] = {}
        #: spec name -> {count, budget, counter} for multi selects
        self._multi: dict[str, dict] = {}
        #: spec pairs whose answers must differ, and the budget clamps
        self._exclusive: list[tuple[str, str]] = []
        self._clamps: list = []

    # -- rendering -------------------------------------------------------

    def render(self, specs: list[dict], budget_total: int | None = None):
        for spec in specs:
            self._render_spec(spec)
        self._wire_exclusive_pairs(specs)
        if budget_total is not None:
            for group_specs in budget_groups(specs).values():
                self._wire_budget(group_specs, budget_total)

    def _render_spec(self, spec: dict):
        kind, name = spec["kind"], spec["name"]
        row = ttk.Frame(self.frame, style="Panel.TFrame")
        row.pack(fill="x", pady=2)
        ttk.Label(row, text=spec["label"], style="Panel.TLabel",
                  wraplength=560).pack(anchor="w")
        if kind == "select":
            widget = ttk.Combobox(row, values=spec["options"],
                                  state="readonly", width=40)
            widget.pack(anchor="w")
            if spec["options"]:
                widget.set(spec["options"][0])
        elif kind == "number":
            widget = ttk.Spinbox(row, from_=spec.get("min", 0),
                                 to=spec.get("max", 99), width=6)
            widget.set(spec.get("min", 0))
            widget.pack(anchor="w")
        elif kind == "text":
            widget = ttk.Entry(row, width=42)
            widget.pack(anchor="w")
        elif kind == "multi":
            widget = self._render_multi(row, spec)
        else:
            return
        self.widgets[name] = (kind, widget, spec)

    def _render_multi(self, row, spec: dict):
        name = spec["name"]
        count = spec.get("count")
        hint = f" (choose {count})" if count else ""
        ttk.Label(row, text=f"Select from the list{hint}",
                  style="Panel.Muted.TLabel").pack(anchor="w")
        holder = ttk.Frame(row, style="Panel.TFrame")
        holder.pack(anchor="w", fill="x")
        listbox = tk.Listbox(holder, selectmode=tk.MULTIPLE,
                             height=min(6, len(spec["options"]) or 1),
                             exportselection=False)
        theme_listbox(listbox)
        for option in spec["options"]:
            listbox.insert("end", option)
        counter = ttk.Label(row, text="", style="Panel.Muted.TLabel")
        counter.pack(anchor="w")
        # registered before the scrollbar/pack so the selection handler can
        # look the widget up
        self.widgets[name] = ("multi", listbox, spec)
        self._multi[name] = {"count": count, "budget": None, "counter": counter}
        listbox.bind("<<ListboxSelect>>",
                     lambda event, n=name: self._on_multi_select(n))
        scrollbar = ttk.Scrollbar(holder, orient="vertical",
                                  command=listbox.yview)
        listbox.config(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        listbox.pack(side="left", fill="x", expand=True)
        self._update_counter(name)
        return listbox

    # -- reading the answers ---------------------------------------------

    def answers(self) -> dict:
        answers = {}
        for name, (kind, widget, spec) in self.widgets.items():
            if kind == "select":
                answers[name] = widget.get()
            elif kind == "number":
                try:
                    answers[name] = int(widget.get())
                except ValueError:
                    answers[name] = widget.get()
            elif kind == "text":
                answers[name] = widget.get()
            elif kind == "multi":
                options = spec["options"]
                answers[name] = [options[i] for i in widget.curselection()]
        return answers

    def all_counts_met(self) -> bool:
        """Whether every exact-count multi select has exactly that count."""
        for name, info in self._multi.items():
            if info["count"] is None:
                continue
            widget = self.widgets[name][1]
            if len(widget.curselection()) != info["count"]:
                return False
        return True

    def options_of(self, name: str) -> list:
        """The options of a spec (used by the selftest to answer the form)."""
        return self.widgets[name][2]["options"]

    def set_answer(self, name: str, value):
        """Fill in an answer programmatically (used by the selftest)."""
        kind, widget, spec = self.widgets[name]
        if kind in ("select", "number"):
            widget.set(value)
        elif kind == "text":
            widget.delete(0, "end")
            widget.insert(0, value)
        elif kind == "multi":
            options = spec["options"]
            widget.selection_clear(0, "end")
            for option in (value if isinstance(value, list) else [value]):
                widget.selection_set(options.index(option))
        self._value_changed(name)

    def _value_changed(self, name: str):
        """Apply the constraints a programmatic change must also respect."""
        for first, second in self._exclusive:
            if name in (first, second):
                self.sync_pair(first, second)
        for clamp in self._clamps:
            clamp()
        self.on_change()

    # -- input constraints ------------------------------------------------

    def _update_counter(self, name: str):
        info = self._multi.get(name)
        if not info:
            return
        _, widget, _ = self.widgets[name]
        selected = len(widget.curselection())
        if info["budget"] is not None:
            text = f"{selected} selected, {max(0, info['budget']())} Life points left"
        elif info["count"] is not None:
            text = f"{selected} of {info['count']} selected"
        else:
            text = f"{selected} selected"
        info["counter"].config(text=text)

    def _on_multi_select(self, name: str):
        """Keep a multi selection within its limit (exact count or budget)."""
        info = self._multi.get(name)
        if not info:
            return
        _, widget, _ = self.widgets[name]
        limit = (info["budget"]() if info["budget"] is not None
                 else info["count"])
        selected = list(widget.curselection())
        if limit is not None and len(selected) > limit:
            for index in selected[:len(selected) - limit]:
                widget.selection_clear(index)
        self._update_counter(name)
        self.on_change()

    def _wire_exclusive_pairs(self, specs: list[dict]):
        """Remove one answer from the options of the other (two attributes)."""
        for first, second in exclusive_pairs(specs):
            if first not in self.widgets or second not in self.widgets:
                continue
            self._exclusive.append((first, second))
            self.sync_pair(first, second)
            self.widgets[first][1].bind(
                "<<ComboboxSelected>>",
                lambda event, a=first, b=second: self.sync_pair(a, b))
            self.widgets[second][1].bind(
                "<<ComboboxSelected>>",
                lambda event, a=second, b=first: self.sync_pair(a, b))

    def sync_pair(self, first: str, second: str):
        """Drop the first answer from the second spec's options."""
        if first not in self.widgets or second not in self.widgets:
            return
        chosen = self.widgets[first][1].get()
        widget = self.widgets[second][1]
        values = [v for v in self.widgets[second][2]["options"] if v != chosen]
        current = widget.get()
        widget.config(values=values)
        if current not in values and values:
            widget.set(values[0])
        self.on_change()

    def _number(self, name: str) -> int:
        try:
            return int(self.widgets[name][1].get())
        except (TypeError, ValueError):
            return 0

    def _wire_budget(self, group_specs: list[dict], total: int):
        """Keep the specs of one group inside a shared pool of points."""
        numbers = [s for s in group_specs if s["kind"] == "number"]
        multis = [s for s in group_specs if s["kind"] == "multi"]

        def remaining() -> int:
            return total - sum(self._number(spec["name"]) for spec in numbers)

        def clamp(_event=None):
            left = total
            for spec in numbers:
                widget = self.widgets[spec["name"]][1]
                lowest = spec.get("min", 0)
                highest = max(min(spec.get("max", 99), left), lowest)
                widget.config(to=highest)
                if self._number(spec["name"]) > highest:
                    widget.set(highest)
                left -= self._number(spec["name"])
            for spec in multis:
                self._on_multi_select(spec["name"])

        for spec in multis:
            self._multi[spec["name"]]["budget"] = remaining
        self._clamps.append(clamp)
        for spec in numbers:
            widget = self.widgets[spec["name"]][1]
            widget.config(command=clamp)
            widget.bind("<KeyRelease>", clamp)
        clamp()
