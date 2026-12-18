"""The dice the lifepath rules roll: d6 for most tables, d20 for career
success, mishaps and the remaining tables."""
from random import randint


def d6():
    return randint(1, 6)


def d20():
    return randint(1, 20)


def pick(options):
    """One uniform choice among `options`, whatever their number.

    Prefer this to `options[die() % len(options)]`: that form skews the
    distribution (and can leave entries unreachable) unless the die size
    divides the list.
    """
    return options[randint(1, len(options)) - 1]
