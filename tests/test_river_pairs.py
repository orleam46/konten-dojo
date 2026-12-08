import random
import unittest
from unittest.mock import patch

import riichienv

from board_utils import reconstruct_kyoku_state, rotate_kyoku_state
from intent_analyzer import compute_discard_ukeire
from mortal_engine import tile136_to_mjai
from river_pairs import _FALLBACK_SEEDS, _pair_from_seed, build_river_pair


class RiverPairTests(unittest.TestCase):
    def check_pair(self, pair):
        self.assertEqual(pair["kind"], "river")
        self.assertTrue(pair["id"])
        self.assertEqual(len(set(pair["choices"])), 2)
        first, second = pair["rounds"]
        b1, b2 = first["board"], second["board"]
        self.assertEqual({k: v for k, v in b1.items() if k != "discards"},
                         {k: v for k, v in b2.items() if k != "discards"})
        self.assertEqual(b1["discards"][:3], b2["discards"][:3])
        self.assertEqual(b1["discards"][3][:-1], b2["discards"][3][:-1])
        d1, d2 = b1["discards"][3][-1], b2["discards"][3][-1]
        self.assertNotEqual(d1["pai"], d2["pai"])
        self.assertEqual({k: v for k, v in d1.items() if k != "pai"}, {k: v for k, v in d2.items() if k != "pai"})
        self.assertNotEqual(first["acceptable"], second["acceptable"])
        for rd in pair["rounds"]:
            self.assertEqual(set(rd["reasons"]), set(pair["choices"]))
            info = [compute_discard_ukeire(rd["board"], tile) for tile in pair["choices"]]
            self.assertEqual(info[0]["shanten"], info[1]["shanten"])
            self.assertLessEqual(info[0]["shanten"], 2)
            counts = [m["ukeire"] for m in info]
            self.assertEqual(abs(counts[0] - counts[1]), 1)
            self.assertEqual(rd["acceptable"], [pair["choices"][counts.index(max(counts))]])

    def test_verified_deals_still_produce_exact_reversals(self):
        for seed in _FALLBACK_SEEDS:
            with self.subTest(seed=seed):
                pair = _pair_from_seed(seed, random.Random(seed))
                self.assertIsNotNone(pair)
                self.check_pair(pair)

    def test_both_public_boards_are_reachable_by_legal_actions(self):
        seed = _FALLBACK_SEEDS[0]
        pair = _pair_from_seed(seed, random.Random(1))
        for rd in pair["rounds"]:
            expected = rd["board"]
            env = riichienv.RiichiEnv(game_mode="4p-red-east", seed=seed)
            obs = env.reset()
            actor = next(iter(obs))
            upper_discard = expected["discards"][3][-1]["pai"]
            action = next(a for a in obs[actor].legal_actions()
                          if a.action_type == riichienv.ActionType.DISCARD
                          and a.tile != env.drawn_tile and tile136_to_mjai(a.tile) == upper_discard)
            obs = env.step({actor: action})
            seat = (actor + 1) % 4
            while seat not in obs or not any(a.action_type == riichienv.ActionType.DISCARD for a in obs[seat].legal_actions()):
                passes = {s: next(a for a in o.legal_actions() if a.action_type == riichienv.ActionType.PASS)
                          for s, o in obs.items()}
                self.assertTrue(passes)
                obs = env.step(passes)
            cuts = {tile136_to_mjai(a.tile) for a in obs[seat].legal_actions() if a.action_type == riichienv.ActionType.DISCARD}
            self.assertTrue(set(pair["choices"]).issubset(cuts))
            self.assertEqual(rotate_kyoku_state(reconstruct_kyoku_state(env.mjai_log), seat), expected)

    def test_misses_in_fresh_deals_fall_back_without_looping(self):
        self.assertIsNone(_pair_from_seed(1, random.Random(0)))
        with patch("river_pairs.random.Random.randrange", return_value=1) as draw_seed:
            self.check_pair(build_river_pair())
            self.assertEqual(draw_seed.call_count, 8)


if __name__ == "__main__":
    unittest.main()
