"""Lifepath controller: ordered decisions, history, undo, serialization.

The controller owns the Character and the list of applied decision records.
Each record stores the full input (roll results + player choices + Life points
spent); replaying the records onto a fresh Character reproduces the state
exactly, which is what undo and serialization rely on.
"""
import copy
import json

from data_model import Character
from decisions import (
    D1Attributes, D2FactionHeritage, D4Environment,
    D6Career, D7IconicCareer, D7IconicFail, D8FinalCustomisation,
    CareerHub, Decision, DecisionError, d3_for_faction, d5_for_faction,
)


class Lifepath:
    def __init__(self, life_points: int = 5, point_buy: bool = False):
        self.initial_lp = life_points
        self.point_buy = point_buy
        self.character = Character(life_points, point_buy)
        self.history: list[dict] = []
        self.current: Decision = D1Attributes(life_points)
        self.done = False

    # -- LP view -------------------------------------------------------

    def lp_available(self) -> int:
        return self.character.life_points - self.current.pending_lp

    # -- committing decisions -------------------------------------------

    def commit(self, input: dict):
        """Apply the current decision with the given input and advance."""
        decision = self.current
        decision.result = input.get("result", decision.result)
        decision.apply(self.character, input)
        decision.applied = True
        self.history.append({"key": decision.key, "input": input})
        self.current = self._next_decision()
        self.done = self.current is None

    def commit_iconic_fail(self):
        """Record Life points lost on a failed iconic entry test."""
        lp_spent = self.current.pending_lp
        input = {"result": {"lp_spent": lp_spent}, "choices": {}, "lp_spent": 0}
        D7IconicFail().apply(self.character, input)
        self.history.append({"key": "iconic_fail", "input": input})
        self.current = self._next_decision()
        self.done = self.current is None

    def _next_decision(self) -> Decision | None:
        if not self.history:
            return D1Attributes(self.initial_lp)
        key = self.history[-1]["key"]
        if key == "d1":
            return D2FactionHeritage()
        if key == "d2":
            return d3_for_faction(self.character.faction)
        if key == "d3":
            return D4Environment()
        if key == "d4":
            return d5_for_faction(self.character.faction)
        if key == "d5":
            return CareerHub()
        if key == "hub":
            target = self.history[-1]["input"]["result"]["target"]
            if target == "career":
                return D6Career(len(self.character.careers) + 1)
            if target == "iconic":
                return D7IconicCareer()
            return D8FinalCustomisation()
        if key in ("career", "iconic", "iconic_fail"):
            return CareerHub()
        if key == "d8":
            return None
        raise DecisionError(f"Unknown decision key: {key}")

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
        self.character = Character(self.initial_lp, self.point_buy)
        self.history = []
        for rec in records:
            decision = self._decision_for(rec["key"])
            decision.result = rec["input"].get("result")
            decision.apply(self.character, rec["input"])
            self.history.append(rec)
        self.current = self._next_decision()
        self.done = self.current is None

    def _decision_for(self, key: str) -> Decision:
        if key == "d1":
            return D1Attributes(self.initial_lp)
        if key == "d2":
            return D2FactionHeritage()
        if key == "d3":
            return d3_for_faction(self.character.faction)
        if key == "d4":
            return D4Environment()
        if key == "d5":
            return d5_for_faction(self.character.faction)
        if key == "hub":
            return CareerHub()
        if key == "career":
            return D6Career(len(self.character.careers) + 1)
        if key == "iconic":
            return D7IconicCareer()
        if key == "iconic_fail":
            return D7IconicFail()
        if key == "d8":
            return D8FinalCustomisation()
        raise DecisionError(f"Unknown decision key: {key}")

    # -- serialization ---------------------------------------------------

    def to_dict(self) -> dict:
        return {
            "initial_lp": self.initial_lp,
            "point_buy": self.point_buy,
            "done": self.done,
            "history": copy.deepcopy(self.history),
            "character": self.character.to_dict(),
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "Lifepath":
        lp = cls(data["initial_lp"], data.get("point_buy", False))
        lp.history = data["history"]
        lp.rebuild()
        return lp
