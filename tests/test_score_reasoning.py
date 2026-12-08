import json
import os
import unittest
from unittest.mock import Mock

import riichienv

from board_utils import reconstruct_kyoku_state, rotate_kyoku_state
from mortal_engine import MortalModel, WEIGHTS_PATH
from score_reasoning import add_score_reasoning, score_comparison


def south_four_position():
    # Fixed RiichiEnv replay. Seat 3 declares riichi on four characters; seat 0 draws North.
    moves = [(3, 13), (0, 11), (1, 10), (2, 12), (3, 12), (0, 12), (1, 12),
             (2, 12), (3, 7), (0, 0), (1, 12), (2, 12), (3, 13), (0, 3),
             (1, 1), (1, 13), (2, 13), (3, 13), (0, 13), (1, 13), (2, 0),
             (3, 14), (3, 0), (1, 1)]
    env = riichienv.RiichiEnv(game_mode="4p-red-half", seed=0)
    observations = env.reset(oya=3, round_wind=1, scores=[45000, 12000, 24000, 19000])
    for seat, index in moves:
        observations = env.step({seat: observations[seat].legal_actions()[index]})
    events = env.mjai_log
    board = rotate_kyoku_state(reconstruct_kyoku_state(events), 0)
    board["game_mode"] = "4p-red-half"
    return board, events


def cut(pai, shanten, ukeire):
    return {"mjai_type": "dahai", "pai": pai, "shanten": shanten, "ukeire": ukeire}


class ScoreReasoningTests(unittest.TestCase):
    def test_genbutsu_costs_one_shanten_in_real_position(self):
        board, _ = south_four_position()
        self.assertEqual(board["scores"], [45000, 12000, 24000, 18000])
        opts = [cut("4m", 3, 57), cut("N", 2, 19), cut("8s", 3, 60)]
        reading = [{"seat": 3, "tiles": {"4m": {"kind": "genbutsu"}, "8s": {"kind": "genbutsu"}}}]
        add_score_reasoning(board, opts, reading)
        self.assertIn("一位", opts[0]["score_note"])
        self.assertIn("21000 点", opts[0]["score_note"])
        self.assertIn("退到3 向听", opts[0]["score_note"])
        self.assertIn("进攻", opts[1]["score_note"])
        self.assertIn("比切四万", opts[1]["score_note"])
        self.assertEqual(opts[0]["reasoning"][-1], opts[0]["score_note"])

    def test_only_tiles_safe_against_both_riichi_players_qualify(self):
        board = {"scores": [24000, 26000, 30000, 20000], "riichi_declared": [False, True, False, True]}
        opts = [cut("5mr", 1, 12), cut("8s", 1, 16)]
        one = {"seat": 1, "tiles": {"5m": {"kind": "genbutsu"}, "8s": {"kind": "genbutsu"}}}
        three = {"seat": 3, "tiles": {"5m": {"kind": "no_wait"}, "8s": {"kind": "suji"}}}
        add_score_reasoning(board, opts, [one, three])
        self.assertIn("对下家、上家可通", opts[0]["score_note"])
        self.assertIn("有效进张少 4 枚", opts[0]["score_note"])
        self.assertIn("兜牌", opts[0]["score_note"])
        self.assertNotIn("score_note", opts[1])
        tied = [cut("5mr", 1, 16), cut("8s", 1, 16)]
        add_score_reasoning(board, tied, [one, three])
        self.assertIn("有效枚数也相同", tied[0]["score_note"])
        self.assertNotIn("兜牌", tied[0]["score_note"])

    def test_final_round_deposit_can_cross_a_placement_boundary(self):
        board = {"scores": [25500, 25000, 26000, 23500], "round_label": "东4局"}
        options = [{"mjai_type": "reach", "pai": "N"}, cut("N", 0, 5)]
        add_score_reasoning(dict(board, game_mode="4p-red-half"), options, [])
        self.assertNotIn("score_note", options[0])
        add_score_reasoning(dict(board, game_mode="4p-red-east"), options, [])
        self.assertIn("暂列二位", options[0]["score_note"])
        self.assertIn("比下家少 500 点", options[0]["score_note"])

    def test_mismatched_scores_or_no_comparable_options_skip_inference(self):
        board, events = south_four_position()
        options = [cut("4m", 3, 57), cut("N", 2, 19)]
        self.assertIsNone(score_comparison(dict(board, scores=[25000] * 4), options, events, 0, object()))
        self.assertIsNone(score_comparison(board, options[:1], events, 0, object()))

    def test_changed_riichi_payer_keeps_the_paid_deposit_and_original_hand_mask(self):
        _, events = south_four_position()
        events = [dict(e, scores=[45000, 19000, 24000, 12000]) if e["type"] == "start_kyoku" else e
                  for e in events]
        board = rotate_kyoku_state(reconstruct_kyoku_state(events), 0)
        self.assertEqual(board["scores"][3], 11000)  # The swap partner paid the stick.
        options = [cut("4m", 3, 57), cut("N", 2, 19)]
        model = Mock()
        model.evaluate_batch.side_effect = RuntimeError("archive cannot be re-encoded")
        with self.assertLogs("score_reasoning", level="WARNING"):
            self.assertIsNone(score_comparison(board, options, events, 0, model))
        submitted = model.evaluate_batch.call_args.args[0]
        original, hypothetical = [st._pending_evs for st, _, _ in submitted]
        orig, alt = [list(map(json.loads, stream)) for stream in [original, hypothetical]]
        self.assertEqual(orig[1]["scores"], [45000, 19000, 24000, 12000])
        self.assertEqual(alt[1]["scores"], [12000, 19000, 24000, 45000])
        self.assertEqual(reconstruct_kyoku_state(alt)["scores"], [12000, 19000, 24000, 44000])
        self.assertEqual(alt[1]["tehais"][3], ["?"] * 13)
        self.assertEqual(orig[2:], alt[2:])

    @unittest.skipUnless(os.path.isfile(WEIGHTS_PATH), "requires the installed Mortal-S42 weights")
    def test_actual_model_changes_first_discard_with_all_other_inputs_fixed(self):
        board, events = south_four_position()
        options = [cut("4m", 3, 57), cut("N", 2, 19)]
        text = score_comparison(board, options, events, 0, MortalModel.get())
        self.assertIn("45000 点变为 12000 点", text)
        self.assertIn("从切四万改为切北", text)
        self.assertEqual(events[1]["scores"], [45000, 12000, 24000, 19000])


if __name__ == "__main__":
    unittest.main()
