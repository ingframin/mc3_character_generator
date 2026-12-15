from flask import Flask, render_template, request, redirect, url_for, Response
import os

from decisions import DecisionError
from lifepath import Lifepath
import tables

app = Flask(__name__,
            template_folder=os.path.join(tables.app_dir(), "templates"),
            static_folder=os.path.join(tables.app_dir(), "assets"))
app.config["DATA_DIR"] = tables.TABLE_DIR

# One Lifepath session at a time: this is a single-user desktop tool (pywebview).
session: Lifepath | None = None


@app.route("/")
def home():
    return render_template("home.html")


@app.route("/standard_generation")
def standard_generation():
    global session
    session = Lifepath(life_points=5)
    return redirect(url_for("decision_page", key="d1"))


@app.route("/points_system")
def points_system():
    global session
    session = Lifepath(life_points=12, point_buy=True)
    return redirect(url_for("decision_page", key="d1"))


@app.route("/free_character")
def free_character():
    return "The Free Character method is not implemented yet."


def _extract_choices(decision, character) -> dict:
    """Read the decision's choice specs from the posted form."""
    choices = {}
    for spec in decision.choices(character):
        name = spec["name"]
        if spec["kind"] == "multi":
            values = request.form.getlist(name)
            choices[name] = values if values else []
        else:
            value = request.form.get(name)
            if spec["kind"] == "number" and value not in (None, ""):
                try:
                    choices[name] = int(value)
                except ValueError:
                    choices[name] = value
            elif value is not None:
                choices[name] = value
    return choices


