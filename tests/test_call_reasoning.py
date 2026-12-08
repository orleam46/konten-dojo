import unittest

import riichienv

from board_utils import reconstruct_kyoku_state, rotate_kyoku_state
from call_reasoning import call_progress
from mortal_engine import TILE_CN, tile136_to_mjai


def opening_discard(hand, thrown):
    """Deal the specified hand to seat 1; seat 0 discards the given tile."""
    env = riichienv.RiichiEnv(game_mode="4p-red-half")
    env.reset(oya=0, wall=list(range(136)))
    slots = list(env.hands[1]) + [env.hands[0][0]]
    unused = list(range(136))
    wall = [None] * 136
    for slot, name in zip(slots, hand.split() + [thrown]):
        tid = next(t for t in unused if tile136_to_mjai(t) == name)
        wall[slot] = tid
        unused.remove(tid)
    rest = iter(unused)
    opening = env.reset(oya=0, wall=[x if x is not None else next(rest) for x in wall])
    discard = next(a for a in opening[0].legal_actions()
                   if a.action_type == riichienv.ActionType.DISCARD and tile136_to_mjai(a.tile) == thrown)
    env.step({0: discard})
    board = rotate_kyoku_state(reconstruct_kyoku_state(env.mjai_log), 1)
    return env, board


class CallReasoningTests(unittest.TestCase):
    def test_two_ways_to_chi_have_different_best_shanten(self):
        env, board = opening_discard("2m 4m 5m 7m 2p 3p 4p 2s 3s 4s E E 9s", "3m")
        choices = [
            {"action_idx": 39, "mjai_type": "chi", "pai": "3m", "consumed": ["2m", "4m"]},
            {"action_idx": 38, "mjai_type": "chi", "pai": "3m", "consumed": ["4m", "5m"]},
            {"action_idx": 45, "mjai_type": "none"},
        ]
        log = env.mjai_log
        lines = call_progress(board, choices, env, 1)
        self.assertIn("切九索", lines[39])
        self.assertIn("可以听牌", lines[39])
        self.assertIn("与跳过一样，都是1 向听", lines[38])
        self.assertIn("1 向听", lines[45])
        self.assertEqual(env.mjai_log, log)

    def test_chi_example_respects_kuikae(self):
        env, board = opening_discard("3m 4m 5m 1p 2p 3p 4p 5p 6p 2s 3s E E", "2m")
        choice = {"action_idx": 38, "mjai_type": "chi", "pai": "2m", "consumed": ["3m", "4m"]}
        trial = env.clone()
        actions = {}
        for p, ob in trial.get_observations().items():
            if ob.legal_actions():
                kind = riichienv.ActionType.CHI if p == 1 else riichienv.ActionType.PASS
                actions[p] = next(a for a in ob.legal_actions() if a.action_type == kind)
        legal = {tile136_to_mjai(a.tile) for a in trial.step(actions)[1].legal_actions()
                 if a.action_type == riichienv.ActionType.DISCARD}
        self.assertIn("5m", board["human_hand"])
        self.assertNotIn("5m", legal)
        line = call_progress(board, [choice, {"action_idx": 45, "mjai_type": "none"}], env, 1)[38]
        self.assertNotIn("切五万", line)
        self.assertTrue(any(f"切{TILE_CN[t]}" in line for t in legal))

    def test_pon_and_inconsistent_choices(self):
        env, board = opening_discard("9m 9m 1p 2p 3p 4p 5p 6p 2s 3s E E P", "9m")
        pon = {"action_idx": 41, "mjai_type": "pon", "pai": "9m", "consumed": ["9m", "9m"]}
        skip = {"action_idx": 45, "mjai_type": "none"}
        lines = call_progress(board, [pon, skip], env, 1)
        self.assertIn("切白", lines[41])
        self.assertIn("可以听牌", lines[41])
        self.assertIn("1 向听", lines[45])
        self.assertEqual(call_progress(board, [dict(pon, consumed=["9s", "9s"]), skip], env, 1), {})
        self.assertEqual(call_progress(board, [pon, skip], None, 1), {})
        self.assertEqual(call_progress(dict(board, human_hand=[]), [pon, skip], env, 1), {})

    def test_chi_matches_the_actual_red_five(self):
        env, board = opening_discard("2m 4m 5mr 7m 2p 3p 4p 2s 3s 4s E E 9s", "3m")
        choice = {"action_idx": 38, "mjai_type": "chi", "pai": "3m", "consumed": ["4m", "5mr"]}
        skip = {"action_idx": 45, "mjai_type": "none"}
        self.assertIn(38, call_progress(board, [choice, skip], env, 1))
        self.assertEqual(call_progress(board, [dict(choice, consumed=["4m", "5m"]), skip], env, 1), {})


if __name__ == "__main__":
    unittest.main()
