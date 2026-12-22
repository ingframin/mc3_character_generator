"""Lifepath controller: the ordered steps, their history, undo and commands.

The controller owns the Character and the list of applied decision records.
Each record stores the full input (roll results + player choices + Life points
spent); replaying the records onto a fresh Character reproduces the state
exactly, which is what undo and serialization rely on.

It is also the command surface for the user interface: rolling, buying a pick
with Life points, re-rolling, extra actions, entry tests and applying a step
all happen here, so every entry point behaves and charges Life points
identically.
"""
import copy
import json
from contextlib import contextmanager

from data_model import Character
from decisions.base import Decision
from decisions.d7_iconic_fail import D7IconicFail, fail_notice
from decisions.registry import FIRST_STEP, build, next_key
from errors import DecisionError, not_enough_life_points


class Lifepath:
    def __init__(self, life_points: int = 5, point_buy: bool = False,
                 free: bool = False, event_per_year: bool = False):
        self.initial_lp = life_points
        self.point_buy = point_buy
        self.free = free
        self.event_per_year = event_per_year
        self.character = Character(life_points, point_buy, free, event_per_year)
        self.history: list[dict] = []
        self.notice: str | None = None
        self.current: Decision | None = build(FIRST_STEP, self.character, life_points)
        self.done = False

    # -- LP view -------------------------------------------------------

    def lp_available(self) -> int:
        """Life points not yet committed in the current step."""
        if self.current is None:
            return self.character.life_points
        return self.character.life_points - self.current.pending_lp

    # -- commands ------------------------------------------------------

    def roll_current(self):
        """Roll the current step; rolling twice is refused.

        The point-buy method charges one Life point for the roll (every
        choice costs at least one point there); the standard method rolls
        for free."""
        decision = self._decision()
        if self.free:
            raise DecisionError("The free method picks every result; "
                                "rolling is disabled.")
        if decision.result is not None:
            raise DecisionError("Already rolled; pick or apply instead.")
        cost = 1 if self.point_buy else 0
        self._charge(cost, lambda: decision.roll(self.character))

    def roll_cost(self) -> int:
        """The Life point cost of the basic roll (1 in point buy, else 0)."""
        return 1 if self.point_buy else 0

    def claim_option(self, option_id: str):
        """Pick or roll an option, charging its Life points."""
        decision = self._decision()
        if decision.result is not None \
                and not decision.pending_pick(self.character):
            raise DecisionError("Already resolved; you cannot spend "
                                "Life points after seeing the roll.")
        option = next((o for o in decision.options(self.character)
                       if o["id"] == option_id), None)
        if option is None:
            raise DecisionError("Unknown option.")
        if self.free and option.get("action") == "roll":
            raise DecisionError("The free method picks every result; "
                                "rolling is disabled.")
        self._charge(option["lp"], lambda: self._run_option(decision, option))

    def reroll_result(self, reroll_id: str):
        """Re-roll a part of the existing result, charging its Life points."""
        decision = self._decision()
        reroll = next((r for r in decision.rerolls(self.character)
                       if r["id"] == reroll_id), None)
        if reroll is None:
            raise DecisionError("Unknown re-roll.")
        self._charge(reroll["lp"], lambda: decision.reroll(self.character, reroll_id))

    def run_extra_action(self, extra_id: str):
        """Run a decision-specific action (they cost no Life points)."""
        decision = self._decision()
        extra = next((e for e in decision.extra_actions(self.character)
                      if e["id"] == extra_id), None)
        if extra is None:
            raise DecisionError("Unknown action.")
        decision.run_extra(self.character, extra_id)

    def run_entry_test(self, choices: dict) -> dict:
        """Take the current step's entry test; a failure is recorded as its
        own history entry so the character keeps the Life points spent."""
        decision = self._decision()
        with self._lp_rollback(decision):
            test = decision.run_test(self.character, choices)
        if not test["passed"]:
            result = {"lp_spent": decision.pending_lp, "test": test}
            if decision.result:
                result["career"] = decision.result.get("career")
            self.commit_iconic_fail(result)
            self.notice = fail_notice(result)
        return test

    def pop_notice(self) -> str | None:
        """The pending player-facing notice (e.g. a failed entry test),
        cleared by reading it."""
        notice = self.notice
        self.notice = None
        return notice

    def apply_current(self, choices: dict, values: dict | None = None):
        """Confirm the current step with the player's answers and advance."""
        decision = self._decision()
        self.commit(decision.record(choices, values))

    # -- committing decisions -------------------------------------------

    def commit(self, data: dict):
        """Apply the current decision with the given input and advance."""
        decision = self._decision()
        if decision.pending_pick(self.character):
            raise DecisionError(f"{decision.pending_prompt} first.")
        decision.result = data.get("result", decision.result)
        decision.apply(self.character, data)
        decision.applied = True
        self.history.append({"key": decision.key, "input": data})
        self._advance()

    def commit_iconic_fail(self, result: dict | None = None):
        """Record Life points lost on a failed iconic entry test."""
        decision = self._decision()
        if result is None:
            result = {"lp_spent": decision.pending_lp}
        data = {"result": result, "choices": {}, "lp_spent": 0}
        D7IconicFail().apply(self.character, data)
        self.history.append({"key": "iconic_fail", "input": data})
        self._advance()

    def _advance(self):
        if not self.history:
            self.current = build(FIRST_STEP, self.character, self.initial_lp)
        else:
            key = next_key(self.history[-1], self.character)
            self.current = (build(key, self.character, self.initial_lp)
                            if key is not None else None)
        self.done = self.current is None

    # -- Life point transactions ----------------------------------------

    def _decision(self) -> Decision:
        if self.current is None:
            raise DecisionError("The lifepath is finished")
        return self.current

    def _charge(self, cost: int, action):
        """Run a Life point costing action, keeping the charge only if it works."""
        decision = self._decision()
        available = self.character.life_points - decision.pending_lp
        if cost > available:
            raise not_enough_life_points(available, decision.title)
        with self._lp_rollback(decision):
            decision.pending_lp += cost
            return action()

    @contextmanager
    def _lp_rollback(self, decision: Decision):
        """Drop the Life points charged in this step if the action fails."""
        before = decision.pending_lp
        try:
            yield
        except (DecisionError, ValueError):
            decision.pending_lp = before
            raise

    def _run_option(self, decision: Decision, option: dict):
        if option["action"] == "pick":
            decision.pick(self.character, option["id"])
        else:
            decision.roll_target(self.character, option["id"])

    # -- rewind ---------------------------------------------------------

    def undo(self) -> bool:
        if not self.history:
            return False
        self.history.pop()
        self.rebuild()
        return True

    def rebuild(self):
        """Replay the history onto a fresh Character (deterministic)."""
        records = self.history
        self.character = Character(self.initial_lp, self.point_buy, self.free,
                                   self.event_per_year)
        self.history = []
        for record in records:
            decision = build(record["key"], self.character, self.initial_lp)
            decision.result = record["input"].get("result")
            decision.apply(self.character, record["input"])
            self.history.append(record)
        self._advance()

    # -- serialization ---------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "initial_lp": self.initial_lp,
            "point_buy": self.point_buy,
            "free": self.free,
            "event_per_year": self.event_per_year,
            "done": self.done,
            "history": copy.deepcopy(self.history),
            "character": self.character.to_dict(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "Lifepath":
        lifepath = cls(data["initial_lp"], data.get("point_buy", False),
                       data.get("free", False),
                       data.get("event_per_year", False))
        lifepath.history = data["history"]
        lifepath.rebuild()
        return lifepath
