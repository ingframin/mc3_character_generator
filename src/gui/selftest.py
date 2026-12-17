"""The GUI selftest: one complete standard-method lifepath, no main loop.

Used by `gui_app.py --selftest` (and on the frozen .exe) to prove that the
window, the widgets and the rules engine work together end to end.
"""
import json

from lifepath import Lifepath
from gui.choices import ChoicePanel


def _answer_first(panel: ChoicePanel):
    """Answer every choice of the current panel with its first option."""
    for name, (kind, widget, spec) in panel.widgets.items():
        if kind == "multi":
            panel.set_answer(name, panel.options_of(name)[: spec.get("count") or 1])


def _start(gui) -> None:
    """Standard method, then a balanced attribute spread."""
    gui.do_start(5, False)
    assert gui.lp.current.key == "d1"
    values = {name: 5 for name in gui.lp.character.attributes}
    values["Strength"] = 6
    values["Physique"] = 4
    for name, spinbox in gui.attr_spins.items():
        spinbox.set(values[name])
    gui.do_apply()
    assert gui.lp.character.attributes["Strength"] == 6
    assert gui.lp.character.life_points == 5


def _answer_d8(gui) -> None:
    """Final customisation: distinct pairs, a name and no LP conversions."""
    panel = gui.panel
    for name, (kind, _, spec) in panel.widgets.items():
        if kind == "select":
            panel.set_answer(name, spec["options"][0])
    attributes = panel.options_of("attr_two_a")
    panel.set_answer("attr_two_a", attributes[0])
    panel.set_answer("attr_two_b", attributes[1])
    panel.set_answer("attr_mode", "two attributes +1 each")
    # two distinct untrained skills for the 0 -> 1 increases
    untrained = panel.options_of("skill_1")
    panel.set_answer("skill_1", untrained[0])
    panel.set_answer("skill_2", untrained[1])
    panel.set_answer("character_name", "Selftest Character")


def _roll_or_continue(gui) -> None:
    """Roll the step, or buy the first option when rolling is forbidden.

    Bauhaus lifelong employment locks the later career phases: the character
    may only continue the current career, take the Unemployment Table or (as a
    Reservist) Military (basic), so "Roll" is offered but refused."""
    gui.do_roll()
    if gui.lp.current.result is not None:
        return
    picks = [o for o in gui.lp.current.options(gui.lp.character)
             if o["action"] == "pick"]
    if not picks:
        raise AssertionError(f"selftest: cannot resolve {gui.lp.current.key}")
    gui.do_option(picks[0])


def run_selftest(gui) -> str:
    """Drive the full standard-method lifepath and verify the result."""
    _start(gui)

    while not gui.lp.done:
        decision = gui.lp.current
        character = gui.lp.character
        if decision.key == "d2":
            gui.do_roll()
            if gui.panel and "freelancer_skill" in gui.panel.widgets:
                gui.panel.set_answer("freelancer_skill",
                                     gui.panel.options_of("freelancer_skill")[0])
            gui.do_apply()
        elif decision.key in ("d3", "d4", "d5", "career"):
            _roll_or_continue(gui)
            if gui.panel:
                _answer_first(gui.panel)
            gui.do_apply()
        elif decision.key == "hub":
            target = "career" if len(character.careers) < 2 else "d8"
            option = next(o for o in decision.options(character)
                          if o["id"] == target)
            gui.do_option(option)
            gui.do_apply()
        elif decision.key == "d8":
            _answer_d8(gui)
            gui.do_apply()
        else:
            raise AssertionError(f"selftest: unexpected decision {decision.key}")

    assert gui.lp.done and gui.lp.current is None
    character = gui.lp.character
    assert character.name == "Selftest Character"
    assert character.faction and character.social_status and character.careers

    import pdf_sheet
    data = pdf_sheet.render_pdf(character)
    assert data[:5] == b"%PDF-"
    blob = gui.lp.to_json()
    assert "Selftest Character" in blob
    restored = Lifepath.from_dict(json.loads(blob))
    assert restored.character.name == character.name
    assert restored.character.attributes == character.attributes
    gui.do_new()
    return (f"selftest OK: {character.name}, faction {character.faction}, "
            f"age {character.age}, {len(character.talents)} talents, "
            f"careers: {', '.join(character.careers)}")
