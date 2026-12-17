"""Theme of the native GUI: the same dark steel + amber palette as the web UI
(assets/style.css)."""
import tkinter as tk
from tkinter import ttk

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
    style.configure("Notice.TLabel", background=t["surface2"],
                    foreground=t["accent"], borderwidth=1,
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
