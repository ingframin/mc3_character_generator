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

import tables
from webapp.app import app
from webapp.session import sessions

app.config["DESKTOP_MODE"] = True


@app.route("/close", methods=["GET"])
def close_window():
    """Close button: terminates the browser window and the server."""
    from flaskwebgui import close_application
    close_application()
    return redirect(url_for("home"))


def _selftest() -> str:
    """Complete character creation through the webapp, no window."""
    import pdf_sheet

    lifepath = sessions.start(life_points=5)
    client = app.test_client()

    def apply_current():
        """Post the first valid answer to the step the lifepath is on."""
        decision, character = lifepath.current, lifepath.character
        specs = {spec["name"]: spec for spec in decision.choices(character)}
        data = {"action": "apply"}
        for name, spec in specs.items():
            if spec["kind"] == "multi":
                data[name] = spec["options"][:spec.get("count") or 1]
            elif spec["kind"] == "number":
                data[name] = 0
            elif spec["options"]:
                data[name] = spec["options"][0]
        if "attr_two_a" in data and specs["attr_two_b"]["options"]:
            data["attr_two_b"] = next(a for a in specs["attr_two_b"]["options"]
                                      if a != data.get("attr_two_a"))
        if "skill_1" in data and specs["skill_2"]["options"]:
            data["skill_2"] = next(s for s in specs["skill_2"]["options"]
                                   if s != data.get("skill_1"))
        return client.post(f"/decision/{decision.key}", data=data)

    response = client.get("/")
    assert response.status_code == 200 and "Close" in response.get_data(as_text=True), \
        "desktop home page must offer the Close button"

    attributes = {name: "5" for name in lifepath.character.attributes}
    response = client.post("/decision/d1",
                           data={"action": "apply", **attributes})
    while not lifepath.done:
        decision, character = lifepath.current, lifepath.character
        if decision.key == "hub":
            target = "career" if len(character.careers) < 2 else "d8"
            option = next(o for o in decision.options(character)
                          if o["id"] == target)
            client.post("/decision/hub", data={"action": "option",
                                              "option_id": option["id"]})
            response = apply_current()
        else:
            if decision.can_roll():
                client.post(f"/decision/{decision.key}", data={"action": "roll"})
                if lifepath.current.result is None:
                    # rolling was refused (Bauhaus lifelong employment):
                    # the phase continues the current career instead
                    pick = next(o for o in decision.options(character)
                                if o["action"] == "pick")
                    client.post(f"/decision/{decision.key}",
                                data={"action": "option", "option_id": pick["id"]})
            response = apply_current()
        assert response.status_code == 302, (decision.key,
                                             response.get_data(as_text=True)[:300])

    response = client.get("/character")
    assert response.status_code == 200
    response = client.get("/export")
    assert response.status_code == 200 and lifepath.character.name in \
        response.get_data(as_text=True).replace('"', "")
    data = pdf_sheet.render_pdf(lifepath.character)
    assert data[:5] == b"%PDF-"
    return (f"selftest OK: {lifepath.character.name or 'unnamed'}, "
            f"faction {lifepath.character.faction}, age {lifepath.character.age}, "
            f"careers: {', '.join(lifepath.character.careers)}")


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
