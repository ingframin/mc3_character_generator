"""Build the desktop application (src/desktop_app.py) into a Windows
executable with cx_Freeze.

Usage, from the repository root, with the virtual environment active:

    .venv\\Scripts\\python build_exe.py build

The result is a standalone folder in
build\\mc3-character-generator-release-0.7-beta\\ containing
MC3CharacterGenerator-release-0.7-beta.exe, the Python runtime and the data
folders (tables, templates, assets). Zip the whole folder to distribute
it; the .exe needs its sibling files, it is not a single-file binary.

The executable opens the web UI in a Chromium application window
(flaskwebgui); a supported browser (Edge, Chrome or Brave, machine-wide
or per-user) must be installed on the target machine (Edge ships with
Windows 10/11). `src/desktop_app.py` locates it with `find_browser()`.
"""
import sys

from cx_Freeze import Executable, setup

sys.path.insert(0, "src")

build_options = {
    "build_exe": {
        "build_exe": "build/mc3-character-generator-release-0.7-beta",
        # data folders are installed next to the executable; the code finds
        # them via sys.executable when frozen (see tables.app_dir)
        "include_files": [
            ("src/tables", "tables"),
            ("src/templates", "templates"),
            ("src/assets", "assets"),
        ],
        # reportlab imports some barcode submodules through dynamically
        # executed code, which the static dependency analysis cannot see;
        # xhtml2pdf's w3c submodules are also missed by the analysis
        "packages": ["reportlab.graphics.barcode", "xhtml2pdf"],
        # not needed by the desktop application; keeps the build smaller
        "excludes": [
            "tkinter", "webview", "unittest", "pydoc_data",
        ],
        "include_msvcr": True,
    }
}

executables = [
    Executable(
        script="src/desktop_app.py",
        target_name="MC3CharacterGenerator-release-0.7-beta",
        base="gui",  # windowed application, no console
    )
]

setup(
    name="mc3-character-generator",
    version="0.7.0b0",
    description="Mutant Chronicles 3rd edition character creation tool",
    options=build_options,
    executables=executables,
)
