"""Native tkinter GUI for the character generator: an alternative to the
Flask webapp, driving the same Lifepath engine.

Run from the repository root with:
    python src/gui_app.py

A --selftest mode drives the whole lifepath without the main loop, so the
program (including the frozen .exe) can be verified automatically:
    python src/gui_app.py --selftest
"""
import os
import sys
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import tables
from gui.app import LifepathGUI
from gui.selftest import run_selftest


def main():
    root = tk.Tk()
    gui = LifepathGUI(root)
    if "--selftest" in sys.argv:
        root.withdraw()
        result = run_selftest(gui)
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
