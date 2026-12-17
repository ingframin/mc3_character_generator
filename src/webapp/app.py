"""Flask application of the character generator web UI.

The routes only translate HTTP to and from the lifepath controller: reading
the posted answers (webapp.forms), running the requested action
(webapp.actions) and building the page context. The rules themselves are in
src/decisions.
"""
import os

from errors import DecisionError
from flask import Flask, Response, redirect, render_template, request, url_for

import derived_stats
import tables
from decisions.choices import budget_groups, exclusive_pairs
from webapp.actions import dispatch
from webapp.archive_views import bp as archive_bp
from webapp.forms import read_answers
from webapp.session import sessions

app = Flask(__name__,
            template_folder=os.path.join(tables.app_dir(), "templates"),
            static_folder=os.path.join(tables.app_dir(), "assets"))
app.config["DATA_DIR"] = tables.TABLE_DIR

# the character archive (store/search/edit/visualise) lives under /archive
app.register_blueprint(archive_bp)

# ---------------------------------------------------------------------------
# Landing page and character generation methods
# ---------------------------------------------------------------------------

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/standard_generation")
def standard_generation():
    sessions.start(life_points=5)
    return redirect(url_for("decision_page", key="d1"))


@app.route("/points_system")
def points_system():
    sessions.start(life_points=12, point_buy=True)
    return redirect(url_for("decision_page", key="d1"))


@app.route("/free_character")
def free_character():
    return "The Free Character method is not implemented yet."


# ---------------------------------------------------------------------------
# The lifepath steps
# ---------------------------------------------------------------------------

def _attributes_context(lifepath, decision, error: str, saved: dict) -> dict:
    """Decision 1 has its own page: the starting attributes."""
    character = lifepath.character
    attributes = [{"name": name, "value": value}
                  for name, value in character.attributes.items()]
    return {
        "title": decision.title,
        "prompt": decision.prompt,
        "attributes": attributes,
        "total_points": sum(a["value"] for a in attributes),
        "initial_lp": lifepath.initial_lp,
        "saved": saved,
        "error": error,
        "lp_available": lifepath.lp_available(),
        "pending_lp": decision.pending_lp,
        "char": character,
        "next_ok": "true" if lifepath.history else "false",
    }


def _form_rules(lifepath, choices: list[dict]) -> dict:
    """Rules the page applies in the browser so wrong answers cannot be sent.

    The constraints come from the choice specs themselves (see
    decisions.choices), so this does not know any individual step."""
    rules: dict = {}
    pairs = exclusive_pairs(choices)
    if pairs:
        rules["exclude_pairs"] = pairs
    if budget_groups(choices):
        rules["lp_total"] = lifepath.lp_available()
    return rules


def _decision_context(lifepath, decision, error: str, saved: dict) -> dict:
    character = lifepath.character
    failure: list[str] = []

    def query(call, default, when: bool = True):
        """A decision query: a data gap is shown as the page's error, the
        rest of the step still renders."""
        if not when:
            return default
        try:
            return call()
        except (DecisionError, ValueError) as exc:
            failure.append(str(exc))
            return default

    choices = query(lambda: decision.choices(character),
                    [], bool(decision.result) or decision.key == "d8")
    under_test = (decision.key == "iconic" and decision.result
                  and decision.result.get("stage") == "test")
    return {
        "title": decision.title,
        "prompt": decision.prompt,
        "lp_available": lifepath.lp_available(),
        "pending_lp": decision.pending_lp,
        "char": character,
        "result_lines": query(decision.result_lines, []),
        "result": decision.result,
        "options": query(lambda: decision.options(character), [],
                         decision.result is None),
        "can_roll": decision.can_roll(),
        "rerolls": query(lambda: decision.rerolls(character), [],
                         bool(decision.result)),
        "extras": query(lambda: decision.extra_actions(character), []),
        "choices": choices,
        "test_info": (decision.result or {}).get("test"),
        "error": error or (failure[0] if failure else ""),
        # a notice (e.g. a failed entry test) survives the redirect that
        # follows it, and is shown once
        "notice": lifepath.pop_notice(),
        "form_action": "test" if under_test else "apply",
        "done": lifepath.done,
        "age": character.age,
        "faction": character.faction,
        "saved": saved,
        "form_rules": _form_rules(lifepath, choices),
    }


def _posted_answers(decision, character, form) -> dict:
    """The answers of a rejected submit, so the form is not reset."""
    if decision.answers_attributes:
        return {name: form.get(name, "") for name in character.attributes}
    return read_answers(decision, character, form)[0]


@app.route("/decision/<key>", methods=["GET", "POST"])
def decision_page(key):
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    if lifepath.current is None or lifepath.current.key != key:
        if lifepath.done:
            return redirect(url_for("character_sheet"))
        return redirect(url_for("decision_page", key=lifepath.current.key))

    decision = lifepath.current
    error = ""
    saved: dict = {}

    if request.method == "POST":
        action = request.form.get("action")
        try:
            advanced = dispatch(lifepath, action, request.form)
        except (DecisionError, ValueError) as exc:
            error = str(exc)
            if action == "apply":
                saved = _posted_answers(decision, lifepath.character,
                                        request.form)
        else:
            if advanced:
                if lifepath.done:
                    return redirect(url_for("character_sheet"))
                return redirect(url_for("decision_page", key=lifepath.current.key))
            # a roll, pick, re-roll, extra action or passed test: show the
            # new result and let the player continue on the same page

    if key == "d1":
        return render_template(
            "start_attributes.html",
            **_attributes_context(lifepath, decision, error, saved))
    return render_template(
        "decision.html",
        **_decision_context(lifepath, decision, error, saved))


# ---------------------------------------------------------------------------
# Character sheet, undo and exports
# ---------------------------------------------------------------------------

@app.route("/undo")
def undo():
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    lifepath.undo()
    if lifepath.current is None:
        return redirect(url_for("character_sheet"))
    return redirect(url_for("decision_page", key=lifepath.current.key))


@app.route("/character")
def character_sheet():
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    character = lifepath.character
    return render_template("character.html", c=character,
                           derived=derived_stats.derive(character),
                           done=lifepath.done)


@app.route("/export")
def export():
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    return Response(lifepath.to_json(), mimetype="application/json",
                    headers={"Content-Disposition":
                             "attachment; filename=character.json"})


@app.route("/sheet.pdf")
def sheet_pdf():
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    # xhtml2pdf/reportlab are only imported when a sheet is exported
    import pdf_sheet
    try:
        data = pdf_sheet.render_pdf(lifepath.character)
    except Exception as exc:  # noqa: BLE001 - the message is shown to the user
        return Response(
            f"<h1>Could not generate the PDF</h1>"
            f"<p>{exc}</p>"
            f'<p><a href="{url_for("character_sheet")}">Back to the character sheet</a></p>',
            mimetype="text/html", status=500)
    name = (lifepath.character.name or "character").replace(" ", "_")
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="{name}.pdf"'})
