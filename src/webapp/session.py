"""The single active lifepath session.

This is a single-user desktop tool (one window, one character at a time), so
the web UI keeps one lifepath. The store makes that state explicit and
replaceable instead of a module-level global that every route rewrites.
"""
from lifepath import Lifepath


class SessionStore:
    """Holds the lifepath the user interfaces are currently driving."""

    def __init__(self):
        self._lifepath: Lifepath | None = None

    @property
    def current(self) -> Lifepath | None:
        return self._lifepath

    @current.setter
    def current(self, lifepath: Lifepath | None):
        self._lifepath = lifepath

    def start(self, life_points: int, point_buy: bool = False) -> Lifepath:
        """Begin a new character and return its lifepath."""
        self._lifepath = Lifepath(life_points, point_buy)
        return self._lifepath

    def reset(self):
        self._lifepath = None


sessions = SessionStore()
