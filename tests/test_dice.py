"""The dice helpers every rule rolls through.

`pick()` exists because the old `options[die() % len(options)]` idiom skewed
the distribution: with four options, `d6() % 4` never reaches index 3 and
doubles two others. The contract worth pinning is that `pick` draws
randint(1, len(options)) — one uniform draw of the right size, whatever the
list length.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import dice


class TestPick(unittest.TestCase):
    def test_draws_one_die_of_the_list_size(self):
        with mock.patch.object(dice, "randint", return_value=1) as randint:
            dice.pick(["a", "b", "c", "d"])
        randint.assert_called_once_with(1, 4)

    def test_every_option_is_reachable_at_any_length(self):
        for length in range(1, 21):
            options = list(range(length))
            seen = set()
            for face in range(1, length + 1):
                with mock.patch.object(dice, "randint", return_value=face):
                    seen.add(dice.pick(options))
            self.assertEqual(seen, set(options), f"length {length}")

    def test_index_maps_one_based(self):
        with mock.patch.object(dice, "randint", return_value=3):
            self.assertEqual(dice.pick(["first", "second", "third"]), "third")


if __name__ == "__main__":
    unittest.main()
