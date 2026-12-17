"""The dice the lifepath rules roll: d6 for most tables, d20 for career
success, mishaps and the remaining tables."""
from random import randint


def d6():
    return randint(1, 6)


def d20():
    return randint(1, 20)
