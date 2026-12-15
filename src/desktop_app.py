"""Desktop application: the Flask webapp in an Edge/Chrome app window.

This is an alternative to running the webapp in a normal browser
(`python flapp.py`) and to the tkinter GUI (src/gui_app.py): flaskwebgui
starts the Flask server on a free port and opens it in a Chrome/Edge
window without an address bar; closing the window (or the Close button)
shuts the application down.

Run from the repository root:
    .venv\\Scripts\\python src\\desktop_app.py

--selftest drives a complete character through the webapp with the Flask
test client, without opening any window (also used to check the frozen
.exe):
    .venv\\Scripts\\python src\\desktop_app.py --selftest
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from flask import redirect, url_for

import flapp
from flapp import app
import tables

app.config["DESKTOP_MODE"] = True


@app.route("/close", methods=["GET"])
def close_window():
    """Close button: terminates the browser window and the server."""
    from flaskwebgui import close_application
    close_application()
    return redirect(url_for("home"))


def _selftest() -> str:
    """Complete character creation through the webapp, no window."""
    from lifepath import Lifepath
    import pdf_sheet

    flapp.session = Lifepath(life_points=5)
    lp = flapp.session
    client = app.test_client()

    def apply_current():
        d, c = lp.current, lp.character
        data = {"action": "apply"}
        for s in d.choices(c):
            if s["kind"] == "multi":
                for o in s["options"][:s.get("count") or 1]:
                    data.setdefault(s["name"], []).append(o)
            elif s["kind"] == "number":
                data[s["name"]] = 0
            elif s["options"]:
                data[s["name"]] = s["options"][0]
        specs = {s["name"]: s for s in d.choices(c)}
        if "attr_two_a" in data and specs["attr_two_b"]["options"]:
            data["attr_two_b"] = next(a for a in specs["attr_two_b"]["options"]
                                      if a != data.get("attr_two_a"))
        if "skill_1" in data and specs["skill_2"]["options"]:
            data["skill_2"] = next(s for s in specs["skill_2"]["options"]
                                   if s != data.get("skill_1"))
        return client.post(f"/decision/{d.key}", data=data)

    r = client.get("/")
    assert r.status_code == 200 and "Close" in r.get_data(as_text=True), \
        "desktop home page must offer the Close button"
    attrs = {n: "5" for n in lp.character.attributes}
    r = client.post("/decision/d1", data={"action": "apply", **attrs})
    while not lp.done:
        d, c = lp.current, lp.character
        if d.key == "hub":
            target = "career" if len(c.careers) < 2 else "d8"
            opt = next(o for o in d.options(c) if o["id"] == target)
            client.post("/decision/hub", data={"action": "option",
                                               "option_id": opt["id"]})
            r = apply_current()
        else:
            if d.can_roll():
                client.post(f"/decision/{d.key}", data={"action": "roll"})
            r = apply_current()
        assert r.status_code == 302, (d.key, r.get_data(as_text=True)[:300])

    r = client.get("/character")
    assert r.status_code == 200
    r = client.get("/export")
    assert r.status_code == 200 and lp.character.name in \
        r.get_data(as_text=True).replace('"', "")
    data = pdf_sheet.render_pdf(lp.character)
    assert data[:5] == b"%PDF-"
    return (f"selftest OK: {lp.character.name or 'unnamed'}, "
            f"faction {lp.character.faction}, age {lp.character.age}, "
            f"careers: {', '.join(lp.character.careers)}")


def main():
    if "--selftest" in sys.argv:
        result = _selftest()
        if sys.stdout:
            print(result)
        if getattr(sys, "frozen", False):
            # no console in a windowed executable: report to a file instead
            out = os.path.join(tables.app_dir(), "selftest_result.txt")
            with open(out, "w", encoding="utf-8") as fp:
                fp.write(result + "\n")
        return
    from flaskwebgui import FlaskUI
    FlaskUI(app=app, server="flask", width=1150, height=820).run()


if __name__ == "__main__":
    main()
