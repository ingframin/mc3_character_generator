"""Build the native GUI (src/gui_app.py) into a Windows executable with cx_Freeze.

Usage, from the repository root, with the virtual environment active:

    .venv\\Scripts\\python build_exe.py build

The result is a standalone folder in build\\mc3-character-generator\\
containing MC3CharacterGenerator.exe, the Python runtime and the data
folders (tables, templates). Zip the whole folder to distribute it; the
.exe needs its sibling files, it is not a single-file binary.
"""
import sys

from cx_Freeze import Executable, setup

sys.path.insert(0, "src")

build_options = {
    "build_exe": {
        "build_exe": "build/mc3-character-generator",
        # data folders are installed next to the executable; the code finds
        # them via sys.executable when frozen (see tables.app_dir)
        "include_files": [
            ("src/tables", "tables"),
            ("src/templates", "templates"),
        ],
        # reportlab imports some barcode submodules through dynamically
        # executed code, which the static dependency analysis cannot see;
        # xhtml2pdf's w3c submodules are also missed by the analysis
        "packages": ["reportlab.graphics.barcode", "xhtml2pdf"],
        # not needed by the native GUI; keeps the build smaller
        "excludes": [
            "flask", "webview", "werkzeug", "jinja2.ext",
            "unittest", "pydoc_data",
        ],
        "include_msvcr": True,
    }
}

executables = [
    Executable(
        script="src/gui_app.py",
        target_name="MC3CharacterGenerator",
        base="gui",  # windowed application, no console
    )
]

setup(
    name="mc3-character-generator",
    version="0.1.0",
    description="Mutant Chronicles 3rd edition character creation tool",
    options=build_options,
    executables=executables,
)
