"""The social status ladders and the lookups built on them.

Ranks are only comparable inside one faction's ladder, so most of these tests
are about which table a lookup consults and where the fallbacks stop. The
ladder invariants (order matches rank, the caste ladders are sub-tables of the
Mishima table) are what the status-shifting decisions rely on.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "src"))

import status


class TestRankOf(unittest.TestCase):
    def test_ranks_come_from_the_faction_ladder(self):
        self.assertEqual(status.rank_of("Capitol", "Capitalist Class"), 5)
        self.assertEqual(status.rank_of("Bauhaus", "Thrall"), 0)
        self.assertEqual(status.rank_of("Whitestar", "Those Who Counsel"), 5)

    def test_the_core_table_is_used_without_a_faction(self):
        self.assertEqual(status.rank_of(None, "Elite"), 5)
        self.assertEqual(status.rank_of("", "Unemployed Underclass"), 0)

    def test_a_faction_without_its_own_table_falls_back_to_the_core_one(self):
        # no source book replaces the status table for these
        self.assertEqual(status.rank_of("Freelancer", "Upper"), 4)

    def test_a_faction_table_still_knows_the_core_statuses(self):
        self.assertEqual(status.rank_of("Capitol", "Elite"), 5)

    def test_an_unknown_status_ranks_as_minus_one(self):
        self.assertEqual(status.rank_of("Capitol", "Landed Gentry"), -1)
        self.assertEqual(status.rank_of("Capitol", None), -1)
        self.assertEqual(status.rank_of(None, "Nonsense"), -1)

    def test_imperial_standing_is_its_own_rank(self):
        for rank in range(0, 7):
            self.assertEqual(
                status.rank_of("Imperial", f"Social Standing {rank}"), rank)

    def test_cybertronic_ranks_tiffs_above_vacs_in_every_pillar(self):
        for pillar in ("AEM", "RDM", "SWI"):
            self.assertEqual(status.rank_of("Cybertronic", f"VAC, {pillar}"), 0)
            self.assertEqual(status.rank_of("Cybertronic", f"TIFF, {pillar}"), 1)


class TestNobility(unittest.TestCase):
    def test_the_three_noble_statuses(self):
        for name in ("Nobility", "Noble: Great House",
                     "Noble: Electoral House"):
            self.assertTrue(status.is_noble(name), name)

    def test_nothing_else_is_noble(self):
        for name in ("Thrall", "Commoner", "Retainer", "Capitalist Class",
                     None, ""):
            self.assertFalse(status.is_noble(name), name)

    def test_the_noble_statuses_are_the_top_of_the_bauhaus_ladder(self):
        ranks = [status.BAUHAUS_STATUS_RANK[name]
                 for name in status.NOBLE_STATUSES]
        self.assertEqual(ranks, sorted(ranks))
        self.assertEqual(min(ranks), status.BAUHAUS_STATUS_RANK["Nobility"])


class TestCaste(unittest.TestCase):
    def test_samurai_statuses_are_the_samurai_caste(self):
        for name in ("Samurai: Ronin/Life", "Samurai (Low Shareholder)",
                     "Samurai (High Shareholder)", "Samurai Lord"):
            self.assertEqual(status.caste_of(name), "samurai", name)

    def test_commoner_statuses_are_the_commoner_caste(self):
        for name in ("Commoner: Faceless", "Commoner: Worker",
                     "Commoner: Guildsman"):
            self.assertEqual(status.caste_of(name), "commoner", name)

    def test_a_non_mishima_status_has_no_caste(self):
        for name in ("Working Middle", "Elite", None, ""):
            self.assertIsNone(status.caste_of(name), name)

    def test_the_ladder_follows_the_caste(self):
        self.assertEqual(status.mishima_ladder_for("Samurai Lord"),
                         status.MISHIMA_LADDERS["samurai"])
        self.assertEqual(status.mishima_ladder_for("Commoner: Worker"),
                         status.MISHIMA_LADDERS["commoner"])

    def test_an_unknown_status_has_an_empty_ladder(self):
        self.assertEqual(status.mishima_ladder_for("Elite"), [])
        self.assertEqual(status.mishima_ladder_for(None), [])


class TestShifted(unittest.TestCase):
    ladder = status.BAUHAUS_LADDER

    def test_moving_up_and_down(self):
        self.assertEqual(status.shifted("Commoner", self.ladder, 1), "Retainer")
        self.assertEqual(status.shifted("Retainer", self.ladder, -2), "Thrall")

    def test_the_ends_are_clamped(self):
        self.assertEqual(status.shifted("Thrall", self.ladder, -5), "Thrall")
        self.assertEqual(status.shifted("Noble: Electoral House",
                                        self.ladder, 5),
                         "Noble: Electoral House")

    def test_a_status_off_the_ladder_shifts_to_nothing(self):
        self.assertIsNone(status.shifted("Elite", self.ladder, 1))
        self.assertIsNone(status.shifted(None, self.ladder, 1))

    def test_an_empty_ladder_shifts_to_nothing(self):
        self.assertIsNone(status.shifted("Thrall", [], 1))


class TestDemoted(unittest.TestCase):
    def test_one_category_down(self):
        self.assertEqual(status.demoted("Noble: Electoral House"),
                         "Noble: Great House")
        self.assertEqual(status.demoted("Retainer"), "Commoner")

    def test_thrall_is_the_floor(self):
        self.assertEqual(status.demoted("Thrall"), "Thrall")

    def test_a_status_off_the_ladder_is_not_demoted(self):
        for name in ("Elite", "Samurai Lord", None):
            self.assertIsNone(status.demoted(name), name)


class TestLadderInvariants(unittest.TestCase):
    def test_every_faction_table_is_in_the_combined_lookup(self):
        for table in (status.STATUS_RANK, status.MISHIMA_STATUS_RANK,
                      status.CAPITOL_STATUS_RANK, status.BAUHAUS_STATUS_RANK,
                      status.CYBERTRONIC_STATUS_RANK, status.IMPERIAL_STATUS_RANK,
                      status.WHITESTAR_STATUS_RANK):
            for name, rank in table.items():
                self.assertEqual(status.ALL_STATUS_RANK[name], rank, name)

    def test_the_flat_ladders_are_ordered_by_rank(self):
        for ladder, table in ((status.BAUHAUS_LADDER,
                               status.BAUHAUS_STATUS_RANK),
                              (status.IMPERIAL_LADDER,
                               status.IMPERIAL_STATUS_RANK)):
            ranks = [table[name] for name in ladder]
            self.assertEqual(ranks, sorted(ranks))

    def test_each_caste_ladder_is_part_of_the_mishima_table(self):
        for caste, ladder in status.MISHIMA_LADDERS.items():
            for name in ladder:
                self.assertIn(name, status.MISHIMA_STATUS_RANK, caste)
                self.assertEqual(status.caste_of(name), caste, name)

    def test_each_faction_ladder_starts_at_zero(self):
        for faction, table in status._FACTION_RANKS.items():
            self.assertEqual(min(table.values()), 0, faction)

    def test_the_status_lookups_do_not_mutate_their_tables(self):
        before = dict(status.STATUS_RANK)
        status.rank_of(None, "Elite")
        status.shifted("Upper", status.BAUHAUS_LADDER, 1)
        self.assertEqual(status.STATUS_RANK, before)


if __name__ == "__main__":
    unittest.main()