@app.route("/decision/<key>", methods=["GET", "POST"])
def decision_page(key):
    global session
    if session is None:
        return redirect(url_for("home"))
    lp = session
    if lp.current is None or lp.current.key != key:
        if lp.done:
            return redirect(url_for("character_sheet"))
        return redirect(url_for("decision_page", key=lp.current.key))
    d = lp.current
    error = None
    saved: dict = {}

    if request.method == "POST":
        action = request.form.get("action")
        try:
            if action == "roll":
                if d.result is not None:
                    raise DecisionError("Already rolled; pick or apply instead.")
                d.roll(lp.character)

            elif action == "option":
                if d.result is not None:
                    raise DecisionError("Already resolved; you cannot spend "
                                        "Life points after seeing the roll.")
                options = d.options(lp.character)
                opt = next((o for o in options if o["id"] == request.form.get("option_id")), None)
                if opt is None:
                    raise DecisionError("Unknown option.")
                if opt["lp"] + d.pending_lp > lp.character.life_points:
                    raise DecisionError("Not enough Life points.")
                prev_pending = d.pending_lp
                d.pending_lp += opt["lp"]
                try:
                    if opt["action"] == "pick":
                        d.pick(lp.character, opt["id"])
                    else:
                        d.roll_target(lp.character, opt["id"])
                except (DecisionError, ValueError):
                    d.pending_lp = prev_pending
                    raise

            elif action == "reroll":
                rerolls = d.rerolls(lp.character)
                rl = next((r for r in rerolls if r["id"] == request.form.get("reroll_id")), None)
                if rl is None:
                    raise DecisionError("Unknown re-roll.")
                if rl["lp"] + d.pending_lp > lp.character.life_points:
                    raise DecisionError("Not enough Life points.")
                prev_pending = d.pending_lp
                d.pending_lp += rl["lp"]
                try:
                    d.reroll(lp.character, rl["id"])
                except (DecisionError, ValueError):
                    d.pending_lp = prev_pending
                    raise

            elif action == "extra":
                extras = d.extra_actions(lp.character)
                ex = next((e for e in extras if e["id"] == request.form.get("extra_id")), None)
                if ex is None:
                    raise DecisionError("Unknown action.")
                d.run_extra(lp.character, ex["id"])

            elif action == "test":
                prev_pending = d.pending_lp
                try:
                    test = d.run_test(lp.character, request.form.to_dict())
                except (DecisionError, ValueError):
                    d.pending_lp = prev_pending
                    raise
                if not test["passed"]:
                    lp.commit_iconic_fail()
                    return redirect(url_for("decision_page", key=lp.current.key))

            elif action == "apply":
                if key == "d1":
                    values = {}
                    for name in lp.character.attributes:
                        raw = request.form.get(name)
                        try:
                            values[name] = int(raw)
                        except (TypeError, ValueError):
                            raise DecisionError(f"{name} must be a number.")
                    lp.commit({"result": {"values": values}, "choices": {},
                               "lp_spent": 0})
                else:
                    if d.result is None and key != "d8":
                        raise DecisionError("Roll or pick a result first.")
                    choices = _extract_choices(d, lp.character)
                    lp.commit({"result": d.result, "choices": choices,
                               "lp_spent": d.pending_lp})
                if lp.done:
                    return redirect(url_for("character_sheet"))
                return redirect(url_for("decision_page", key=lp.current.key))
            else:
                raise DecisionError("Unknown action.")
        except (DecisionError, ValueError) as e:
            error = str(e)
            # keep what the player filled in so the form is not reset
            if action == "apply":
                if key == "d1":
                    saved = {n: request.form.get(n, "") for n in lp.character.attributes}
                else:
                    saved = _extract_choices(d, lp.character)

    if key == "d1":
        attributes = [{"name": n, "value": v}
                      for n, v in lp.character.attributes.items()]
        total = sum(a["value"] for a in attributes)
        next_ok = "true" if lp.history and lp.current.key != "d1" else "false"
        return render_template("start_attributes.html", attributes=attributes,
                               error=error or "", total_points=total,
                               initial_lp=lp.initial_lp,
                               saved=saved,
                               lp_available=lp.lp_available(),
                               pending_lp=d.pending_lp, char=lp.character,
                               next_ok=next_ok)

    test_info = None
    if d.result and "test" in d.result:
        test_info = d.result["test"]
    choices = d.choices(lp.character) if d.result or key == "d8" else []
    form_action = "test" if (key == "iconic" and d.result
                             and d.result.get("stage") == "test") else "apply"
    # dynamic client-side rules so wrong choices cannot be made
    form_rules: dict = {}
    if key == "d8":
        spec_names = {s["name"] for s in choices}
        pairs = [pair for pair in (("attr_two_a", "attr_two_b"),
                                   ("skill_1", "skill_2"))
                 if set(pair) <= spec_names]
        if pairs:
            form_rules["exclude_pairs"] = [list(p) for p in pairs]
        if {"lp_cp", "lp_assets", "lp_skills"} <= spec_names:
            form_rules["lp_total"] = lp.lp_available()
    return render_template(
        "decision.html",
        title=d.title, prompt=d.prompt,
        lp_available=lp.lp_available(), pending_lp=d.pending_lp,
        char=lp.character,
        result_lines=d.result_lines(), result=d.result,
        options=d.options(lp.character) if d.result is None else [],
        can_roll=d.can_roll(),
        rerolls=d.rerolls(lp.character) if d.result else [],
        extras=d.extra_actions(lp.character),
        choices=choices, test_info=test_info, error=error,
        form_action=form_action, done=lp.done,
        age=lp.character.age, faction=lp.character.faction,
        saved=saved, form_rules=form_rules,
    )


@app.route("/undo")
def undo():
    global session
    if session is None:
        return redirect(url_for("home"))
    session.undo()
    if session.current is None:
        return redirect(url_for("character_sheet"))
    return redirect(url_for("decision_page", key=session.current.key))


@app.route("/character")
def character_sheet():
    global session
    if session is None:
        return redirect(url_for("home"))
    c = session.character
    return render_template("character.html", c=c, derived=c.derived(),
                           done=session.done)


@app.route("/export")
def export():
    global session
    if session is None:
        return redirect(url_for("home"))
    return Response(session.to_json(), mimetype="application/json",
                    headers={"Content-Disposition":
                             "attachment; filename=character.json"})


@app.route("/sheet.pdf")
def sheet_pdf():
    global session
    if session is None:
        return redirect(url_for("home"))
    import pdf_sheet
    try:
        data = pdf_sheet.render_pdf(session.character)
    except Exception as e:
        return Response(
            f"<h1>Could not generate the PDF</h1>"
            f"<p>{e}</p>"
            f'<p><a href="{url_for("character_sheet")}">Back to the character sheet</a></p>',
            mimetype="text/html", status=500)
    name = (session.character.name or "character").replace(" ", "_")
    return Response(data, mimetype="application/pdf",
                    headers={"Content-Disposition":
                             f'attachment; filename="{name}.pdf"'})


if __name__ == "__main__":
    app.run(debug=True)
