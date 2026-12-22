"""Flask application of the character generator web UI.

The routes only translate HTTP to and from the lifepath controller: reading
the posted answers (webapp.forms), running the requested action
(webapp.actions) and building the page context. The rules themselves are in
src/decisions.
"""
import os

from errors import DecisionError
from flask import Flask, redirect, render_template, request, url_for

import derived_stats
import tables
from decisions.choices import budget_groups, exclusive_pairs
from webapp.actions import dispatch
from webapp.archive_views import bp as archive_bp
from webapp.downloads import json_download, pdf_download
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


def _event_per_year_requested() -> bool:
    """The starting screen's checkbox: the optional rule of one full career
    event per year spent in a career (instead of one event per career)."""
    return request.args.get("event_per_year") == "1"


@app.route("/standard_generation")
def standard_generation():
    sessions.start(life_points=5,
                   event_per_year=_event_per_year_requested())
    return redirect(url_for("decision_page", key="d1"))


@app.route("/points_system")
def points_system():
    sessions.start(life_points=12, point_buy=True,
                   event_per_year=_event_per_year_requested())
    return redirect(url_for("decision_page", key="d1"))


@app.route("/free_character")
def free_character():
    """The free method: every result is picked, none rolled, no Life points."""
    sessions.start(life_points=0, free=True,
                   event_per_year=_event_per_year_requested())
    return redirect(url_for("decision_page", key="d1"))


# ---------------------------------------------------------------------------
# The lifepath steps
# ---------------------------------------------------------------------------

def _attributes_context(lifepath, decision, error: str, saved: dict) -> dict:
    """Decision 1 has its own page: the starting attributes."""
    character = lifepath.character
    attributes = [{"name": name, "value": value}
                  for name, value in character.attributes.items()]
    prompt = decision.prompt
    if character.free:
        prompt = ("All attributes start at 5. Lower attributes (to 4) to raise "
                  "others: the free method has no Life points, so the total "
                  "must be exactly 40 and no attribute may start above 6.")
    return {
        "title": decision.title,
        "prompt": prompt,
        "attributes": attributes,
        "total_points": sum(a["value"] for a in attributes),
        "initial_lp": lifepath.initial_lp,
        "free": character.free,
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

    # the free method's pending pick (a life event chosen after the step's
    # own result): the options stay open and the choices form waits
    picking = decision.pending_pick(character)
    choices = query(lambda: decision.choices_with_answers(character,
                                                           saved or None),
                    [], (bool(decision.result) or decision.key == "d8")
                    and not picking)
    under_test = (decision.key == "iconic" and decision.result
                  and decision.result.get("stage") == "test")
    if picking:
        options_heading = decision.pending_prompt
    elif character.free:
        options_heading = "Choose freely (the free method costs no Life points)"
    else:
        options_heading = "Or spend Life points"
    return {
        "title": decision.title,
        "prompt": decision.prompt,
        "lp_available": lifepath.lp_available(),
        "pending_lp": decision.pending_lp,
        "char": character,
        "result_lines": query(decision.result_lines, []),
        "result": decision.result,
        "options": query(lambda: decision.options(character), [],
                         decision.result is None or picking),
        "options_heading": options_heading,
        "picking": picking,
        "free": character.free,
        "can_roll": (decision.can_roll() and not character.free
                     and decision.result is None),
        "roll_cost": lifepath.roll_cost(),
        "rerolls": query(lambda: decision.rerolls(character), [],
                         bool(decision.result) and not picking),
        "extras": query(lambda: decision.extra_actions(character), []),
        "choices": choices,
        "test_info": (decision.result or {}).get("test"),
        "error": error or (failure[0] if failure else ""),
        # a notice (e.g. a failed entry test) survives the redirect that
        # follows it, and is shown once
        "notice": lifepath.pop_notice(),
        "form_action": ("test" if under_test
                        else "" if picking else "apply"),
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
        if action == "refresh":
            # the sequential talent dropdowns re-render the step with the
            # answers made so far; nothing is applied, charged or advanced
            try:
                saved = _posted_answers(decision, lifepath.character,
                                        request.form)
            except (DecisionError, ValueError):
                saved = {}
        else:
            try:
                advanced = dispatch(lifepath, action, request.form)
            except (DecisionError, ValueError) as exc:
                error = str(exc)
                if action == "apply":
                    try:
                        saved = _posted_answers(decision, lifepath.character,
                                                request.form)
                    except (DecisionError, ValueError):
                        # the step's own specs failed (a table gap): show the rule
                        # message, not a second exception out of the handler
                        saved = {}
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
    return json_download(lifepath.to_dict(), lifepath.character.name)


@app.route("/sheet.pdf")
def sheet_pdf():
    lifepath = sessions.current
    if lifepath is None:
        return redirect(url_for("home"))
    return pdf_download(lifepath.character, lifepath.character.name,
                        url_for("character_sheet"),
                        "Back to the character sheet")
