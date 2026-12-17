"""The error type shared by the rules engine and the user interfaces."""


class DecisionError(Exception):
    """Rule violation; the message is shown to the player."""
